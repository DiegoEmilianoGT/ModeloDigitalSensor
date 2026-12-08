import html

from config import BOT_TOKEN

esc = html.escape

SANGRIA = " " * 4


def bloque(titulo, filas):
    # cita en vez de <pre>: mismo recuadro, sin el boton de copiar codigo
    ancho = max((len(k) for k, _ in filas), default=0)
    renglones = "\n".join(f"{k.ljust(ancho)}  {v}" for k, v in filas)
    cuerpo = f"\n<code>{esc(renglones)}</code>" if renglones else ""
    return f"<blockquote><b>{esc(titulo)}</b>{cuerpo}</blockquote>"


def sin_token(exc):
    return str(exc).replace(BOT_TOKEN, "<token>")
