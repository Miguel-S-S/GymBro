"""Pruebas de la Etapa 9a-3 (traducción del catálogo). Sin base ni Ollama: cursor y traductor falsos, datos sintéticos."""
import contextlib
import io
import json
import unittest
import urllib.error

import traducir_catalogo as t


class TraductorFalso:
    def __init__(self, respuestas):
        self.respuestas = respuestas
        self.pedidos = []

    def __call__(self, mensajes):
        self.pedidos.append(mensajes)
        texto = mensajes[-1]["content"].rsplit("\n", 1)[1]   # el texto a traducir es la última línea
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

    def test_limpia_etiquetas_variadas(self):
        for salida in ("Traducción al español: Curl con barra", "**Traducción:** Curl con barra",
                       "Nombre traducido: Curl con barra", "Here is the translation: Curl con barra",
                       "Aquí está la traducción: Curl con barra", "Respuesta: Curl con barra",
                       "```\nCurl con barra\n```", "Sure! Curl con barra", "¡Claro! Traducción: Curl con barra"):
            self.assertEqual(t.limpiar_salida(salida, "nombre"), "Curl con barra", salida)

    def test_limpia_salidas_multilinea_con_explicacion(self):
        self.assertEqual(t.limpiar_salida("Traducción:\nCurl con barra\n\nNota: se usó el glosario.", "nombre"),
                         "Curl con barra")
        self.assertEqual(t.limpiar_salida("Curl con barra\n(Note: 'barbell' = barra)", "nombre"), "Curl con barra")
        self.assertEqual(t.limpiar_salida("Curl con barra (Nota: traducción literal)", "nombre"), "Curl con barra")
        self.assertEqual(t.limpiar_salida("Esta traducción respeta el glosario:\nCurl con barra", "nombre"), "Curl con barra")

    def test_nombre_sin_punto_final_pero_el_texto_libre_lo_conserva(self):
        self.assertEqual(t.limpiar_salida("Curl con barra.", "nombre"), "Curl con barra")
        self.assertEqual(t.limpiar_salida("Levante la barra.", "ejecucion"), "Levante la barra.")

    def test_dos_traducciones_distintas_no_se_adivinan(self):
        limpia = t.limpiar_salida("Curl con barra\nCurl de bíceps con barra", "nombre")
        self.assertFalse(t.salida_valida("Barbell Curl", limpia, "nombre"))

    def test_guardas_rechazan_restos_de_explicacion(self):
        self.assertFalse(t.salida_valida("Barbell Curl", "Traducción: Curl con barra", "nombre"))
        self.assertFalse(t.salida_valida("Barbell Curl", "Curl con barra (translation)", "nombre"))
        self.assertFalse(t.salida_valida("Barbell Curl", "Curl con barra: flexión de codo", "nombre"))
        self.assertFalse(t.salida_valida("Barbell Curl", "Barbell Curl -> Curl con barra", "nombre"))
        self.assertFalse(t.salida_valida("Glute Kickback",
                                         "Patada de glúteo de pie apoyando las manos en la máquina y extendiendo la cadera", "nombre"))


class ContextoNombreTests(unittest.TestCase):
    def setUp(self):
        self.g = t.cargar_glosario()

    def test_el_nombre_lleva_contexto_de_referencia_y_los_demas_campos_no(self):
        traductor = TraductorFalso(RESPUESTAS)
        t.traducir_fila(dict(zip(t.COLUMNAS, FILA)), self.g, traductor)
        por_texto = {p[-1]["content"].rsplit("\n", 1)[1]: p[-1]["content"] for p in traductor.pedidos}
        nombre = por_texto["Barbell Front Raise"]
        self.assertIn("solo como referencia", nombre)
        self.assertIn("Músculo principal: Hombros", nombre)              # ya traducido por diccionario
        self.assertIn("Preparación: Grasp barbell with overhand grip.", nombre)
        self.assertIn("Ejecución: Raise barbell forward.", nombre)
        self.assertIn("Devolvé solo el nombre traducido", nombre)
        self.assertTrue(nombre.endswith("\nBarbell Front Raise"))     # el texto a traducir va al final, aparte
        self.assertNotIn("referencia", por_texto["Grasp barbell with overhand grip."])

    def test_el_glosario_del_nombre_sale_solo_del_nombre(self):
        traductor = TraductorFalso(RESPUESTAS)
        t.traducir_fila(dict(zip(t.COLUMNAS, FILA)), self.g, traductor)
        sistema = next(p[0]["content"] for p in traductor.pedidos if p[-1]["content"].endswith("Barbell Front Raise"))
        self.assertNotIn("Grip", sistema.split("glosario obligatorio:")[1].split("Devolvé")[0].replace("grip", ""))

    def test_el_extracto_se_corta_en_una_palabra(self):
        texto = "palabra " * 100
        corto = t.extracto(texto, 50)
        self.assertLessEqual(len(corto), 53)
        self.assertTrue(corto.endswith("palabra..."))
        self.assertEqual(t.extracto("  Dos\n líneas  "), "Dos líneas")

    def test_sin_contexto_disponible_no_se_agrega_el_bloque(self):
        mensajes = t.armar_mensajes("Glute Kickback", "nombre", {}, {})
        self.assertNotIn("referencia", mensajes[-1]["content"])


class RespuestaFalsa:
    def __init__(self, contenido):
        self.cuerpo = json.dumps({"message": {"content": contenido}}).encode("utf-8")

    def read(self):
        return self.cuerpo

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class RespuestaCruda(RespuestaFalsa):
    def __init__(self, cuerpo):
        self.cuerpo = cuerpo


def abrir_que_falla(errores, contenido="Curl con barra"):
    """urlopen falso: lanza los errores de la lista en orden y después responde."""
    llamadas = []

    def abrir(pedido, timeout):
        llamadas.append(timeout)
        if errores:
            raise errores.pop(0)
        return RespuestaFalsa(contenido)
    return abrir, llamadas


def error_http(codigo):
    return urllib.error.HTTPError("http://x/api/chat", codigo, "error", {}, None)


class ReintentosTests(unittest.TestCase):
    def crear(self, errores, reintentos=2):
        abrir, llamadas = abrir_que_falla(errores)
        esperas = []
        traductor = t.TraductorOllama("m", "http://x", timeout=42, reintentos=reintentos, espera=5,
                                      dormir=esperas.append, abrir=abrir, avisar=lambda _m: None)
        return traductor, llamadas, esperas

    def test_reintenta_ante_timeout_y_url_error_con_espera_creciente(self):
        traductor, llamadas, esperas = self.crear([TimeoutError("timed out"), urllib.error.URLError("refused")])
        self.assertEqual(traductor([]), "Curl con barra")
        self.assertEqual(llamadas, [42, 42, 42])     # usa el timeout configurado
        self.assertEqual(esperas, [5, 10])

    def test_reintenta_http_5xx(self):
        traductor, llamadas, _ = self.crear([error_http(500)])
        self.assertEqual(traductor([]), "Curl con barra")
        self.assertEqual(len(llamadas), 2)

    def test_agotados_los_reintentos_lanza_error_de_traduccion(self):
        traductor, llamadas, _ = self.crear([TimeoutError()] * 3)
        with self.assertRaises(t.ErrorTraduccion):
            traductor([])
        self.assertEqual(len(llamadas), 3)

    def test_http_404_no_se_reintenta(self):
        traductor, llamadas, esperas = self.crear([error_http(404)])
        with self.assertRaises(t.ErrorTraduccion):
            traductor([])
        self.assertEqual((len(llamadas), esperas), (1, []))

    def test_respuesta_inesperada_es_error_de_la_fila(self):
        traductor = t.TraductorOllama("m", "http://x", abrir=lambda p, timeout: RespuestaCruda(b'{"error": "sin memoria"}'),
                                      dormir=lambda _s: None, avisar=lambda _m: None)
        with self.assertRaises(t.ErrorTraduccion):
            traductor([])

    def test_sin_reintentos(self):
        traductor, llamadas, _ = self.crear([TimeoutError()], reintentos=0)
        with self.assertRaises(t.ErrorTraduccion):
            traductor([])
        self.assertEqual(len(llamadas), 1)


class LoteTests(unittest.TestCase):
    def setUp(self):
        self.g = t.cargar_glosario()

    def test_traduce_guarda_el_original_y_la_version(self):
        cur = CursorFalso([FILA])
        resumen = t.ejecutar_lote(cur, self.g, TraductorFalso(RESPUESTAS), "glosario-1.0/falso", 10, False, salida=lambda _m: None)
        self.assertEqual(resumen, {"pendientes": 1, "traducidos": 1, "fallidos": 0, "errores": 0, "confirmados": 0})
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


def fila(n):
    return (f"e{n}",) + FILA[1:]


class TraductorQueFalla(TraductorFalso):
    """Lanza ErrorTraduccion en las llamadas indicadas (contadas desde 1)."""

    def __init__(self, respuestas, fallar_en):
        super().__init__(respuestas)
        self.fallar_en = set(fallar_en)

    def __call__(self, mensajes):
        if len(self.pedidos) + 1 in self.fallar_en:
            self.pedidos.append(mensajes)
            raise t.ErrorTraduccion("TimeoutError tras 3 intento(s)")
        return super().__call__(mensajes)


class CommitYErroresTests(unittest.TestCase):
    def setUp(self):
        self.g = t.cargar_glosario()
        self.commits = []

    def lote(self, filas, traductor, **kw):
        cur = CursorFalso(filas)
        mensajes = []
        kw.setdefault("confirmar", lambda: self.commits.append(sum("UPDATE" in s for s, _ in cur.ejecutados)))
        resumen = t.ejecutar_lote(cur, self.g, traductor, "v", 10, kw.pop("dry_run", False), salida=mensajes.append, **kw)
        return resumen, cur, mensajes

    def test_por_defecto_confirma_cada_fila(self):
        resumen, _, _ = self.lote([fila(1), fila(2), fila(3)], TraductorFalso(RESPUESTAS))
        self.assertEqual(self.commits, [1, 2, 3])
        self.assertEqual(resumen["confirmados"], 3)

    def test_commit_cada_n_y_el_resto_al_final(self):
        filas = [fila(i) for i in range(5)]
        resumen, _, _ = self.lote(filas, TraductorFalso(RESPUESTAS), commit_cada=2)
        self.assertEqual(self.commits, [2, 4, 5])
        self.assertEqual(resumen["confirmados"], 5)

    def test_dry_run_no_confirma(self):
        resumen, cur, _ = self.lote([fila(1)], TraductorFalso(RESPUESTAS), dry_run=True)
        self.assertEqual((self.commits, resumen["confirmados"]), ([], 0))
        self.assertFalse(any("UPDATE" in sql for sql, _ in cur.ejecutados))

    def test_una_fila_con_error_de_red_se_salta_sin_sql_y_el_lote_sigue(self):
        # 3 llamadas al modelo por fila (nombre, preparación, ejecución): la 5.ª cae en la fila 2
        resumen, cur, mensajes = self.lote([fila(1), fila(2), fila(3)], TraductorQueFalla(RESPUESTAS, {5}))
        self.assertEqual((resumen["traducidos"], resumen["errores"]), (2, 1))
        guardadas = [p[-1] for s, p in cur.ejecutados if "UPDATE" in s]
        self.assertEqual(guardadas, ["e1", "e3"])
        self.assertEqual(self.commits, [1, 2])
        self.assertTrue(any(m.startswith("[ERROR] 2/3 e2") for m in mensajes))

    def test_se_detiene_tras_errores_seguidos_y_conserva_lo_confirmado(self):
        traductor = TraductorQueFalla(RESPUESTAS, {4, 5, 6})  # fallan las filas 2 y 3 (una llamada cada una)
        resumen, cur, mensajes = self.lote([fila(i) for i in range(1, 6)], traductor, max_errores_seguidos=2)
        self.assertTrue(resumen.get("detenido"))
        self.assertEqual((resumen["traducidos"], resumen["errores"]), (1, 2))
        self.assertEqual(self.commits, [1])
        self.assertTrue(any(m.startswith("[DETENIDO]") for m in mensajes))

    def test_sin_tope_de_errores_sigue_hasta_el_final(self):
        traductor = TraductorQueFalla(RESPUESTAS, {1, 2, 3})  # fallan las filas 1, 2 y 3 (una llamada cada una)
        resumen, _, _ = self.lote([fila(i) for i in range(1, 6)], traductor, max_errores_seguidos=0)
        self.assertNotIn("detenido", resumen)
        self.assertEqual((resumen["traducidos"], resumen["errores"]), (2, 3))


class ParametrosTests(unittest.TestCase):
    def test_valores_por_defecto_compatibles(self):
        a = t.crear_parser().parse_args([])
        self.assertEqual((a.dry_run, a.limite, a.muestra), (False, 1000, None))
        self.assertEqual((a.commit_cada, a.reintentos, a.timeout, a.max_errores_seguidos), (1, 2, 300, 3))

    def test_flags_nuevos_y_validacion(self):
        a = t.crear_parser().parse_args(["--dry-run", "--limite", "20", "--commit-cada", "5", "--reintentos", "0",
                                         "--timeout", "600"])
        self.assertEqual((a.dry_run, a.limite, a.commit_cada, a.reintentos, a.timeout), (True, 20, 5, 0, 600))
        for malos in (["--commit-cada", "0"], ["--reintentos", "-1"], ["--timeout", "0"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                t.crear_parser().parse_args(malos)


if __name__ == "__main__":
    unittest.main()
