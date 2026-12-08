import math
import re
import time
from datetime import datetime

from figura import AZUL, GRAFICAS_OK, LETRA, encabezado, enviar_foto, imagen_de, pie_de_grafica

if GRAFICAS_OK:
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.ticker import FuncFormatter, MaxNLocator, MultipleLocator

from config import GRAFICAS, RANGOS, log
from comun import prometheus as prom
from comun.calibracion import calibrar, cargar_offsets
from comun.estilo import COLOR_EXTRA, EJE, FONDO, REJILLA, TINTA, TINTA_SUAVE
from comun.nombres import etiqueta
from telegram_api import TECLADO_GRAFICAS, avisar_accion, enviar_mensaje, reenviar_foto
from texto import bloque

MENSAJE_GRAFICAS = "<b>Gráficas</b>\nElige qué medir y cuánto tiempo"
TITULOS = {"temp": "Temperatura", "hum": "Humedad relativa", "pres": "Presión atmosférica"}
PERIODOS = {"1h": "Última hora", "6h": "Últimas 6 h", "24h": "Últimas 24 h", "7d": "Últimos 7 días"}
ALERTAS_DE = {"temp": "Temperatura", "hum": "Humedad", "pres": "Presion"}
# el eje va de 5 por debajo del limite inferior a 5 por encima del superior, con rejilla cada 5
MARGEN_Y_REJILLA = {"temp": 5, "hum": 5}
TRAMO_MINIMO = {"pres": 3.0}  # para que el ruido no parezca un cambio
CERCA_DEL_LIMITE = {"pres": 15.0}
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
# sobrios pero distinguibles, validados para daltonismo y contraste
COLORES = ("#1d4a85", "#8f6a00", "#006e4e", "#3a7fc4", "#a0467a", "#3d5a00", "#5a4fa8", "#007b84")
LIMITE = "#a63d40"

enviadas = {}


def paso_de(rango):
    return max(30, RANGOS[rango] // 300)


def vigencia(rango):
    return min(max(paso_de(rango), 30), 300)


def orden_de_nodos(series):
    # el mismo orden que el panel: todos los nodos que vigila Prometheus, por nombre
    try:
        nodos = {r["metric"].get("nodo") for r in prom.instantanea('up{job=~"bme280|dht22"}')}
    except prom.ERRORES:
        nodos = set()
    nodos |= {s["metric"].get("location", "?") for s in series}
    return sorted(n for n in nodos if n)


def limites(clave):
    # los umbrales de las alertas de Prometheus para esta medida
    try:
        grupos = prom.consultar("rules", type="alert")["groups"]
    except prom.ERRORES:
        return []
    valores = set()
    for grupo in grupos:
        for regla in grupo["rules"]:
            if regla["name"].startswith(ALERTAS_DE[clave]):
                valores.update(float(v) for v in re.findall(r"[<>]=?\s*(-?\d+(?:\.\d+)?)", regla["query"]))
    return sorted(valores)


def hora_del_eje(x, _pos=None):
    t = mdates.num2date(x)
    return f"{t.day} {MESES[t.month - 1]}" if (t.hour, t.minute) == (0, 0) else f"{t:%H:%M}"


def fecha_corta(marca):
    t = datetime.fromtimestamp(marca)
    return f"{t.day} {MESES[t.month - 1]} {t:%H:%M}"


def leer_series(series, paso, offsets):
    trazos = []
    for s in series:
        xs, ys, previo = [], [], None
        metrica = s["metric"]["__name__"]
        ubicacion = s["metric"].get("location", "?")
        for marca, v in s["values"]:
            t = float(marca)
            if previo is not None and t - previo > 4 * paso:
                xs.append(datetime.fromtimestamp(previo + paso))
                ys.append(float("nan"))  # corta si el nodo no reporta
            xs.append(datetime.fromtimestamp(t))
            ys.append(calibrar(offsets, ubicacion, metrica, float(v)))
            previo = t
        trazos.append({"nodo": ubicacion, "metrica": metrica, "nombre": etiqueta(ubicacion, metrica),
                       "xs": xs, "ys": ys, "ultimo": previo})
    return trazos


def generar_grafica(clave, rango):
    nombre, unidad, consulta = GRAFICAS[clave]
    fin = time.time()
    inicio = fin - RANGOS[rango]
    paso = paso_de(rango)
    series = prom.unir_instancias(prom.rango(consulta, inicio, fin, paso))
    if not series:
        return None, []
    orden = orden_de_nodos(series)
    series.sort(key=lambda s: (orden.index(s["metric"].get("location", "?")), s["metric"]["__name__"]))
    trazos = leer_series(series, paso, cargar_offsets())
    validos = [y for tr in trazos for y in tr["ys"] if y == y]
    if not validos:
        return None, []

    # un nodo con los dos sensores distingue el DHT22 con linea punteada
    dobles = {n for n in orden if len({tr["metrica"].split("_")[0] for tr in trazos if tr["nodo"] == n}) > 1}
    bajo, alto = min(validos), max(validos)
    umbrales = limites(clave)
    if clave in MARGEN_Y_REJILLA:
        cada = MARGEN_Y_REJILLA[clave]
        visibles = umbrales
        # si una lectura se sale del margen, el eje crece hasta la siguiente linea
        y0 = math.floor(min([bajo] + [u - cada for u in umbrales[:1]]) / cada) * cada
        y1 = max(math.ceil(max([alto] + [u + cada for u in umbrales[-1:]]) / cada) * cada, y0 + cada)
        localizador = MultipleLocator(cada)
    else:
        visibles = [v for v in umbrales if bajo - CERCA_DEL_LIMITE[clave] <= v <= alto + CERCA_DEL_LIMITE[clave]]
        bajo, alto = min([bajo] + visibles), max([alto] + visibles)
        tramo = max(alto - bajo, TRAMO_MINIMO[clave])
        centro = (alto + bajo) / 2
        localizador = MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10])
        marcas = localizador.tick_values(centro - tramo * 0.58, centro + tramo * 0.58)
        y0, y1 = marcas[0], marcas[-1]  # el marco cierra sobre una linea de la rejilla

    resumen, claves, nombres = [], [], []
    with plt.rc_context(LETRA):
        fig = plt.figure(figsize=(8, 5.2), dpi=160, facecolor=FONDO)
        try:
            ax = fig.add_axes([0.095, 0.175, 0.6, 0.595], facecolor="white")
            for tr in trazos:
                indice = orden.index(tr["nodo"])
                color = COLORES[indice] if indice < len(COLORES) else COLOR_EXTRA
                estilo = (0, (3, 2)) if tr["nodo"] in dobles and tr["metrica"].startswith("dht22") else "solid"
                ax.plot(tr["xs"], tr["ys"], color=color, linestyle=estilo, linewidth=1.4,
                        solid_capstyle="round", solid_joinstyle="round", zorder=3)
                propios = [y for y in tr["ys"] if y == y]
                if not propios:
                    continue
                resumen.append((tr["nombre"], f"{propios[-1]:.1f} {unidad}  (mín {min(propios):.1f} / máx {max(propios):.1f})"))
                claves.append(Line2D([0], [0], color=color, linestyle=estilo, linewidth=2))
                # el valor actual solo si la serie sigue reportando
                vivo = tr["ultimo"] >= fin - max(3 * paso, 0.04 * RANGOS[rango])
                nombres.append(f"{tr['nombre']}   {propios[-1]:.1f} {unidad}" if vivo else tr["nombre"])

            for v in reversed(visibles):
                superior = v == umbrales[-1]
                estilo = (0, (6, 3)) if superior else (0, (6, 2, 1.5, 2))
                ax.axhline(v, color=LIMITE, linewidth=1.1, linestyle=estilo, zorder=2)
                claves.append(Line2D([0], [0], color=LIMITE, linewidth=1.1, linestyle=estilo))
                nombres.append(f"Límite {'superior' if superior else 'inferior'}   {v:g} {unidad}")

            ax.set_xlim(datetime.fromtimestamp(inicio), datetime.fromtimestamp(fin))
            ax.set_ylim(y0, y1)
            ax.yaxis.set_major_locator(localizador)
            ax.ticklabel_format(axis="y", useOffset=False)
            ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=5, maxticks=8))
            ax.xaxis.set_major_formatter(FuncFormatter(hora_del_eje))
            ax.tick_params(colors=TINTA_SUAVE, labelsize=9, length=3, width=0.6, pad=4)
            ax.grid(True, color=REJILLA, linewidth=0.6)
            ax.set_axisbelow(True)
            for lado in ax.spines.values():
                lado.set_color(EJE)
                lado.set_linewidth(0.8)
            ax.set_ylabel(f"{TITULOS[clave]} ({unidad})", fontsize=9.5, fontweight="bold", color=TINTA, labelpad=8)
            ax.set_xlabel("Fecha" if rango == "7d" else "Hora", fontsize=9.5, fontweight="bold", color=TINTA, labelpad=6)

            # leyenda a la derecha; la grafica ocupa lo que sobra
            leyenda = fig.legend(claves, nombres, loc="center left", bbox_to_anchor=(0.73, 0.47), frameon=False,
                                 fontsize=9, labelcolor=TINTA, handlelength=2.2, handletextpad=0.6, labelspacing=0.8)
            ancho = leyenda.get_window_extent(fig.canvas.get_renderer()).width / fig.bbox.width
            derecha = min(0.975 - ancho, 0.8)
            ax.set_position([0.095, 0.175, derecha - 0.03 - 0.095, 0.595])
            leyenda.set_bbox_to_anchor((derecha, 0.47), transform=fig.transFigure)

            periodo = f"{PERIODOS[rango]} · {fecha_corta(inicio)} – {fecha_corta(fin)}"
            encabezado(fig)
            fig.text(0.5, 0.875, TITULOS[clave], fontsize=14, fontweight="bold", color=AZUL, va="top", ha="center")
            fig.text(0.5, 0.83, periodo, fontsize=10, color=TINTA_SUAVE, va="top", ha="center")
            pie_de_grafica(fig, fin)

            return imagen_de(fig), resumen
        finally:
            plt.close(fig)


def enviar_grafica(chat_id, clave, rango):
    if not GRAFICAS_OK:
        enviar_mensaje(chat_id, "Las gráficas no están disponibles.")
        return
    if clave not in GRAFICAS or rango not in RANGOS:
        enviar_mensaje(chat_id, MENSAJE_GRAFICAS, TECLADO_GRAFICAS)
        return
    guardada = enviadas.get((clave, rango))
    if guardada and time.time() - guardada[0] < vigencia(rango):
        if reenviar_foto(chat_id, guardada[1], guardada[2]) is not None:
            return
    avisar_accion(chat_id, "upload_photo")
    try:
        imagen, resumen = generar_grafica(clave, rango)
    except prom.ERRORES as exc:
        log.warning("No se pudo generar la grafica: %s", exc)
        enviar_mensaje(chat_id, "No se pudo generar la gráfica.")
        return
    if imagen is None:
        enviar_mensaje(chat_id, "Sin datos para ese rango.")
        return
    pie = bloque(f"{TITULOS[clave]} · {PERIODOS[rango].lower()}", resumen)
    file_id = enviar_foto(chat_id, imagen, pie)
    if file_id is None:
        enviar_mensaje(chat_id, "No se pudo enviar la gráfica, intenta de nuevo.")
        return
    enviadas[(clave, rango)] = (time.time(), file_id, pie)
