"""Pasa a Prometheus lo recuperado del buffer de los nodos, para que Grafana tambien muestre esos huecos.

Solo toma lecturas que caen en un hueco de Prometheus y que tienen mas de 4 h (Prometheus aun escribe
las ultimas horas). Deja un archivo por nodo en la cola del servicio relleno-prometheus
(prometheus/relleno/), que es quien las carga; si el servicio no esta instalado, no hace nada.
Lo llama recuperar_buffer.py en cada corrida. Con --historico revisa ademas los 30 dias del dataset.
"""
import bisect
import json
import os
import re
import sys
import tempfile
import time

from dataset import CARPETA_DATOS, METRICAS_POR_PREFIJO, PASO, RUTA_SALIDA, dataset_bloqueado, leer_buffers, leer_csv, prefijo_de
from comun import prometheus as prom
from comun.calibracion import calibrar, cargar_offsets

COLA = "/var/spool/relleno-prometheus"
ESPERA = 4 * 3600
TOLERANCIA = 30  # s: con una muestra de Prometheus a menos de esto no hay hueco
CON_REGLA = ("temperatura_celsius", "humedad_porcentaje")  # tienen serie *_calibrada, que es la que usa Grafana
RUTA_ESTADO = os.path.join(CARPETA_DATOS, "relleno_estado.json")
NODO_RE = re.compile(r"^[a-z0-9_]{1,40}$")
DIA = 86400


def por_nodo(filas):
    # {marca: {"nodo -_metrica": valor}} -> nodo -> {marca: {metrica: valor}}
    salida = {}
    for marca, valores in filas.items():
        for columna, valor in valores.items():
            nodo, _, metrica = columna.partition(" -_")
            if metrica and valor != "" and NODO_RE.match(nodo):
                salida.setdefault(nodo, {}).setdefault(int(marca), {})[metrica] = float(valor)
    return salida


def muestras_en_prometheus(nodo, metrica, desde, hasta):
    # marcas reales de las muestras (query_range daria la rejilla y taparia los huecos), un dia por consulta
    marcas = set()
    fin = hasta
    while fin > desde:
        duracion = int(min(DIA, fin - desde)) + 1
        consulta = f'{metrica}{{location="{nodo}"}}[{duracion}s]'
        for s in prom.consultar("query", timeout=30, query=consulta, time=fin)["result"]:
            marcas.update(float(t) for t, _ in s["values"])
        fin -= DIA
    return sorted(marcas)


def en_huecos(lecturas, marcas):
    def cubierta(t):
        i = bisect.bisect_left(marcas, t - TOLERANCIA)
        return i < len(marcas) and marcas[i] <= t + TOLERANCIA
    return {t: v for t, v in lecturas.items() if not cubierta(t)}


def etiquetas_de(nodo):
    # las del objetivo actual del nodo, para que lo cargado se una a su serie
    r = prom.instantanea(f'up{{nodo="{nodo}"}}')
    if not r:
        return None
    m = r[0]["metric"]
    return f'instance="{m["instance"]}",job="{m["job"]}",location="{nodo}",nodo="{nodo}"'


def openmetrics(nodo, etiquetas, lecturas, offsets):
    familias = {}
    for t in sorted(lecturas):
        for metrica, valor in lecturas[t].items():
            familias.setdefault(metrica, []).append((t, valor))
            if metrica.endswith(CON_REGLA):
                familias.setdefault(metrica + "_calibrada", []).append((t, calibrar(offsets, nodo, metrica, valor)))
    lineas = []
    for metrica in sorted(familias):
        lineas.append(f"# TYPE {metrica} gauge")
        lineas += [f"{metrica}{{{etiquetas}}} {valor:.2f} {t}" for t, valor in familias[metrica]]
    return "\n".join(lineas + ["# EOF"]) + "\n"


def encolar(nodo, texto, ultima, cola):
    fd, temporal = tempfile.mkstemp(prefix=".", dir=cola)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(texto)
        os.chmod(temporal, 0o640)  # el grupo prometheus lo lee; los demas no
        for n in range(1000):  # link no pisa un archivo que ya este en la cola
            try:
                os.link(temporal, os.path.join(cola, f"relleno-{ultima}-{nodo}{f'-{n}' if n else ''}.om"))
                return
            except FileExistsError:
                pass
        raise OSError(f"la cola ya tiene demasiados archivos de {nodo}")
    finally:
        os.unlink(temporal)


def enviar(nodo, lecturas, offsets, cola):
    # lecturas que caen en huecos de Prometheus; None si aun no se sabe con que etiquetas cargarlas
    etiquetas = etiquetas_de(nodo)
    prefijo = prefijo_de(nodo)
    if etiquetas is None or prefijo is None:
        return None
    principal = METRICAS_POR_PREFIJO[prefijo][0]
    marcas = muestras_en_prometheus(nodo, principal, min(lecturas) - TOLERANCIA, max(lecturas) + TOLERANCIA)
    # en el instante de su fila del dataset: si no, el dataset la tomaria de nuevo de Prometheus en la fila siguiente
    huecos = {t - t % PASO: v for t, v in sorted(en_huecos(lecturas, marcas).items())}
    if huecos:
        encolar(nodo, openmetrics(nodo, etiquetas, huecos, offsets), max(huecos), cola)
    return len(huecos)


def cargar_estado():
    try:
        with open(RUTA_ESTADO, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"hasta": {}, "pendientes": {}}


def guardar_estado(estado):
    temporal = RUTA_ESTADO + ".tmp"
    with open(temporal, "w", encoding="utf-8") as f:
        json.dump(estado, f)
    os.replace(temporal, RUTA_ESTADO)


def procesar(cola=COLA):
    if not os.path.isdir(cola):
        return  # el servicio relleno-prometheus no esta instalado
    estado = cargar_estado()
    with dataset_bloqueado():
        recuperadas = por_nodo(leer_buffers())
    limite = time.time() - ESPERA
    offsets = cargar_offsets()
    pendientes = {}
    for nodo in sorted(set(recuperadas) | set(estado["pendientes"])):
        hasta = estado["hasta"].get(nodo, 0)
        lecturas = {int(t): v for t, v in estado["pendientes"].get(nodo, {}).items()}
        lecturas.update({t: v for t, v in recuperadas.get(nodo, {}).items() if t > hasta})
        listas = {t: v for t, v in lecturas.items() if t <= limite}
        enviadas = enviar(nodo, listas, offsets, cola) if listas else 0
        if enviadas is None:
            print(f"{nodo}: Prometheus no lo conoce todavia, se reintenta despues")
            listas = {}
        elif listas:
            estado["hasta"][nodo] = max(listas)
            if enviadas:
                print(f"{nodo}: {enviadas} lecturas en huecos de Prometheus, en cola para cargarlas")
        pendientes[nodo] = {str(t): v for t, v in lecturas.items() if t not in listas}
    estado["pendientes"] = {nodo: p for nodo, p in pendientes.items() if p}
    guardar_estado(estado)


def historico(cola=COLA):
    # los ultimos 30 dias del dataset: lo que el buffer relleno antes de instalar el servicio
    limite = time.time() - ESPERA
    offsets = cargar_offsets()
    for nodo, lecturas in sorted(por_nodo(leer_csv(RUTA_SALIDA)).items()):
        listas = {t: v for t, v in lecturas.items() if t <= limite}
        enviadas = enviar(nodo, listas, offsets, cola) if listas else 0
        print(f"{nodo}: {enviadas if enviadas is not None else 'sin etiquetas en Prometheus,'} lecturas en huecos")


if __name__ == "__main__":
    if not os.path.isdir(COLA):
        sys.exit(f"No existe {COLA}: primero instala el servicio con sudo bash prometheus/relleno/instalar.sh")
    if "--historico" in sys.argv[1:]:
        historico()
    else:
        procesar()
