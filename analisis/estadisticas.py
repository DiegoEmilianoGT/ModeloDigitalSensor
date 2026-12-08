import os
import sys

import pandas as pd

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from comun.calibracion import calibrar_tabla

CARPETA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
RUTA_DATASET = os.path.join(CARPETA_SCRIPT, "datos", "dataset_sensores.csv")
UMBRALES = {"humedad": 5, "temperatura": 2, "presion": 10}
DIAS = 30


def cargar_datos():
    if not os.path.exists(RUTA_DATASET):
        raise FileNotFoundError(f"No se encontró el archivo de datos: {RUTA_DATASET}")
    df = pd.read_csv(RUTA_DATASET, parse_dates=["Times"]).set_index("Times")
    limite = pd.Timestamp.now() - pd.Timedelta(days=DIAS)
    return df[df.index >= limite]


def resumen_estadistico(df):
    return df.describe()


def promedio_diario(df):
    return df.resample("D").mean()


def promedio_30_dias(df):
    return df.mean()


def limpiar_picos(serie, ventana=5, umbral=5.0):
    # un pico es un valor que se aleja de la mediana de sus vecinos mas que el umbral
    mediana_movil = serie.rolling(ventana, center=True, min_periods=1).median()
    es_pico = (serie - mediana_movil).abs() > umbral
    return serie.mask(es_pico)


def limpiar_datos(df):
    df = df.copy()
    for columna in df.columns:
        for palabra, umbral in UMBRALES.items():
            if palabra in columna:
                df[columna] = limpiar_picos(df[columna], umbral=umbral)
    return df


def resumen_limpieza(original, limpio):
    filas = []
    for columna in original.columns:
        descartados = int(limpio[columna].isna().sum() - original[columna].isna().sum())
        filas.append({
            "columna": columna,
            "minimo": limpio[columna].min(),
            "maximo": limpio[columna].max(),
            "normales": int(limpio[columna].notna().sum()),
            "picos_descartados": descartados,
        })
    return pd.DataFrame(filas).set_index("columna")


if __name__ == "__main__":
    try:
        crudos = cargar_datos()
        calibrados = calibrar_tabla(crudos)
        datos = limpiar_datos(calibrados)

        print("Resumen de limpieza (minimo, maximo, normales, picos descartados):")
        print(resumen_limpieza(crudos, datos))
        print("\nResumen estadístico:")
        print(resumen_estadistico(datos))
        print("\nPromedio diario:")
        print(promedio_diario(datos))
    except FileNotFoundError as e:
        print(e)
