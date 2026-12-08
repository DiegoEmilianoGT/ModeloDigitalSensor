import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "analisis"))

import calcular_calibracion as cc
from comun import psicrometria as ps


def sensor_sesgado(tr, hr, calienta, rocio):
    # el nodo calienta su sensor `calienta` °C y su sensor de humedad marca el rocio `rocio` °C abajo
    tn = tr + calienta
    return tn, ps.humedad_relativa_pct(tn, ps.punto_rocio_c(tr, hr) - rocio)


def referencia_variable(n, rnd):
    return [(rnd.uniform(22, 26), rnd.uniform(30, 60)) for _ in range(n)]


class TestAjuste(unittest.TestCase):

    def test_recupera_autocalentamiento_y_rocio(self):
        rnd = random.Random(1)
        pares = [(*sensor_sesgado(tr, hr, 0.8, 1.5), tr, hr) for tr, hr in referencia_variable(200, rnd)]
        r = cc.ajustar(pares)
        self.assertAlmostEqual(r["temperatura"]["desplazamiento"], -0.8, places=2)
        self.assertAlmostEqual(r["punto_rocio"]["desplazamiento"], 1.5, places=2)
        self.assertLess(r["humedad"]["error_por_rocio"], 0.01)
        self.assertLess(r["temperatura"]["error_despues"], 0.01)
        self.assertEqual(cc.avisos(r), [])

    def test_el_desplazamiento_de_humedad_queda_peor_que_el_rocio(self):
        rnd = random.Random(2)
        pares = [(*sensor_sesgado(tr, hr, 1.0, 2.0), tr, hr) for tr, hr in referencia_variable(200, rnd)]
        h = cc.ajustar(pares)["humedad"]
        self.assertGreater(h["desplazamiento_equivalente"], 0)
        self.assertGreater(h["error_equivalente"], h["error_por_rocio"])
        self.assertGreater(h["variacion_equivalente"], 0.5)

    def test_solo_temperatura(self):
        r = cc.ajustar([(25.0, None, 24.5, None), (25.2, None, 24.7, None), (25.4, None, 24.9, None)])
        self.assertAlmostEqual(r["temperatura"]["desplazamiento"], -0.5)
        self.assertNotIn("humedad", r)

    def test_pendiente_solo_con_rango_amplio(self):
        estrecho = cc.ajustar([(t + 0.3, None, t, None) for t in (24.0, 24.5, 25.0, 25.5)])
        self.assertNotIn("pendiente", estrecho["temperatura"])
        amplio = cc.ajustar([(1.1 * t, None, t, None) for t in (18.0, 20.0, 22.0, 24.0)])
        self.assertAlmostEqual(amplio["temperatura"]["pendiente"], 1 / 1.1, places=3)
        self.assertTrue(any("pendiente" in a for a in cc.avisos(amplio)))

    def test_avisa_si_varia_mucho(self):
        rnd = random.Random(3)
        pares = [(tr + rnd.choice((-1.0, 1.0)), None, tr, None) for tr, _ in referencia_variable(50, rnd)]
        self.assertTrue(any("varia mucho" in a for a in cc.avisos(cc.ajustar(pares))))


class TestEmparejar(unittest.TestCase):

    def test_consenso_iguala_dos_nodos_opuestos(self):
        rnd = random.Random(4)
        series = {("a", "bme280"): {"temperatura": ([], []), "humedad": ([], [])},
                  ("b", "dht22"): {"temperatura": ([], []), "humedad": ([], [])}}
        instantes = list(range(0, 3000, 300))
        for t in instantes:
            tr, hr = rnd.uniform(22, 26), rnd.uniform(30, 60)
            for clave, calienta in ((("a", "bme280"), 0.5), (("b", "dht22"), -0.5)):
                tn, hn = sensor_sesgado(tr, hr, calienta, 0.0)
                serie = series[clave]
                serie["temperatura"][0].append(t); serie["temperatura"][1].append(tn)
                serie["humedad"][0].append(t); serie["humedad"][1].append(hn)
        pares = cc.emparejar(series, instantes, lambda t, lecturas: cc.consenso(lecturas))
        a, b = cc.ajustar(pares[("a", "bme280")]), cc.ajustar(pares[("b", "dht22")])
        self.assertAlmostEqual(a["temperatura"]["desplazamiento"], -0.5, places=2)
        self.assertAlmostEqual(b["temperatura"]["desplazamiento"], 0.5, places=2)
        self.assertAlmostEqual(a["punto_rocio"]["desplazamiento"] + b["punto_rocio"]["desplazamiento"], 0, places=1)

    def test_promedia_alrededor_de_cada_lectura(self):
        serie = ([0, 100, 200, 300], [20.0, 21.0, 22.0, 30.0])
        self.assertEqual(cc.promedio(serie, 100), 21.0)  # 0, 100 y 200 caen en ±120 s
        self.assertIsNone(cc.promedio(serie, 1000))


if __name__ == "__main__":
    unittest.main()
