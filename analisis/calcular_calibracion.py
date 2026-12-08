"""Correccion de cada sensor contra una referencia, con todos los nodos juntos (2 a 3 dias).

La temperatura se corrige con un desplazamiento y la humedad a traves del punto de rocio, que no
cambia cuando el nodo calienta su propio sensor. La referencia puede ser:
  referencia.csv             columnas Times, temperatura, humedad (registrador o lecturas a mano)
  --nodo-referencia NODO     un nodo de Prometheus, por ejemplo uno con SHT4x
  --consenso                 el promedio de los nodos: los iguala entre si, pero no los hace exactos
Las dos ultimas piden --desde y --hasta ("2026-12-01 10:00"). Con --guardar el resultado se agrega
a calibracion_historial.json, que sirve para medir la deriva al repetir la calibracion.
"""
import argparse
import bisect
import csv
import json
import math
import os
import statistics
import sys
from datetime import datetime

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from comun import prometheus
from comun import psicrometria as ps

VENTANA = 120  # s alrededor de cada lectura de referencia
PASO = 30
MUESTREO = 300  # s entre comparaciones con un nodo de referencia o el consenso
CONSULTA = '{__name__=~"[a-z0-9]+_(temperatura_celsius|humedad_porcentaje)"}'
MEDIDAS = ("temperatura", "humedad")
DISPERSION_MAXIMA = {"temperatura": 0.3, "punto_rocio": 0.6}
RANGO_PARA_PENDIENTE = 3.0  # °C de referencia para que valga la pena una correccion lineal
RUTA_HISTORIAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "calibracion_historial.json")
FORMATOS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M")


def leer_fecha(texto):
    for formato in FORMATOS:
        try:
            return int(datetime.strptime(texto.strip(), formato).timestamp())
        except ValueError:
            pass
    raise ValueError(f"Fecha no reconocida: {texto!r} (usa AAAA-MM-DD HH:MM)")


def leer_referencia(ruta):
    lecturas = []
    with open(ruta, newline="", encoding="utf-8-sig") as archivo:
        for fila in csv.DictReader(archivo):
            valores = {m: float(fila[m]) for m in MEDIDAS if (fila.get(m) or "").strip()}
            lecturas.append((leer_fecha(fila["Times"]), valores))
    return lecturas


def series_de_nodos(desde, hasta):
    # (nodo, sensor) -> medida -> ([marcas], [valores]), en crudo
    series = {}
    bloque = PASO * 10_000
    for inicio in range(int(desde), int(hasta) + 1, bloque):
        fin = min(inicio + bloque - PASO, int(hasta))
        for s in prometheus.unir_instancias(prometheus.rango(CONSULTA, inicio, fin, PASO, timeout=60)):
            sensor, _, sufijo = s["metric"]["__name__"].partition("_")
            medida = "temperatura" if sufijo.startswith("temperatura") else "humedad"
            clave = (s["metric"].get("location", "?"), sensor)
            marcas, valores = series.setdefault(clave, {}).setdefault(medida, ([], []))
            for t, v in s["values"]:
                marcas.append(float(t))
                valores.append(float(v))
    return series


def promedio(serie, t):
    marcas, valores = serie
    i, j = bisect.bisect_left(marcas, t - VENTANA), bisect.bisect_right(marcas, t + VENTANA)
    return statistics.fmean(valores[i:j]) if j > i else None


def lecturas_en(series, t):
    # (nodo, sensor) -> (temperatura, humedad) alrededor de t, con None donde no hay dato
    salida = {}
    for clave, medidas in series.items():
        par = tuple(promedio(medidas[m], t) if m in medidas else None for m in MEDIDAS)
        if par != (None, None):
            salida[clave] = par
    return salida


def humedad_valida(hr):
    return hr is not None and 0 < hr <= 100


def consenso(lecturas):
    temperaturas = [t for t, _ in lecturas.values() if t is not None]
    rocios = [ps.punto_rocio_c(t, hr) for t, hr in lecturas.values() if t is not None and humedad_valida(hr)]
    if not temperaturas:
        return None
    t = statistics.fmean(temperaturas)
    return t, ps.humedad_relativa_pct(t, min(statistics.fmean(rocios), t)) if rocios else None


def emparejar(series, instantes, referencia):
    # referencia(t, lecturas) -> (temperatura, humedad) de la referencia en t, o None
    pares = {}
    for t in instantes:
        lecturas = lecturas_en(series, t)
        ref = referencia(t, lecturas)
        if ref is None:
            continue
        for clave, (tn, hn) in lecturas.items():
            pares.setdefault(clave, []).append((tn, hn, *ref))
    return pares


def raiz_cuadratica(errores):
    errores = list(errores)
    return round(math.sqrt(statistics.fmean([e * e for e in errores])), 2)


def ajustar(pares):
    """pares: [(T_nodo, HR_nodo, T_ref, HR_ref)] con None donde falte un dato."""
    resultado = {"lecturas": len(pares)}
    temperaturas = [(tn, tr) for tn, _, tr, _ in pares if tn is not None and tr is not None]
    dt = 0.0
    if temperaturas:
        difs = [tr - tn for tn, tr in temperaturas]
        dt = statistics.median(difs)
        resultado["temperatura"] = {
            "desplazamiento": round(dt, 2),
            "dispersion": round(statistics.stdev(difs), 2) if len(difs) > 1 else None,
            "error_antes": raiz_cuadratica(tn - tr for tn, tr in temperaturas),
            "error_despues": raiz_cuadratica(tn + dt - tr for tn, tr in temperaturas),
        }
        xs, ys = [tn for tn, _ in temperaturas], [tr for _, tr in temperaturas]
        if max(ys) - min(ys) >= RANGO_PARA_PENDIENTE:
            mx, my = statistics.fmean(xs), statistics.fmean(ys)
            pendiente = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
            resultado["temperatura"]["pendiente"] = round(pendiente, 3)

    completos = [p for p in pares if p[0] is not None and p[2] is not None and humedad_valida(p[1]) and humedad_valida(p[3])]
    if completos:
        difs = [ps.punto_rocio_c(tr, hr) - ps.punto_rocio_c(tn, hn) for tn, hn, tr, hr in completos]
        dtd = statistics.median(difs)
        # humedad corregida: punto de rocio del nodo mas su desplazamiento, sobre la temperatura corregida
        corregidas = [ps.humedad_relativa_pct(tn + dt, min(ps.punto_rocio_c(tn, hn) + dtd, tn + dt))
                      for tn, hn, _, _ in completos]
        equivalentes = [hc - hn for hc, (_, hn, _, _) in zip(corregidas, completos)]
        equivalente = statistics.median(equivalentes)
        resultado["punto_rocio"] = {
            "desplazamiento": round(dtd, 2),
            "dispersion": round(statistics.stdev(difs), 2) if len(difs) > 1 else None,
        }
        resultado["humedad"] = {
            "error_antes": raiz_cuadratica(hn - hr for _, hn, _, hr in completos),
            "error_por_rocio": raiz_cuadratica(hc - hr for hc, (_, _, _, hr) in zip(corregidas, completos)),
            "desplazamiento_equivalente": round(equivalente, 2),
            "error_equivalente": raiz_cuadratica(hn + equivalente - hr for _, hn, _, hr in completos),
        }
        if len(equivalentes) > 1:
            decimos = statistics.quantiles(equivalentes, n=10)
            resultado["humedad"]["variacion_equivalente"] = round(decimos[-1] - decimos[0], 2)
    return resultado


def avisos(r):
    salida = []
    if r["lecturas"] < 3:
        salida.append("pocas lecturas")
    for medida, maxima in DISPERSION_MAXIMA.items():
        dispersion = r.get(medida, {}).get("dispersion")
        if dispersion is not None and dispersion > maxima:
            salida.append(f"{medida.replace('_', ' ')} varia mucho ({dispersion:.2f}): no lo apliques")
    pendiente = r.get("temperatura", {}).get("pendiente")
    if pendiente is not None and abs(pendiente - 1) > 0.05:
        salida.append(f"pendiente {pendiente:.3f}: conviene una correccion lineal")
    return salida


def comando_bot(nodo, sensor, medida, valor):
    extra = "" if nodo.startswith(sensor) else f" {sensor}"
    return f"/calibrar {nodo}{extra} {medida} {valor:.2f}"


def imprimir(resultados, descripcion):
    print(f"Referencia: {descripcion}\n")
    print(f"{'sensor':<30} {'n':>5} {'ΔT':>6} {'error T':>13} {'ΔTd':>6} {'error HR':>15} {'ΔHR eq.':>8} {'variacion':>9}")
    comandos = []
    for (nodo, sensor), r in sorted(resultados.items()):
        t, td, hr = r.get("temperatura", {}), r.get("punto_rocio", {}), r.get("humedad", {})
        error_t = f"{t['error_antes']:.2f}→{t['error_despues']:.2f}" if t else "-"
        error_hr = f"{hr['error_antes']:.1f}→{hr['error_por_rocio']:.1f}" if hr else "-"
        print(f"{nodo + ' ' + sensor:<30} {r['lecturas']:>5} {t.get('desplazamiento', math.nan):>+6.2f} {error_t:>13}"
              f" {td.get('desplazamiento', math.nan):>+6.2f} {error_hr:>15}"
              f" {hr.get('desplazamiento_equivalente', math.nan):>+8.2f} {hr.get('variacion_equivalente', math.nan):>9.2f}")
        problemas = avisos(r)
        for problema in problemas:
            print(f"    ! {problema}")
        if not problemas:
            if t:
                comandos.append(comando_bot(nodo, sensor, "temp", t["desplazamiento"]))
            if hr:
                comandos.append(comando_bot(nodo, sensor, "hum", hr["desplazamiento_equivalente"]))
    print("\nΔT y ΔTd: lo que hay que sumar a la temperatura y al punto de rocio del sensor.")
    print("error: raiz del error cuadratico medio contra la referencia, sin corregir → corregido.")
    print("ΔHR eq.: desplazamiento de humedad que mas se parece a corregir por punto de rocio;")
    print("variacion: cuanto cambia ese equivalente entre el 10 % y el 90 % de las lecturas.")
    if comandos:
        print("\nComandos para el bot (equivalente con desplazamientos, mientras el sistema no corrija por punto de rocio):")
        print("\n".join(comandos))


def guardar(descripcion, desde, hasta, resultados):
    historial = []
    if os.path.exists(RUTA_HISTORIAL):
        with open(RUTA_HISTORIAL, encoding="utf-8") as f:
            historial = json.load(f)
    sensores = {}
    for (nodo, sensor), r in sorted(resultados.items()):
        sensores.setdefault(nodo, {})[sensor] = r
    historial.append({
        "fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
        "referencia": descripcion,
        "desde": datetime.fromtimestamp(desde).isoformat(timespec="minutes"),
        "hasta": datetime.fromtimestamp(hasta).isoformat(timespec="minutes"),
        "sensores": sensores,
    })
    temporal = RUTA_HISTORIAL + ".tmp"
    with open(temporal, "w", encoding="utf-8") as f:
        json.dump(historial, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(temporal, RUTA_HISTORIAL)
    print(f"\nGuardado en {os.path.normpath(RUTA_HISTORIAL)}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv", nargs="?", help="lecturas de referencia: Times, temperatura, humedad")
    p.add_argument("--nodo-referencia", metavar="NODO")
    p.add_argument("--consenso", action="store_true")
    p.add_argument("--desde")
    p.add_argument("--hasta")
    p.add_argument("--guardar", action="store_true")
    a = p.parse_args()
    if [bool(a.csv), bool(a.nodo_referencia), a.consenso].count(True) != 1:
        p.error("indica una sola referencia: un CSV, --nodo-referencia o --consenso")

    if a.csv:
        lecturas = dict(leer_referencia(a.csv))
        if not lecturas:
            sys.exit("El CSV no tiene lecturas.")
        instantes = sorted(lecturas)
        desde, hasta = instantes[0] - VENTANA, instantes[-1] + VENTANA
        descripcion = f"archivo {os.path.basename(a.csv)}"
        referencia = lambda t, _: (lecturas[t].get("temperatura"), lecturas[t].get("humedad"))
    else:
        if not (a.desde and a.hasta):
            p.error("con esa referencia hacen falta --desde y --hasta")
        desde, hasta = leer_fecha(a.desde), leer_fecha(a.hasta)
        instantes = range(desde + VENTANA, hasta - VENTANA + 1, MUESTREO)
        if a.nodo_referencia:
            descripcion = f"nodo {a.nodo_referencia}"
            referencia = lambda t, lecturas: next((v for (n, _), v in lecturas.items() if n == a.nodo_referencia), None)
        else:
            descripcion = "consenso de los nodos (solo los iguala entre si)"
            referencia = lambda t, lecturas: consenso(lecturas)

    pares = emparejar(series_de_nodos(desde, hasta), instantes, referencia)
    pares = {clave: lista for clave, lista in pares.items() if clave[0] != a.nodo_referencia}
    if not pares:
        sys.exit("Los nodos no tienen datos en Prometheus en ese periodo.")
    resultados = {clave: ajustar(lista) for clave, lista in pares.items()}
    imprimir(resultados, descripcion)
    if a.guardar:
        guardar(descripcion, desde, hasta, resultados)


if __name__ == "__main__":
    main()
