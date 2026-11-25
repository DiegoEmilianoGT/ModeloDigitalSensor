import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from comun import prometheus as prom


def serie(nombre, nodo, ip, valores):
    return {"metric": {"__name__": nombre, "location": nodo, "instance": ip}, "values": valores}


class TestUnirInstancias(unittest.TestCase):

    def test_junta_un_nodo_que_cambio_de_ip(self):
        series = [
            serie("bme280_temperatura_celsius", "bme280_01", "10.0.0.48:80", [[100, "24.0"], [115, "24.1"]]),
            serie("bme280_temperatura_celsius", "bme280_01", "10.0.0.229:80", [[130, "24.3"], [145, "24.2"]]),
        ]
        unidas = prom.unir_instancias(series)
        self.assertEqual(len(unidas), 1)
        self.assertEqual([t for t, _ in unidas[0]["values"]], [100, 115, 130, 145])

    def test_ordena_aunque_la_ip_nueva_llegue_primero(self):
        series = [
            serie("bme280_temperatura_celsius", "bme280_01", "10.0.0.229:80", [[130, "24.3"]]),
            serie("bme280_temperatura_celsius", "bme280_01", "10.0.0.48:80", [[100, "24.0"]]),
        ]
        self.assertEqual([t for t, _ in prom.unir_instancias(series)[0]["values"]], [100, 130])

    def test_no_mezcla_nodos_ni_metricas(self):
        series = [
            serie("bme280_temperatura_celsius", "bme280_01", "10.0.0.48:80", [[100, "24.0"]]),
            serie("bme280_humedad_porcentaje", "bme280_01", "10.0.0.48:80", [[100, "40.0"]]),
            serie("bme280_temperatura_celsius", "bme280_02", "10.0.0.128:80", [[100, "23.0"]]),
        ]
        self.assertEqual(len(prom.unir_instancias(series)), 3)


if __name__ == "__main__":
    unittest.main()
