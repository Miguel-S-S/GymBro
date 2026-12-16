"""Etapa 9b-5: pruebas de evaluar_explicaciones.py con la API simulada (sin red ni modelo)."""
import contextlib
import io
import itertools
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import requests  # noqa: E402

import evaluar_explicaciones as ev  # noqa: E402

API = "http://api.prueba"
TEXTO = "TEXTO-QUE-NO-DEBE-GUARDARSE"
NOMBRE = "NOMBRE-DE-SOCIO"


class Respuesta:
    def __init__(self, cuerpo, status=200):
        self.status_code = status
        self._cuerpo = cuerpo

    def json(self):
        return self._cuerpo


class ApiFalsa:
    """Responde por ruta; una ruta que no esta devuelve 404 y una excepcion como valor se lanza."""

    def __init__(self, rutas):
        self.rutas = rutas
        self.pedidos = []

    def get(self, url, headers, timeout):
        ruta = url.removeprefix(API)
        self.pedidos.append((ruta, headers["Authorization"]))
        valor = self.rutas.get(ruta, Respuesta(None, 404))
        if isinstance(valor, Exception):
            raise valor
        return valor if isinstance(valor, Respuesta) else Respuesta(valor)


def explicacion(fuente, motivo=None, modelo=None):
    return {"fuente": fuente, "motivoPlantilla": motivo, "modelo": modelo, "general": TEXTO, "aviso": TEXTO,
            "lineas": [{"lineaId": "l1", "ejercicio": TEXTO, "texto": TEXTO}]}


def api_con(*respuestas):
    """Un socio con una prescripcion por cada respuesta."""
    rutas = {"/api/Socio": [{"id": "s1", "nombreCompleto": NOMBRE}],
             "/api/Socio/s1/prescripciones": [{"id": f"p{i}", "nombreSocio": NOMBRE} for i in range(len(respuestas))]}
    for i, r in enumerate(respuestas):
        rutas[f"/api/Socio/s1/prescripciones/p{i}/explicacion"] = r
    return ApiFalsa(rutas)


def registro(fuente, latencia, motivo=None, modelo=None):
    return {"fuente": fuente, "motivoPlantilla": motivo, "modelo": modelo, "latencia_ms": latencia}


class ResumenTests(unittest.TestCase):
    def test_cuenta_por_motivo_y_calcula_porcentaje_y_latencias(self):
        r = ev.resumir([
            registro("modelo", 100.0, modelo="m1"),
            registro("plantilla", 200.0, "G2"),
            registro("plantilla", 300.0, "G2"),
            registro("plantilla", 1000.0, "modelo_no_disponible"),
        ])
        self.assertEqual(4, r["total"])
        self.assertEqual(1, r["fuente_modelo"])
        self.assertEqual(25.0, r["porcentaje_modelo"])
        self.assertEqual({"G1": 0, "G2": 2, "G3": 0, "G4": 0, "G5": 0, "modelo_no_disponible": 1, "otros": 0},
                         r["motivos_plantilla"])
        self.assertEqual(400.0, r["latencia_media_ms"])
        self.assertEqual(250.0, r["latencia_mediana_ms"])
        self.assertEqual(1000.0, r["latencia_max_ms"])
        self.assertEqual(["m1"], r["modelos"])


class MedicionTests(unittest.TestCase):
    def test_mide_la_latencia_del_lado_del_cliente_y_agrupa_los_motivos_desconocidos(self):
        api = api_con(explicacion("modelo", modelo="m1"), explicacion("plantilla", "algo-nuevo"))
        reloj = itertools.count(step=2).__next__  # cada llamada dura 2 segundos
        registros, errores = ev.medir(api, API, "t", None, None, 5, reloj=reloj)
        self.assertEqual([2000.0, 2000.0], [r["latencia_ms"] for r in registros])
        self.assertEqual("otros", registros[1]["motivoPlantilla"])
        self.assertEqual([], errores)
        self.assertTrue(all(auth == "Bearer t" for _, auth in api.pedidos))

    def test_con_socios_indicados_no_lista_y_respeta_el_limite(self):
        api = api_con(*[explicacion("modelo", modelo="m1")] * 3)
        registros, _ = ev.medir(api, API, "t", ["s1"], 2, 5)
        self.assertEqual(2, len(registros))
        self.assertNotIn("/api/Socio", [ruta for ruta, _ in api.pedidos])

    def test_una_llamada_fallida_se_registra_y_no_entra_en_el_resumen(self):
        api = api_con(explicacion("modelo", modelo="m1"), Respuesta(None, 500), requests.Timeout())
        registros, errores = ev.medir(api, API, "t", None, None, 5)
        self.assertEqual(1, len(registros))
        self.assertEqual(["HTTP 500", "Timeout"], [e["error"] for e in errores])

    def test_sin_socios_sin_prescripciones_o_todo_fallido_explica_el_motivo(self):
        casos = [
            (ApiFalsa({"/api/Socio": []}), "No hay socios"),
            (api_con(), "no tienen prescripciones"),
            (api_con(Respuesta(None, 500)), "HTTP 500"),
            (ApiFalsa({"/api/Socio": Respuesta(None, 403)}), "HTTP 403"),
            (ApiFalsa({"/api/Socio": Respuesta(None, 401)}), "401"),
        ]
        for api, esperado in casos:
            with self.subTest(esperado=esperado), self.assertRaisesRegex(ev.ErrorMedicion, esperado):
                ev.medir(api, API, "t", None, None, 5)


class ProgramaTests(unittest.TestCase):
    def ejecutar(self, api, carpeta, token="t"):
        salida, errores = io.StringIO(), io.StringIO()
        entorno = {"GYMBRO_API_URL": API, "GYMBRO_API_TOKEN": token}
        with mock.patch.dict(os.environ, entorno), contextlib.redirect_stdout(salida), contextlib.redirect_stderr(errores):
            codigo = ev.main(["--salida", carpeta], sesion=api)
        return codigo, salida.getvalue(), errores.getvalue()

    def test_guarda_ids_y_conteos_sin_textos_ni_datos_del_socio(self):
        with tempfile.TemporaryDirectory() as carpeta:
            codigo, salida, _ = self.ejecutar(api_con(explicacion("modelo", modelo="m1"), explicacion("plantilla", "G4")), carpeta)
            archivos = list(Path(carpeta).glob("*.json"))
            self.assertEqual(0, codigo)
            self.assertEqual(1, len(archivos))
            guardado = archivos[0].read_text(encoding="utf-8")
        for prohibido in (TEXTO, NOMBRE):
            self.assertNotIn(prohibido, guardado)
            self.assertNotIn(prohibido, salida)
        datos = json.loads(guardado)
        self.assertEqual(2, datos["resumen"]["total"])
        self.assertEqual(["p0", "p1"], [r["prescripcionId"] for r in datos["detalle"]])
        self.assertIn("fecha", datos)

    def test_sin_datos_o_sin_token_sale_con_codigo_1_y_no_escribe(self):
        for api, token, esperado in ((api_con(), "t", "prescripciones"), (api_con(), "", "GYMBRO_API_TOKEN")):
            with self.subTest(esperado=esperado), tempfile.TemporaryDirectory() as carpeta:
                codigo, _, errores = self.ejecutar(api, carpeta, token)
                self.assertEqual(1, codigo)
                self.assertIn(esperado, errores)
                self.assertEqual([], list(Path(carpeta).iterdir()))


if __name__ == "__main__":
    unittest.main()
