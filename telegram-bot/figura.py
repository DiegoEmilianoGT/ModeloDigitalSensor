"""Lo comun a las imagenes que manda el bot (/grafica y /sala): letra, encabezado, pie y envio."""
import io
from datetime import datetime

try:
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle

    GRAFICAS_OK = True
except ImportError:
    GRAFICAS_OK = False

try:
    from PIL import Image, features

    WEBP_OK = features.check("webp")
except ImportError:
    WEBP_OK = False

from config import log
from comun.estilo import FONDO, REJILLA, TINTA_SUAVE
from telegram_api import subir

LETRA = {"font.family": "sans-serif", "font.sans-serif": ["Liberation Sans", "DejaVu Sans"]}
AZUL, ORO = "#14284b", "#c9a227"
ENCABEZADO = ("DGTIC · UNAM", "Red de sensores ambientales")


def encabezado(fig):
    fig.add_artist(Rectangle((0, 0.915), 1, 0.085, transform=fig.transFigure, color=AZUL, zorder=0))
    fig.add_artist(Rectangle((0, 0.909), 1, 0.006, transform=fig.transFigure, color=ORO, zorder=0))
    fig.text(0.035, 0.957, ENCABEZADO[0], color="white", fontsize=12.5, fontweight="bold", va="center")
    fig.text(0.965, 0.957, ENCABEZADO[1], color="#d6deea", fontsize=11, va="center", ha="right")


def pie_de_grafica(fig, fin):
    fig.add_artist(Line2D([0.035, 0.965], [0.062, 0.062], transform=fig.transFigure, color=REJILLA, linewidth=0.9))
    fig.text(0.965, 0.03, f"Generada el {datetime.fromtimestamp(fin):%d/%m/%Y %H:%M}",
             fontsize=8.5, color=TINTA_SUAVE, va="center", ha="right")


def imagen_de(fig):
    if not WEBP_OK:
        buf = io.BytesIO()
        fig.savefig(buf, format="png", facecolor=FONDO)
        return buf.getvalue()
    fig.canvas.draw()
    ancho, alto = fig.canvas.get_width_height()
    lienzo = Image.frombuffer("RGBA", (ancho, alto), fig.canvas.buffer_rgba(), "raw", "RGBA", 0, 1)
    return lienzo.convert("RGB")


def codificar(imagen, formato):
    if isinstance(imagen, bytes):
        return imagen
    buf = io.BytesIO()
    if formato == "webp":
        imagen.save(buf, "WEBP", quality=90, method=4)
    else:
        imagen.save(buf, "PNG")
    return buf.getvalue()


def enviar_foto(chat_id, imagen, pie):
    global WEBP_OK
    formatos = ["webp", "png"] if WEBP_OK and not isinstance(imagen, bytes) else ["png"]
    for intento, formato in enumerate(formatos):
        respuesta = subir(chat_id, "sendPhoto", "photo", f"grafica.{formato}",
                          codificar(imagen, formato), f"image/{formato}", pie)
        fotos = (respuesta or {}).get("result", {}).get("photo")
        if not fotos:
            continue
        if intento:
            log.warning("Telegram no acepto la grafica en WebP; desde ahora se envia en PNG")
            WEBP_OK = False
        return fotos[-1]["file_id"]
    return None
