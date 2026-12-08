import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "analisis"))

import exterior


def respuesta(horas, temperaturas):
    r = mock.Mock()
    r.json.return_value = {"hourly": {
        "time": horas,
        "temperature_2m": temperaturas,
        "relative_humidity_2m": [50] * len(horas),
        "shortwave_radiation": [0.0] * len(horas),
    }}
    return r


class TestExterior(unittest.TestCase):

    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        self.ruta = os.path.join(self.carpeta.name, "exterior.csv")
        self.hora = int(time.time()) // 3600 * 3600

    def tearDown(self):
        self.carpeta.cleanup()

    def test_no_guarda_el_pronostico(self):
        horas = [self.hora - 3600, self.hora, self.hora + 3600, self.hora + 7200]
        with mock.patch.object(exterior.requests, "get", return_value=respuesta(horas, [18.0, 19.0, 20.0, 21.0])):
            filas = exterior.descargar(exterior.INICIO, exterior.INICIO)
        self.assertEqual(sorted(filas), horas[:2])

    def test_omite_horas_sin_dato(self):
        horas = [self.hora - 7200, self.hora - 3600]
        r = respuesta(horas, [None, 18.5])
        r.json.return_value["hourly"]["relative_humidity_2m"] = [None, 40]
        r.json.return_value["hourly"]["shortwave_radiation"] = [None, 0.0]
        with mock.patch.object(exterior.requests, "get", return_value=r):
            filas = exterior.descargar(exterior.INICIO, exterior.INICIO)
        self.assertEqual(list(filas), [self.hora - 3600])
        self.assertEqual(filas[self.hora - 3600]["temperatura_celsius"], "18.5")

    def test_los_dias_revisados_reemplazan_lo_guardado(self):
        viejas = [self.hora - 3600 * k for k in (30 * 24, 2, 1)]
        with mock.patch.object(exterior.requests, "get", return_value=respuesta(viejas, [10.0, 15.0, 16.0])):
            exterior.actualizar(self.ruta)
        with mock.patch.object(exterior.requests, "get", return_value=respuesta(viejas[1:], [15.5, 16.5])) as get:
            exterior.actualizar(self.ruta)
        desde = get.call_args.kwargs["params"]["start_date"]
        self.assertGreater(desde, exterior.INICIO.isoformat())
        filas = exterior.leer_csv(self.ruta)
        self.assertEqual([filas[m]["temperatura_celsius"] for m in sorted(filas)], ["10.0", "15.5", "16.5"])


if __name__ == "__main__":
    unittest.main()
