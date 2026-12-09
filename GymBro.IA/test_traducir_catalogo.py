"""Pruebas de la Etapa 9a-3 (traducción del catálogo). Sin base ni Ollama: cursor y traductor falsos, datos sintéticos."""
import json
import unittest

import traducir_catalogo as t


class TraductorFalso:
    def __init__(self, respuestas):
        self.respuestas = respuestas
        self.pedidos = []

    def __call__(self, mensajes):
        self.pedidos.append(mensajes)
        texto = mensajes[-1]["content"].split("\n", 1)[1]
        return self.respuestas.get(texto, "")


class CursorFalso:
    def __init__(self, filas):
        self.filas = filas
        self.ejecutados = []

    def execute(self, sql, params=None):
        self.ejecutados.append((sql, params))

    def fetchall(self):
        return self.filas


FILA = ("e1", "Barbell Front Raise", "Grasp barbell with overhand grip.", "Raise barbell forward. Return and repeat.",
        "Shoulder", "Pectoralis Major, Clavicular, Serratus Anterior", "Trapezius, Upper, Wrist Extensors")

RESPUESTAS = {
    "Barbell Front Raise": "Elevación frontal con barra",
    "Grasp barbell with overhand grip.": "Sujete la barra con agarre prono.",
    "Raise barbell forward. Return and repeat.": "Levante la barra hacia adelante. Vuelva y repita.",
}


class GlosarioTests(unittest.TestCase):
    def setUp(self):
        self.g = t.cargar_glosario()

    def test_el_glosario_tiene_version_y_las_tres_secciones(self):
        self.assertTrue(self.g["version"].startswith("glosario-"))
        for seccion in ("musculo_principal", "musculos", "terminos"):
            self.assertTrue(self.g[seccion])

    def test_listas_de_musculos_por_diccionario_sin_modelo(self):
        self.assertEqual(t.traducir_lista_musculos("Trapezius, Upper, Wrist Extensors", self.g),
                         "Trapecio, superior, Extensores de muñeca")
        self.assertEqual(t.traducir_lista_musculos("None", self.g), "Ninguno")
        self.assertIsNone(t.traducir_lista_musculos("Trapezius, Musculo Inventado", self.g))

    def test_musculo_principal_por_diccionario(self):
        self.assertEqual(t.traducir_musculo_principal("Upper Arms", self.g), "Brazos")
        self.assertEqual(t.traducir_musculo_principal("calves", self.g), "Pantorrillas")
        self.assertIsNone(t.traducir_musculo_principal("Tail", self.g))

    def test_solo_pasa_al_modelo_los_terminos_que_aparecen(self):
        terminos = t.terminos_relevantes("Seated Cable Row", self.g)
        self.assertEqual(terminos.get("Cable"), "polea")
        self.assertEqual(terminos.get("Row"), "remo")
        self.assertNotIn("Barbell", terminos)
        self.assertNotIn("Upright Row", terminos)


class GuardasTests(unittest.TestCase):
    def test_salidas_invalidas(self):
        self.assertFalse(t.salida_valida("Barbell Curl", "", "nombre"))
        self.assertFalse(t.salida_valida("Barbell Curl", "Curl con barra\nNota: ...", "nombre"))
        self.assertFalse(t.salida_valida("Barbell Curl", "Barbell Curl", "nombre"))
        self.assertFalse(t.salida_valida("Raise the bar.", "x" * 200, "ejecucion"))
        self.assertTrue(t.salida_valida("Barbell Curl", "Curl con barra", "nombre"))

    def test_limpia_prefijos_y_comillas(self):
        self.assertEqual(t.limpiar_salida('Traducción: "Curl con barra"'), "Curl con barra")


class LoteTests(unittest.TestCase):
    def setUp(self):
        self.g = t.cargar_glosario()

    def test_traduce_guarda_el_original_y_la_version(self):
        cur = CursorFalso([FILA])
        resumen = t.ejecutar_lote(cur, self.g, TraductorFalso(RESPUESTAS), "glosario-1.0/falso", 10, False, salida=lambda _m: None)
        self.assertEqual(resumen, {"pendientes": 1, "traducidos": 1, "fallidos": 0})
        sql, params = cur.ejecutados[-1]
        self.assertIn("UPDATE ejercicios", sql)
        self.assertIn("traduccion_version IS NULL", sql)   # reejecutable: no pisa lo ya traducido
        self.assertEqual(params[0], "Elevación frontal con barra")
        self.assertEqual(params[3], "Hombros")
        self.assertEqual(params[4], "Pectoral mayor, clavicular, Serrato anterior")
        original = json.loads(params[6])
        self.assertEqual(original["nombre"], "Barbell Front Raise")
        self.assertEqual(original["estabilizadores"], "Trapezius, Upper, Wrist Extensors")
        self.assertEqual(params[7:], ("glosario-1.0/falso", "e1"))

    def test_solo_selecciona_ejercicios_del_dataset_sin_traducir(self):
        cur = CursorFalso([])
        t.ejecutar_lote(cur, self.g, TraductorFalso({}), "v", 5, False, salida=lambda _m: None)
        sql, params = cur.ejecutados[0]
        self.assertIn("origen = 'Dataset'", sql)
        self.assertIn("traduccion_version IS NULL", sql)
        self.assertEqual(params, (5,))

    def test_si_un_campo_falla_la_fila_no_se_guarda(self):
        respuestas = dict(RESPUESTAS)
        respuestas["Raise barbell forward. Return and repeat."] = ""
        cur = CursorFalso([FILA])
        mensajes = []
        resumen = t.ejecutar_lote(cur, self.g, TraductorFalso(respuestas), "v", 10, False, salida=mensajes.append)
        self.assertEqual(resumen["fallidos"], 1)
        self.assertFalse(any("UPDATE" in sql for sql, _ in cur.ejecutados))
        self.assertIn("ejecucion", mensajes[0])

    def test_dry_run_no_escribe(self):
        cur = CursorFalso([FILA])
        resumen = t.ejecutar_lote(cur, self.g, TraductorFalso(RESPUESTAS), "v", 10, True, salida=lambda _m: None)
        self.assertEqual(resumen["traducidos"], 1)
        self.assertFalse(any("UPDATE" in sql for sql, _ in cur.ejecutados))

    def test_el_pedido_al_modelo_lleva_el_glosario(self):
        traductor = TraductorFalso(RESPUESTAS)
        t.traducir_fila(dict(zip(t.COLUMNAS, FILA)), self.g, traductor)
        sistema = traductor.pedidos[0][0]["content"]
        self.assertIn("Barbell = barra", sistema)
        self.assertIn("Front Raise = elevación frontal", sistema)


if __name__ == "__main__":
    unittest.main()
