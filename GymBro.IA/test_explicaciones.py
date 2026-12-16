"""Etapa 9b-4: pruebas del endpoint de explicacion con Ollama reemplazado por un doble (python -m unittest discover -s GymBro.IA -p "test_*.py")."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from explicaciones import PeticionExplicacion, armar_mensajes  # noqa: E402

HECHOS = {
    "general": {
        "origen": "rutina inicial determinista", "estado": "aprobada", "objetivo": "mantenimiento", "nivel": "intermedio",
        "cantidadEjercicios": 1, "seriesTotales": 3, "zonasOmitidas": [], "filtroEquipamiento": False,
    },
    "lineas": [{
        "lineaId": "aaaa-1", "orden": 1, "ejercicio": "Sentadilla con barra", "zona": "piernas", "series": 3, "minimo": 8,
        "maximo": 12, "unidad": "repeticiones", "rir": 2, "descansoSegundos": 90,
        "origenDosis": "la tabla de dosificacion del catalogo",
    }],
}
PEDIDO = {"hechos": HECHOS}
RESPUESTA = '{"general": "Rutina de 1 ejercicio.", "lineas": [{"lineaId": "aaaa-1", "texto": "Sentadilla con barra: 3 series."}]}'


class ExplicacionesTests(unittest.TestCase):
    def setUp(self):
        self.cliente = TestClient(main.app)

    @mock.patch.dict(os.environ, {"OLLAMA_MODELO_GENERACION": "modelo-prueba"})
    @mock.patch("explicaciones.ollama.chat", return_value={"message": {"content": RESPUESTA}})
    def test_devuelve_el_texto_del_modelo_y_pide_json_con_temperatura_0(self, chat):
        r = self.cliente.post("/explicar-prescripcion", json=PEDIDO)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["modelo"], "modelo-prueba")
        self.assertIn("lineas", json.loads(r.json()["respuesta"]))
        args = chat.call_args.kwargs
        self.assertEqual(args["model"], "modelo-prueba")
        self.assertEqual(args["format"], "json")
        self.assertEqual(args["options"]["temperature"], 0)
        self.assertIn("aaaa-1", args["messages"][1]["content"])
        self.assertIn("Sentadilla con barra", args["messages"][1]["content"])

    @mock.patch.dict(os.environ, {"OLLAMA_MODELO_GENERACION": ""})
    def test_sin_modelo_configurado_responde_503(self):
        self.assertEqual(self.cliente.post("/explicar-prescripcion", json=PEDIDO).status_code, 503)

    @mock.patch.dict(os.environ, {"OLLAMA_MODELO_GENERACION": "modelo-prueba"})
    @mock.patch("explicaciones.ollama.chat", side_effect=ConnectionError("apagado"))
    def test_ollama_caido_responde_503(self, _):
        self.assertEqual(self.cliente.post("/explicar-prescripcion", json=PEDIDO).status_code, 503)

    def test_sin_hechos_o_sin_lineas_responde_422(self):
        self.assertEqual(self.cliente.post("/explicar-prescripcion", json={}).status_code, 422)
        self.assertEqual(self.cliente.post("/explicar-prescripcion", json={"hechos": {**HECHOS, "lineas": []}}).status_code, 422)

    def test_los_mensajes_no_llevan_datos_de_salud_aunque_el_pedido_los_traiga(self):
        # Campos de salud intrusos en distintos niveles: el esquema los descarta y no llegan al modelo.
        sucio = json.loads(json.dumps(PEDIDO))
        sucio["hechos"]["general"].update({"imc": 31.2, "hipertension": True, "diabetes": False, "limitacionRodilla": "Moderada"})
        sucio["hechos"]["lineas"][0].update({"nivelLimitacion": "Grave", "imc": 31.2})
        sucio["paciente"] = {"hipertension": True}
        texto = "\n".join(m["content"] for m in armar_mensajes(PeticionExplicacion(**sucio))).lower()
        for prohibido in ("imc", "hipertension", "diabetes", "limitacion", "rodilla", "grave", "31.2", "paciente"):
            self.assertNotIn(prohibido, texto)

    def test_el_mensaje_de_sistema_pide_usar_solo_los_datos_y_prohibe_inventar(self):
        sistema = armar_mensajes(PeticionExplicacion(**PEDIDO))[0]["content"]
        for frase in ("SOLO los datos", "No agregues ejercicios", "consejos de alimentacion", "en segundos", "JSON"):
            self.assertIn(frase, sistema)

    def test_el_usuario_recibe_los_hechos_sin_valores_nulos(self):
        usuario = armar_mensajes(PeticionExplicacion(**PEDIDO))[1]["content"]
        datos = json.loads(usuario[usuario.index("{"):])
        self.assertEqual(datos["lineas"][0]["series"], 3)
        self.assertNotIn("rol", datos["lineas"][0])
        self.assertNotIn("protocoloVersion", datos["general"])

    @mock.patch.dict(os.environ, {"OLLAMA_MODELO_GENERACION": "modelo-prueba"})
    @mock.patch("explicaciones.ollama.chat", return_value={"message": {"content": "esto no es json"}})
    def test_no_valida_la_salida_la_devuelve_tal_cual(self, _):
        # La verificacion (G1 a G5) la hace GymBro.Api; este servicio solo transporta el texto del modelo.
        r = self.cliente.post("/explicar-prescripcion", json=PEDIDO)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["respuesta"], "esto no es json")


if __name__ == "__main__":
    unittest.main()
