import os
import sys

import pandas as pd

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from comun.calibracion import calibrar_tabla
from estadisticas import (cargar_datos, limpiar_datos, promedio_30_dias, promedio_diario, resumen_estadistico,
                          resumen_limpieza)

CARPETA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
CARPETA_RESULTADOS = os.path.join(CARPETA_SCRIPT, "resultados")


def comparar_sensores(df, metrica):
    # cada sensor contra el promedio de los demas que miden lo mismo
    columnas = [c for c in df.columns if metrica in c]
    if len(columnas) < 2:
        raise ValueError(f"No hay suficientes sensores para comparar la métrica '{metrica}'.")

    resultado = {}
    for columna in columnas:
        otros = [c for c in columnas if c != columna]
        promedio_otros = df[otros].mean(axis=1)
        comunes = df[columna].notna() & promedio_otros.notna()
        propio, referencia = df.loc[comunes, columna], promedio_otros[comunes]
        resultado[columna] = {
            "correlacion": propio.corr(referencia),
            "diferencia_promedio": (propio - referencia).mean(),
            "puntos_comunes": int(comunes.sum()),
        }
    return pd.DataFrame(resultado).T


def comparar_todo(df):
    comparaciones = {}
    for metrica in ("humedad", "temperatura"):
        try:
            comparaciones[metrica] = comparar_sensores(df, metrica)
        except ValueError as e:
            print(e)
    return pd.concat(comparaciones) if comparaciones else pd.DataFrame()


def guardar_resultados(limpieza, resumen, promedios, comparaciones, promedio_30d):
    os.makedirs(CARPETA_RESULTADOS, exist_ok=True)
    limpieza.to_csv(os.path.join(CARPETA_RESULTADOS, "resumen_limpieza.csv"))
    resumen.to_csv(os.path.join(CARPETA_RESULTADOS, "resumen_estadistico.csv"))
    promedios.to_csv(os.path.join(CARPETA_RESULTADOS, "promedio_diario.csv"))
    comparaciones.to_csv(os.path.join(CARPETA_RESULTADOS, "comparacion_sensores.csv"))
    promedio_30d.to_csv(os.path.join(CARPETA_RESULTADOS, "promedio_30_dias.csv"))
    print(f"Resultados guardados en la carpeta: {CARPETA_RESULTADOS}")


if __name__ == "__main__":
    try:
        crudos = cargar_datos()
        datos = limpiar_datos(calibrar_tabla(crudos))

        limpieza = resumen_limpieza(crudos, datos)
        resumen = resumen_estadistico(datos)
        promedios = promedio_diario(datos)
        promedio_30d = promedio_30_dias(datos)
        comparaciones = comparar_todo(datos)

        print("Resumen de limpieza:")
        print(limpieza)
        print("\nResumen estadístico:")
        print(resumen)
        print("\nPromedio diario:")
        print(promedios)
        print("\nPromedio de 30 días:")
        print(promedio_30d)
        print("\nComparación de sensores:")
        print(comparaciones)

        guardar_resultados(limpieza, resumen, promedios, comparaciones, promedio_30d)
    except FileNotFoundError as e:
        print(e)
