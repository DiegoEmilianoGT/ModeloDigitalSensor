import json
import math
import os
from datetime import datetime

from figura import AZUL, GRAFICAS_OK, LETRA, encabezado, enviar_foto, imagen_de, pie_de_grafica

if GRAFICAS_OK:
    import matplotlib.pyplot as plt
    from matplotlib.patches import Arc, Polygon

from comun.estilo import FONDO, TINTA, TINTA_SUAVE
from config import log
from telegram_api import avisar_accion, enviar_mensaje

RUTA_SALA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "modelo", "sala.json")
MUEBLE, BORDE_MUEBLE = "#ecebe6", "#b9b8b0"


def puerta(ax, p):
    (hx, hy), (cx, cy), (ax_, ay) = p["bisagra"], p["cerrada"], p["abierta"]
    radio = math.hypot(cx - hx, cy - hy)
    cerrada = math.degrees(math.atan2(cy - hy, cx - hx))
    abierta = math.degrees(math.atan2(ay - hy, ax_ - hx))
    # Arc va en sentido antihorario: se empieza por el angulo que deja el cuarto de vuelta
    inicio, fin = (cerrada, abierta) if (abierta - cerrada) % 360 <= 180 else (abierta, cerrada)
    ax.plot([hx, cx], [hy, cy], color=FONDO, linewidth=4, solid_capstyle="butt", zorder=3)  # el vano
    ax.plot([hx, ax_], [hy, ay], color=TINTA_SUAVE, linewidth=1.2, zorder=3)
    ax.add_patch(Arc((hx, hy), 2 * radio, 2 * radio, theta1=inicio, theta2=fin,
                     color=BORDE_MUEBLE, linewidth=0.9, linestyle=(0, (3, 2)), zorder=3))


def generar_plano():
    with open(RUTA_SALA, encoding="utf-8") as f:
        sala = json.load(f)
    vertices = sala["contorno"] + [p["abierta"] for p in sala.get("puertas", [])]
    x0, x1 = min(v[0] for v in vertices) - 0.3, max(v[0] for v in vertices) + 0.3
    y0, y1 = min(v[1] for v in vertices) - 0.3, max(v[1] for v in vertices) + 0.3
    with plt.rc_context(LETRA):
        fig = plt.figure(figsize=(7.2, 5.4), dpi=160, facecolor=FONDO)
        try:
            ax = fig.add_axes([0.035, 0.1, 0.93, 0.68], facecolor=FONDO)
            for e in sala.get("elementos", []):
                ax.add_patch(Polygon(e["contorno"], closed=True, facecolor=MUEBLE, edgecolor=BORDE_MUEBLE,
                                     linewidth=0.8, zorder=1))
            ax.add_patch(Polygon(sala["contorno"], closed=True, fill=False, edgecolor=TINTA, linewidth=2.2,
                                 joinstyle="round", zorder=2))
            for p in sala.get("puertas", []):
                puerta(ax, p)

            ax.set_xlim(x0, x1)
            ax.set_ylim(y0, y1)
            ax.set_aspect("equal")
            ax.axis("off")
            encabezado(fig)
            fig.text(0.035, 0.885, "Plano de la sala", fontsize=14, fontweight="bold", color=AZUL, va="top")
            fig.text(0.035, 0.837, f"{sala['largo']:.2f} × {sala['ancho']:.2f} m", fontsize=10, color=TINTA_SUAVE, va="top")
            pie_de_grafica(fig, datetime.now().timestamp())
            return imagen_de(fig)
        finally:
            plt.close(fig)


def enviar_plano(chat_id):
    if not GRAFICAS_OK:
        enviar_mensaje(chat_id, "Las gráficas no están disponibles.")
        return
    avisar_accion(chat_id, "upload_photo")
    try:
        imagen = generar_plano()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.warning("No se pudo dibujar el plano: %s", exc)
        enviar_mensaje(chat_id, "No se pudo dibujar el plano de la sala.")
        return
    if enviar_foto(chat_id, imagen, "") is None:
        enviar_mensaje(chat_id, "No se pudo enviar el plano, intenta de nuevo.")
