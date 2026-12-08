import os
import sys
import tempfile
import time
import unittest
from unittest import mock

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RAIZ, "analisis"))
sys.path.insert(0, os.path.join(RAIZ, "prometheus", "relleno"))

import cargar_bloques as cb
import relleno_prometheus as rp

ETIQUETAS = 'instance="10.203.58.145:80",job="dht22",location="dht22_esp32c3_01",nodo="dht22_esp32c3_01"'
OFFSETS = {"dht22_esp32c3_01": {"dht22_temperatura_celsius": 1.0, "dht22_humedad_porcentaje": -5.0}}


def lecturas(desde, n):
    return {desde + 60 * i: {"dht22_temperatura_celsius": 23.5 + 0.1 * i, "dht22_humedad_porcentaje": 45.0} for i in range(n)}


class TestPreparar(unittest.TestCase):

    def test_solo_quedan_las_lecturas_en_huecos(self):
        marcas = [float(t) for t in range(0, 600, 15)] + [float(t) for t in range(1200, 1800, 15)]
        resultado = rp.en_huecos(lecturas(0, 30), marcas)
        self.assertEqual(sorted(resultado), [660, 720, 780, 840, 900, 960, 1020, 1080, 1140])

    def test_carga_en_el_instante_de_la_fila_del_dataset(self):
        # sin alinear, el dataset tendria la lectura en su fila y otra vez en la siguiente al releer Prometheus
        enviados = []
        with mock.patch.object(rp, "etiquetas_de", return_value=ETIQUETAS), \
                mock.patch.object(rp, "muestras_en_prometheus", return_value=[]), \
                mock.patch.object(rp, "encolar", side_effect=lambda nodo, texto, ultima, cola: enviados.append(texto)):
            rp.enviar("dht22_esp32c3_01", {1000 + 13: {"dht22_temperatura_celsius": 23.5}}, OFFSETS, "cola")
        self.assertIn(f"dht22_temperatura_celsius{{{ETIQUETAS}}} 23.50 {1000 + 13 - (1000 + 13) % rp.PASO}\n", enviados[0])

    def test_la_cola_no_pisa_archivos(self):
        with tempfile.TemporaryDirectory() as cola:
            rp.encolar("dht22_esp32c3_01", "uno", 1700000000, cola)
            rp.encolar("dht22_esp32c3_01", "dos", 1700000000, cola)
            nombres = sorted(os.listdir(cola))
            self.assertEqual(nombres, ["relleno-1700000000-dht22_esp32c3_01-1.om", "relleno-1700000000-dht22_esp32c3_01.om"])
            self.assertTrue(all(cb.NOMBRE.match(n) for n in nombres))
            self.assertEqual(oct(os.stat(os.path.join(cola, nombres[0])).st_mode & 0o777), "0o640")

    def test_genera_cruda_y_calibrada(self):
        texto = rp.openmetrics("dht22_esp32c3_01", ETIQUETAS, lecturas(1000, 2), OFFSETS)
        self.assertIn(f"dht22_temperatura_celsius{{{ETIQUETAS}}} 23.50 1000", texto)
        self.assertIn(f"dht22_temperatura_celsius_calibrada{{{ETIQUETAS}}} 24.50 1000", texto)
        self.assertIn(f"dht22_humedad_porcentaje_calibrada{{{ETIQUETAS}}} 40.00 1060", texto)
        self.assertTrue(texto.endswith("# EOF\n"))

    def test_lo_que_prepara_pasa_la_validacion(self):
        ahora = int(time.time())
        texto = rp.openmetrics("dht22_esp32c3_01", ETIQUETAS, lecturas(ahora - 6 * 3600, 5), OFFSETS)
        series = cb.validar(texto, ahora)
        self.assertEqual(len(series), 4)
        self.assertEqual({len(m) for m in series.values()}, {5})

    def test_guarda_pendientes_y_no_repite(self):
        ahora = time.time()
        recientes = lecturas(int(ahora) - 5 * 3600, 120)  # de hace 5 h a hace 3 h
        enviadas = []
        with tempfile.TemporaryDirectory() as cola, \
                mock.patch.object(rp, "RUTA_ESTADO", os.path.join(cola, "estado.json")), \
                mock.patch.object(rp, "dataset_bloqueado", mock.MagicMock()), \
                mock.patch.object(rp, "cargar_offsets", return_value=OFFSETS), \
                mock.patch.object(rp, "leer_buffers", return_value={}), \
                mock.patch.object(rp, "por_nodo", return_value={"dht22_esp32c3_01": recientes}), \
                mock.patch.object(rp, "enviar", side_effect=lambda nodo, l, o, c: enviadas.append(dict(l)) or len(l)):
            rp.procesar(cola)
            rp.procesar(cola)
            estado = rp.cargar_estado()
        limite = ahora - rp.ESPERA
        self.assertEqual(sorted(enviadas[0]), sorted(t for t in recientes if t <= limite))
        self.assertEqual(len(enviadas), 1)  # la segunda vez ya no hay nada nuevo que mandar
        self.assertEqual(len(estado["pendientes"]["dht22_esp32c3_01"]), sum(1 for t in recientes if t > limite))


class TestValidar(unittest.TestCase):

    def setUp(self):
        self.ahora = int(time.time())
        self.marca = self.ahora - 6 * 3600

    def archivo(self, *lineas):
        return "\n".join(lineas + ("# EOF",)) + "\n"

    def muestra(self, metrica="dht22_temperatura_celsius", etiquetas=ETIQUETAS, valor="23.50", marca=None):
        return f"{metrica}{{{etiquetas}}} {valor} {marca or self.marca}"

    def rechaza(self, texto):
        with self.assertRaises(ValueError):
            cb.validar(texto, self.ahora)

    def test_acepta_lo_normal(self):
        self.assertEqual(len(cb.validar(self.archivo("# TYPE dht22_temperatura_celsius gauge", self.muestra()), self.ahora)), 1)

    def test_rechaza_metricas_ajenas(self):
        self.rechaza(self.archivo(self.muestra(metrica="up")))
        self.rechaza(self.archivo(self.muestra(metrica="node_cpu_seconds_total")))
        self.rechaza(self.archivo("# TYPE up gauge", self.muestra()))

    def test_rechaza_etiquetas_inyectadas(self):
        self.rechaza(self.archivo(self.muestra(etiquetas=ETIQUETAS.replace('nodo="dht22_esp32c3_01"', 'nodo="x",__name__="up"'))))
        self.rechaza(self.archivo(self.muestra(etiquetas=ETIQUETAS + ',extra="1"')))
        self.rechaza(self.archivo(self.muestra(etiquetas=ETIQUETAS.replace('location="dht22_esp32c3_01"', 'location="otro"'))))

    def test_rechaza_valores_y_fechas_raros(self):
        self.rechaza(self.archivo(self.muestra(valor="500")))
        self.rechaza(self.archivo(self.muestra(valor="NaN")))
        self.rechaza(self.archivo(self.muestra(marca=self.ahora - 600)))  # Prometheus aun escribe esa hora
        self.rechaza(self.archivo(self.muestra(marca=self.ahora - 90 * 86400)))

    def test_rechaza_archivos_incompletos(self):
        self.rechaza(self.muestra() + "\n")
        self.rechaza(self.archivo())

    def test_reescribe_en_orden(self):
        lineas = [self.muestra(marca=self.marca + 60), self.muestra(marca=self.marca),
                  self.muestra(metrica="dht22_humedad_porcentaje", valor="45.00")]
        series = cb.validar(self.archivo(*lineas), self.ahora)
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "x.om")
            cb.escribir(series, ruta)
            with open(ruta) as f:
                texto = f.read()
        self.assertLess(texto.index(f" {self.marca}\n"), texto.index(f" {self.marca + 60}\n"))
        self.assertEqual(cb.validar(texto, self.ahora), series)


class TestLeer(unittest.TestCase):

    def test_no_sigue_enlaces_ni_lee_tuberias(self):
        with tempfile.TemporaryDirectory() as cola, mock.patch.object(cb, "COLA", cola):
            secreto = os.path.join(cola, "secreto")
            with open(secreto, "w") as f:
                f.write("algo")
            os.symlink(secreto, os.path.join(cola, "relleno-1700000000-enlace.om"))
            os.mkfifo(os.path.join(cola, "relleno-1700000000-tuberia.om"))
            with self.assertRaises(OSError):
                cb.leer("relleno-1700000000-enlace.om")
            with self.assertRaises(ValueError):
                cb.leer("relleno-1700000000-tuberia.om")


class TestCargar(unittest.TestCase):

    def correr(self, texto, promtool):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(cb, "COLA", d), mock.patch.object(cb, "TRABAJO", d), mock.patch.object(cb, "PROMTOOL", promtool):
            with open(os.path.join(d, "relleno-1700000000-dht22_esp32c3_01.om"), "w") as f:
                f.write(texto)
            codigo = cb.main()
            return codigo, sorted(n for n in os.listdir(d) if n.endswith(".om"))

    def test_aparta_un_archivo_que_no_pasa_la_validacion(self):
        codigo, quedan = self.correr("basura\n# EOF\n", "/bin/true")
        self.assertEqual((codigo, quedan), (1, ["rechazado-relleno-1700000000-dht22_esp32c3_01.om"]))

    def test_si_falla_promtool_lo_deja_para_reintentar(self):
        texto = rp.openmetrics("dht22_esp32c3_01", ETIQUETAS, lecturas(int(time.time()) - 6 * 3600, 3), OFFSETS)
        codigo, quedan = self.correr(texto, "/bin/false")
        self.assertEqual((codigo, quedan), (1, ["relleno-1700000000-dht22_esp32c3_01.om"]))


if __name__ == "__main__":
    unittest.main()
