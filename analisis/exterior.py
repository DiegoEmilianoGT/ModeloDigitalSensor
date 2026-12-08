"""Temperatura, humedad y radiacion solar horarias afuera de la sala, de Open-Meteo.

Es el modelo meteorologico para la celda de Ciudad Universitaria (2276 m), no una medicion junto
a la sala. Temperatura y humedad son el valor a la hora; la radiacion, el promedio de la hora previa.
"""
import os
import time
from datetime import date, datetime, timedelta, timezone

import requests

from dataset import CARPETA_DATOS, escribir_csv, leer_csv

URL = "https://archive-api.open-meteo.com/v1/archive"
LATITUD, LONGITUD = 19.3262, -99.1764
INICIO = date(2026, 9, 18)  # primer dia del dataset
REVISAR_DIAS = 7  # Open-Meteo corrige los ultimos dias: se vuelven a pedir
RUTA_EXTERIOR = os.path.join(CARPETA_DATOS, "exterior.csv")

VARIABLES = {
    "temperature_2m": "temperatura_celsius",
    "relative_humidity_2m": "humedad_porcentaje",
    "shortwave_radiation": "radiacion_wm2",
}


def descargar(desde, hasta):
    resp = requests.get(URL, timeout=60, params={
        "latitude": LATITUD,
        "longitude": LONGITUD,
        "start_date": desde.isoformat(),
        "end_date": hasta.isoformat(),
        "hourly": ",".join(VARIABLES),
        "timeformat": "unixtime",
        "timezone": "GMT",
    })
    resp.raise_for_status()
    horas = resp.json()["hourly"]
    ahora = time.time()
    filas = {}
    for i, marca in enumerate(horas["time"]):
        if marca > ahora:
            break  # el resto del dia es pronostico
        valores = {columna: str(horas[variable][i]) for variable, columna in VARIABLES.items()
                   if horas[variable][i] is not None}
        if valores:
            filas[marca] = valores
    return filas


def actualizar(ruta=RUTA_EXTERIOR):
    filas = leer_csv(ruta)
    desde = INICIO
    if filas:
        desde = max(INICIO, datetime.fromtimestamp(max(filas)).date() - timedelta(days=REVISAR_DIAS))
    nuevas = descargar(desde, datetime.now(timezone.utc).date())
    filas.update(nuevas)
    escribir_csv(ruta, filas)
    print(f"Exterior: {len(nuevas)} horas desde {desde}, {len(filas)} en total en {ruta}")


if __name__ == "__main__":
    actualizar()
