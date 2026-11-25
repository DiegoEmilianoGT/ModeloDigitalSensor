import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from comun import psicrometria as ps


class TestPsicrometria(unittest.TestCase):

    def test_saturacion_coincide_con_tablas(self):
        # tablas ASHRAE; Magnus se aparta menos de 0.5 % entre 0 y 40 °C
        for temp_c, esperado in ((0, 6.11), (20, 23.39), (30, 42.47), (40, 73.85)):
            self.assertAlmostEqual(ps.presion_saturacion_hpa(temp_c), esperado, delta=0.005 * esperado)

    def test_rocio_igual_a_la_temperatura_en_saturacion(self):
        for temp_c in (5.0, 22.0, 35.0):
            self.assertAlmostEqual(ps.punto_rocio_c(temp_c, 100.0), temp_c, places=9)

    def test_rocio_valor_conocido(self):
        # 25 °C y 50 % -> 13.9 °C
        self.assertAlmostEqual(ps.punto_rocio_c(25.0, 50.0), 13.9, delta=0.1)

    def test_rocio_menor_que_la_temperatura(self):
        for hr_pct in (10.0, 40.0, 99.0):
            self.assertLess(ps.punto_rocio_c(24.0, hr_pct), 24.0)

    def test_ida_y_vuelta_humedad_rocio(self):
        for temp_c, hr_pct in ((18.0, 35.0), (25.0, 50.0), (30.0, 80.0)):
            rocio = ps.punto_rocio_c(temp_c, hr_pct)
            self.assertAlmostEqual(ps.humedad_relativa_pct(temp_c, rocio), hr_pct, places=9)

    def test_humedad_absoluta_valor_conocido(self):
        # 25 °C y 50 % -> 11.5 g/m³
        self.assertAlmostEqual(ps.humedad_absoluta_gm3(25.0, 50.0), 11.5, delta=0.1)

    def test_humedad_absoluta_no_depende_de_calentar_el_aire(self):
        # el mismo aire, calentado de 20 a 26 °C, baja de humedad relativa pero conserva su vapor
        rocio = ps.punto_rocio_c(20.0, 60.0)
        hr_caliente = ps.humedad_relativa_pct(26.0, rocio)
        self.assertLess(hr_caliente, 60.0)
        frio = ps.humedad_absoluta_gm3(20.0, 60.0)
        caliente = ps.humedad_absoluta_gm3(26.0, hr_caliente)
        self.assertAlmostEqual(caliente / frio, (273.15 + 20.0) / (273.15 + 26.0), places=9)

    def test_presion_de_nivel_del_mar_subestima_la_razon(self):
        en_cu = ps.razon_humedad_gkg(22.0, 50.0, 777.0)
        a_nivel_del_mar = ps.razon_humedad_gkg(22.0, 50.0, 1013.25)
        self.assertLess(a_nivel_del_mar, 0.8 * en_cu)

    def test_rechaza_humedad_imposible(self):
        for hr_pct in (0.0, -5.0, 120.0):
            with self.assertRaises(ValueError):
                ps.punto_rocio_c(22.0, hr_pct)

    def test_rechaza_rocio_mayor_que_temperatura(self):
        with self.assertRaises(ValueError):
            ps.humedad_relativa_pct(20.0, 21.0)


if __name__ == "__main__":
    unittest.main()
