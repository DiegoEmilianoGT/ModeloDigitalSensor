"""Carga en Prometheus las lecturas recuperadas que deja analisis/relleno_prometheus.py en la cola.

Corre como el usuario prometheus en un entorno aislado (relleno-prometheus.service). No confia en la
cola: cada linea se valida contra una lista cerrada y se reescribe antes de pasarla a promtool.
"""
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

# las rutas solo cambian en las pruebas; el servicio no define estas variables
COLA = os.environ.get("RELLENO_COLA", "/var/spool/relleno-prometheus")
DATOS = os.environ.get("RELLENO_DATOS", "/var/lib/prometheus")
TRABAJO = os.environ.get("STATE_DIRECTORY", "/var/lib/relleno-prometheus")
PROMTOOL = os.environ.get("RELLENO_PROMTOOL", "/usr/local/bin/promtool")

NOMBRE = re.compile(r"^relleno-[0-9]{10}-[a-z0-9_]{1,40}(?:-[0-9]{1,3})?\.om$")
BLOQUE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")  # ULID
MUESTRA = re.compile(
    r'^([a-z0-9_]{1,60})\{instance="([0-9]{1,3}(?:\.[0-9]{1,3}){3}:[0-9]{1,5})",job="(bme280|dht22)",'
    r'location="([a-z0-9_]{1,40})",nodo="([a-z0-9_]{1,40})"\} (-?[0-9]{1,4}(?:\.[0-9]{1,6})?) ([0-9]{10})$')
TIPO = re.compile(r"^# TYPE ([a-z0-9_]{1,60}) gauge$")
RANGOS = {
    "bme280_temperatura_celsius": (-40, 85),
    "bme280_humedad_porcentaje": (0, 100),
    "bme280_presion_hpa": (300, 1100),
    "dht22_temperatura_celsius": (-40, 80),
    "dht22_humedad_porcentaje": (0, 100),
    "bme280_temperatura_celsius_calibrada": (-60, 105),
    "bme280_humedad_porcentaje_calibrada": (-20, 120),
    "dht22_temperatura_celsius_calibrada": (-60, 100),
    "dht22_humedad_porcentaje_calibrada": (-20, 120),
}
TAMANO_MAXIMO = 20 * 1024 * 1024
ANTIGUEDAD_MINIMA = 3 * 3600  # Prometheus aun escribe las ultimas horas
ANTIGUEDAD_MAXIMA = 35 * 86400


def leer(nombre):
    fd = os.open(os.path.join(COLA, nombre), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > TAMANO_MAXIMO:
            raise ValueError("no es un archivo normal o pasa de 20 MB")
        return f.read(TAMANO_MAXIMO + 1).decode("ascii")


def validar(texto, ahora):
    # (metrica, instance, job, nodo) -> {marca: valor}; cualquier linea fuera de lo esperado rechaza el archivo
    lineas = texto.split("\n")
    if lineas and lineas[-1] == "":
        lineas.pop()
    if not lineas or lineas[-1] != "# EOF":
        raise ValueError("falta # EOF al final")
    series = {}
    for n, linea in enumerate(lineas[:-1], 1):
        tipo = TIPO.match(linea)
        if tipo and tipo.group(1) in RANGOS:
            continue
        m = MUESTRA.match(linea)
        if not m:
            raise ValueError(f"linea {n} con forma no permitida")
        metrica, instancia, job, location, nodo, valor, marca = m.groups()
        minimo, maximo = RANGOS.get(metrica, (None, None))
        if minimo is None or location != nodo:
            raise ValueError(f"linea {n}: metrica o etiquetas no permitidas")
        if not minimo <= float(valor) <= maximo:
            raise ValueError(f"linea {n}: valor fuera de rango")
        if not ahora - ANTIGUEDAD_MAXIMA <= int(marca) <= ahora - ANTIGUEDAD_MINIMA:
            raise ValueError(f"linea {n}: fecha fuera de la ventana permitida")
        series.setdefault((metrica, instancia, job, nodo), {})[int(marca)] = valor
    if not series:
        raise ValueError("no trae muestras")
    return series


def escribir(series, ruta):
    # OpenMetrics: cada familia junta y cada serie en orden de tiempo
    with open(ruta, "w", encoding="ascii") as f:
        for familia in sorted({clave[0] for clave in series}):
            f.write(f"# TYPE {familia} gauge\n")
            for (metrica, instancia, job, nodo), muestras in sorted(series.items()):
                if metrica != familia:
                    continue
                etiquetas = f'instance="{instancia}",job="{job}",location="{nodo}",nodo="{nodo}"'
                f.writelines(f"{metrica}{{{etiquetas}}} {muestras[t]} {t}\n" for t in sorted(muestras))
        f.write("# EOF\n")


def cargar(series):
    trabajo = tempfile.mkdtemp(dir=TRABAJO)
    try:
        entrada, bloques = os.path.join(trabajo, "entrada.om"), os.path.join(trabajo, "bloques")
        escribir(series, entrada)
        subprocess.run([PROMTOOL, "tsdb", "create-blocks-from", "openmetrics", entrada, bloques],
                       check=True, capture_output=True, text=True, timeout=600)
        nuevos = sorted(os.listdir(bloques))
        if not nuevos or not all(BLOQUE.match(b) for b in nuevos):
            raise ValueError(f"promtool dejo algo inesperado: {nuevos}")
        for bloque in nuevos:
            os.rename(os.path.join(bloques, bloque), os.path.join(DATOS, bloque))  # mismo disco: atomico
        return nuevos, sum(len(m) for m in series.values())
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)


def detalle(exc):
    return (getattr(exc, "stderr", None) or str(exc)).strip()[-500:]


def main():
    ahora = int(time.time())
    fallos = 0
    for nombre in sorted(n for n in os.listdir(COLA) if NOMBRE.match(n)):
        try:
            series = validar(leer(nombre), ahora)
        except (OSError, ValueError, UnicodeError) as exc:
            # el archivo no es confiable: se aparta y no se vuelve a intentar
            fallos += 1
            print(f"{nombre}: rechazado, se deja como rechazado-{nombre}: {detalle(exc)}", file=sys.stderr)
            try:
                os.rename(os.path.join(COLA, nombre), os.path.join(COLA, f"rechazado-{nombre}"))
            except OSError:
                pass
            continue
        try:
            bloques, muestras = cargar(series)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            # falla pasajera (disco lleno, promtool): el archivo se queda para la siguiente corrida
            fallos += 1
            print(f"{nombre}: no se pudo cargar, se reintenta despues: {detalle(exc)}", file=sys.stderr)
            continue
        os.unlink(os.path.join(COLA, nombre))
        print(f"{nombre}: {muestras} muestras cargadas en {len(bloques)} bloques ({' '.join(bloques)})")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
