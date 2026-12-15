"""Pruebas de la Etapa 9a-3 (traducción del catálogo). Sin base, sin Ollama y sin llamar a ninguna API real: cursor y
traductor falsos, datos sintéticos y un servidor HTTP local que imita la API compatible con OpenAI de Groq y Gemini."""
import contextlib
import http.server
import io
import json
import threading
import types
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
        self.assertEqual((a.commit_cada, a.reintentos, a.timeout, a.max_errores_seguidos), (1, 2, None, 3))
        self.assertEqual((a.proveedor, a.modelo, a.pausa, a.max_espera_429), ("ollama", None, None, 90))

    def test_flags_nuevos_y_validacion(self):
        a = t.crear_parser().parse_args(["--dry-run", "--limite", "20", "--commit-cada", "5", "--reintentos", "0",
                                         "--timeout", "600"])
        self.assertEqual((a.dry_run, a.limite, a.commit_cada, a.reintentos, a.timeout), (True, 20, 5, 0, 600))
        for malos in (["--commit-cada", "0"], ["--reintentos", "-1"], ["--timeout", "0"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                t.crear_parser().parse_args(malos)


class ServidorSimulado:
    """Servidor HTTP local que imita /chat/completions de una API compatible con OpenAI. `guion` es una lista de
    respuestas (codigo, cabeceras, cuerpo) que se consumen en orden; cuando se acaba, traduce con `respuestas`."""

    def __init__(self, guion=None, respuestas=None, envoltura=""):
        self.guion, self.respuestas, self.envoltura = list(guion or []), respuestas or {}, envoltura
        self.pedidos = []
        servidor = self

        class Manejador(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                servidor.pedidos.append({"ruta": self.path, "auth": self.headers.get("Authorization"), "cuerpo": cuerpo})
                if servidor.guion:
                    codigo, cabeceras, texto = servidor.guion.pop(0)
                else:
                    original = cuerpo["messages"][-1]["content"].rsplit("\n", 1)[1]
                    contenido = servidor.envoltura + servidor.respuestas.get(original, "")
                    codigo, cabeceras, texto = 200, {}, json.dumps({"choices": [{"message": {"role": "assistant", "content": contenido}}]})
                datos = texto.encode("utf-8")
                self.send_response(codigo)
                for k, v in cabeceras.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

        self.http = http.server.HTTPServer(("127.0.0.1", 0), Manejador)
        self.url = f"http://127.0.0.1:{self.http.server_port}/v1"
        self.hilo = threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    def __enter__(self):
        self.hilo.start()
        return self

    def __exit__(self, *_):
        self.http.shutdown()
        self.http.server_close()


def respuesta_ok(contenido):
    return 200, {}, json.dumps({"choices": [{"message": {"content": contenido}}]})


class ApiSimuladaTests(unittest.TestCase):
    """TraductorApi contra el servidor simulado, con urllib real y esperas registradas (sin dormir de verdad)."""

    def crear(self, servidor, proveedor="groq", modelo="qwen/qwen3.8-27b", **kwargs):
        self.esperas, self.avisos = [], []
        esfuerzo = kwargs.pop("esfuerzo", t.esfuerzo_por_defecto(proveedor, modelo))
        return t.TraductorApi(proveedor, modelo, "clave-de-prueba", url=servidor.url, esfuerzo=esfuerzo, timeout=5,
                              dormir=self.esperas.append, avisar=self.avisos.append, **kwargs)

    def test_pedido_compatible_con_openai_y_respuesta_limpia(self):
        with ServidorSimulado([respuesta_ok("<think>\n</think>\nCurl con barra")]) as s:
            self.assertEqual(self.crear(s)([{"role": "user", "content": "x"}]), "Curl con barra")
        pedido = s.pedidos[0]
        self.assertEqual(pedido["ruta"], "/v1/chat/completions")
        self.assertEqual(pedido["auth"], "Bearer clave-de-prueba")
        c = pedido["cuerpo"]
        self.assertEqual((c["model"], c["temperature"], c["seed"], c["reasoning_effort"], c["stream"]),
                         ("qwen/qwen3.8-27b", 0, 42, "none", False))

    def test_gemini_no_manda_semilla(self):
        with ServidorSimulado([respuesta_ok("Curl con barra")]) as s:
            self.crear(s, "gemini", "gemini-2.5-flash")([])
        self.assertNotIn("seed", s.pedidos[0]["cuerpo"])
        self.assertEqual(s.pedidos[0]["cuerpo"]["reasoning_effort"], "none")

    def test_429_espera_lo_que_pide_retry_after_y_no_gasta_reintentos(self):
        guion = [(429, {"retry-after": "2"}, '{"error": {"message": "Rate limit reached for tokens per minute"}}'),
                 (429, {"retry-after": "1.5"}, "{}"), respuesta_ok("Curl con barra")]
        with ServidorSimulado(guion) as s:
            self.assertEqual(self.crear(s, reintentos=0)([]), "Curl con barra")
        self.assertEqual(len(s.pedidos), 3)
        self.assertEqual(self.esperas, [2.5, 2.0])
        self.assertTrue(all("[LIMITE 429]" in a for a in self.avisos))

    def test_429_de_gemini_usa_retry_delay_del_cuerpo(self):
        cuerpo = json.dumps([{"error": {"code": 429, "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo",
                                                                    "retryDelay": "7s"}]}}])
        with ServidorSimulado([(429, {}, cuerpo), respuesta_ok("Curl con barra")]) as s:
            self.crear(s, "gemini", "gemini-2.5-flash")([])
        self.assertEqual(self.esperas, [7.5])

    def test_429_con_espera_larga_detiene_el_lote(self):
        with ServidorSimulado([(429, {"retry-after": "3600"}, '{"error": {"message": "tokens per day"}}')]) as s:
            with self.assertRaises(t.LoteDetenido) as ctx:
                self.crear(s, max_espera_429=90)([])
        self.assertIn("cuota diaria", str(ctx.exception))
        self.assertEqual(self.esperas, [])

    def test_429_repetidos_sin_fin_detienen_el_lote(self):
        guion = [(429, {"retry-after": "1"}, "{}")] * 4
        with ServidorSimulado(guion) as s:
            with self.assertRaises(t.LoteDetenido):
                self.crear(s, max_esperas_429=3)([])
        self.assertEqual(len(self.esperas), 3)

    def test_clave_rechazada_detiene_el_lote_sin_mostrar_la_clave(self):
        with ServidorSimulado([(401, {}, '{"error": {"message": "Invalid API Key"}}')]) as s:
            with self.assertRaises(t.LoteDetenido) as ctx:
                self.crear(s)([])
        self.assertNotIn("clave-de-prueba", str(ctx.exception))
        self.assertEqual(len(s.pedidos), 1)

    def test_5xx_se_reintenta_y_400_no(self):
        with ServidorSimulado([(503, {}, "{}"), respuesta_ok("Curl con barra")]) as s:
            self.assertEqual(self.crear(s, reintentos=1, espera=5)([]), "Curl con barra")
        self.assertEqual(self.esperas, [5])
        with ServidorSimulado([(400, {}, '{"error": {"message": "bad"}}')]) as s:
            with self.assertRaises(t.ErrorTraduccion) as ctx:
                self.crear(s, reintentos=2)([])
        self.assertNotIsInstance(ctx.exception, t.LoteDetenido)
        self.assertEqual(len(s.pedidos), 1)

    def test_respuesta_sin_choices_es_error_de_la_fila(self):
        with ServidorSimulado([(200, {}, '{"choices": []}')]) as s:
            with self.assertRaises(t.ErrorTraduccion):
                self.crear(s)([])

    def test_pausa_minima_entre_llamadas(self):
        instantes = iter([0.0, 0.5, 2.0])
        traductor = t.TraductorApi("groq", "m", "k", url="http://x", pausa=2.0, dormir=(esperas := []).append,
                                   reloj=lambda: next(instantes),
                                   abrir=lambda p, timeout: RespuestaCruda(b'{"choices": [{"message": {"content": "a"}}]}'))
        traductor([])
        traductor([])
        self.assertEqual(esperas, [1.5])

    def test_lote_completo_contra_la_api_simulada_guarda_version_con_proveedor(self):
        g = t.cargar_glosario()
        cur = CursorFalso([FILA])
        with ServidorSimulado(respuestas=RESPUESTAS, envoltura="<think></think>") as s:
            resumen = t.ejecutar_lote(cur, g, self.crear(s), "glosario-1.0/groq:qwen/qwen3.8-27b", 10, False,
                                      salida=lambda _m: None, confirmar=lambda: None)
        self.assertEqual((resumen["traducidos"], resumen["confirmados"]), (1, 1))
        _sql, params = cur.ejecutados[-1]
        self.assertEqual(params[0], "Elevación frontal con barra")
        self.assertEqual(json.loads(params[6])["nombre"], "Barbell Front Raise")
        self.assertEqual(params[7], "glosario-1.0/groq:qwen/qwen3.8-27b")


class TraductorQueSeDetiene(TraductorFalso):
    def __init__(self, respuestas, detener_en):
        super().__init__(respuestas)
        self.detener_en = detener_en

    def __call__(self, mensajes):
        if len(self.pedidos) + 1 == self.detener_en:
            self.pedidos.append(mensajes)
            raise t.LoteDetenido("límite de Groq (HTTP 429, pide esperar 3600 s)")
        return super().__call__(mensajes)


class CuotaAgotadaTests(unittest.TestCase):
    def test_cuota_agotada_detiene_el_lote_y_conserva_lo_confirmado(self):
        commits, mensajes = [], []
        cur = CursorFalso([fila(1), fila(2), fila(3)])
        resumen = t.ejecutar_lote(cur, t.cargar_glosario(), TraductorQueSeDetiene(RESPUESTAS, detener_en=4), "v", 10, False,
                                  salida=mensajes.append, confirmar=lambda: commits.append(1), max_errores_seguidos=0)
        self.assertEqual((resumen["traducidos"], resumen["confirmados"], resumen["errores"]), (1, 1, 1))
        self.assertTrue(resumen["detenido"])
        self.assertEqual(resumen["motivo"], "cuota o clave")
        self.assertEqual(sum("UPDATE" in sql for sql, _ in cur.ejecutados), 1)
        self.assertTrue(mensajes[-1].startswith("[DETENIDO] 2/3 e2"))


class ConfiguracionProveedorTests(unittest.TestCase):
    def args(self, *extra):
        return t.crear_parser().parse_args(list(extra))

    def test_sin_clave_termina_con_mensaje(self):
        with self.assertRaises(SystemExit) as ctx:
            t.crear_traductor(self.args("--proveedor", "groq"), entorno={})
        self.assertIn("GROQ_API_KEY", str(ctx.exception.code))

    def test_groq_por_defecto(self):
        traductor, etiqueta = t.crear_traductor(self.args("--proveedor", "groq"), entorno={"GROQ_API_KEY": "k"})
        self.assertEqual(etiqueta, "groq:qwen/qwen3.8-27b")
        self.assertEqual((traductor.url, traductor.timeout, traductor.pausa, traductor.esfuerzo),
                         ("https://api.groq.com/openai/v1/chat/completions", 60, 2.0, "none"))

    def test_modelo_y_esfuerzo_elegidos(self):
        traductor, etiqueta = t.crear_traductor(self.args("--proveedor", "groq", "--modelo", "openai/gpt-oss-120b"),
                                                entorno={"GROQ_API_KEY": "k"})
        self.assertEqual((etiqueta, traductor.esfuerzo), ("groq:openai/gpt-oss-120b", "low"))
        traductor, _ = t.crear_traductor(self.args("--proveedor", "gemini", "--esfuerzo-razonamiento", "omitir",
                                                   "--pausa", "0"), entorno={"GEMINI_API_KEY": "k"})
        self.assertEqual((traductor.esfuerzo, traductor.pausa, traductor.modelo), (None, 0, "gemini-2.5-flash"))

    def test_ollama_conserva_la_etiqueta_historica(self):
        traductor, etiqueta = t.crear_traductor(self.args(), entorno={"OLLAMA_MODELO_TRADUCCION": "phi3:latest"})
        self.assertEqual((etiqueta, traductor.timeout, traductor.url),
                         ("phi3:latest", 300, "http://localhost:11434/api/chat"))


class DiagnosticoOmitidosTests(unittest.TestCase):
    def setUp(self):
        self.g = t.cargar_glosario()
        self.respuestas = dict(RESPUESTAS)
        self.respuestas["Grasp barbell with overhand grip."] = "Sujete la barra.\nLuego, agarre prono."

    def test_motivo_de_cada_regla(self):
        casos = [("Barbell Curl", "", "nombre", "vacia"), ("a b", "x\ny", "preparacion", "varias lineas"),
                 ("Hack Squat", "hack squat", "nombre", "igual al original"),
                 ("Curl", "Curl con barra: variante", "nombre", "nombre con dos puntos que el original no tiene"),
                 ("Curl", "Curl con barra:", "nombre", "nombre con punto final o dos puntos"),
                 ("Raise the bar slowly to the top.", "Sube.", "ejecucion", "demasiado corta (5 vs 32 caracteres)"),
                 ("Barbell Curl", "Curl con barra", "nombre", None)]
        for original, traduccion, campo, esperado in casos:
            self.assertEqual(t.motivo_rechazo(original, traduccion, campo), esperado, (original, traduccion))
            self.assertEqual(t.salida_valida(original, traduccion, campo), esperado is None)

    def test_omitido_informa_regla_y_con_diagnostico_la_respuesta_cruda(self):
        mensajes = []
        t.ejecutar_lote(CursorFalso([FILA]), self.g, TraductorFalso(self.respuestas), "v", 10, True,
                        salida=mensajes.append, diagnostico=True)
        self.assertIn("[OMITIDO] 1/1 e1 (Barbell Front Raise)", mensajes[0])
        self.assertIn("preparacion: varias lineas", mensajes[0])
        self.assertTrue(any("respuesta cruda: 'Sujete la barra.\\nLuego, agarre prono.'" in m for m in mensajes))

    def test_sin_diagnostico_solo_la_linea_de_omitido(self):
        mensajes = []
        t.ejecutar_lote(CursorFalso([FILA]), self.g, TraductorFalso(self.respuestas), "v", 10, True, salida=mensajes.append)
        self.assertEqual(len(mensajes), 1)

    def test_registro_de_omitidos_solo_fuera_de_dry_run(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "omitidos.jsonl")
            t.ejecutar_lote(CursorFalso([FILA]), self.g, TraductorFalso(self.respuestas), "v", 10, True,
                            salida=lambda _m: None, ruta_omitidos=ruta)
            self.assertFalse(os.path.exists(ruta))
            t.ejecutar_lote(CursorFalso([FILA, fila(2)]), self.g, TraductorFalso(self.respuestas), "v", 10, False,
                            salida=lambda _m: None, ruta_omitidos=ruta)
            with open(ruta, encoding="utf-8") as f:
                registro = [json.loads(linea) for linea in f]
            self.assertEqual([r["id"] for r in registro], ["e1", "e2"])
            self.assertEqual(registro[0]["rechazos"][0]["motivo"], "varias lineas")
            self.assertEqual(t.leer_omitidos(ruta), ["e1", "e2"])
        self.assertEqual(t.leer_omitidos(None), [])

    def test_seleccion_por_ids_o_excluyendo_omitidos(self):
        cur = CursorFalso([])
        t.ejecutar_lote(cur, self.g, TraductorFalso({}), "v", 5, True, salida=lambda _m: None, ids=["a", "b"])
        sql, params = cur.ejecutados[0]
        self.assertIn("id::text = ANY(%s)", sql)
        self.assertIn("traduccion_version IS NULL", sql)
        self.assertEqual(params, (["a", "b"], 5))
        cur = CursorFalso([])
        t.ejecutar_lote(cur, self.g, TraductorFalso({}), "v", 5, True, salida=lambda _m: None, excluir=["a"])
        sql, params = cur.ejecutados[0]
        self.assertIn("NOT (id::text = ANY(%s))", sql)
        self.assertEqual(params, (["a"], 5))

    def test_flags_de_diagnostico(self):
        a = t.crear_parser().parse_args(["--ids", "x", "y", "--diagnostico", "--reintentar-omitidos"])
        self.assertEqual((a.ids, a.diagnostico, a.reintentar_omitidos), (["x", "y"], True, True))


class FalsosRechazosTests(unittest.TestCase):
    """Casos reales de la primera corrida con Groq (09/12/2026)."""

    def test_texto_que_ya_estaba_en_espanol_se_acepta_igual(self):
        original = "Posición inicial estándar de estiramiento."
        self.assertTrue(t.parece_espanol(original))
        self.assertIsNone(t.motivo_rechazo(original, original, "preparacion"))

    def test_texto_en_ingles_sin_traducir_se_sigue_rechazando(self):
        for original in ("Standard stretch starting position.", "Grasp the bar with an overhand grip.", "Hack Squat",
                         "Lower the weight slowly until the arms are extended."):
            self.assertFalse(t.parece_espanol(original), original)
            self.assertEqual(t.motivo_rechazo(original, original, "preparacion"), "igual al original")

    def test_dos_puntos_internos_si_el_original_los_tiene(self):
        original = "Close Grip Push-up:  Incline on bar"
        self.assertIsNone(t.motivo_rechazo(original, "Flexión de brazos con agarre cerrado: Inclinado en barra", "nombre"))
        self.assertEqual(t.motivo_rechazo(original, "Flexión de brazos con agarre cerrado:", "nombre"),
                         "nombre con punto final o dos puntos")
        self.assertEqual(t.motivo_rechazo("Push-up", "Nombre: Flexión de brazos", "nombre"),
                         "resto de etiqueta o de la palabra traduccion")


class RevisionMuestraTests(unittest.TestCase):
    """Errores reales de la revisión por muestreo de 30 filas (10/12/2026)."""

    def test_nombre_sin_marca_new_y_con_mayuscula_inicial(self):
        self.assertEqual(t.corregir_patrones("Dominada a un brazo New", "nombre", "One Arm Pull-up New!"),
                         "Dominada a un brazo")
        self.assertEqual(t.corregir_patrones("Dominada a un brazo New!", "nombre", "One Arm Pull-up New!"),
                         "Dominada a un brazo")
        self.assertEqual(t.corregir_patrones("curl martillo", "nombre", "Hammer Curl"), "Curl martillo")
        self.assertEqual(t.corregir_patrones("dominada supina", "nombre", "Chin-up"), "Dominada supina")

    def test_new_solo_se_quita_si_el_original_lo_tiene(self):
        self.assertEqual(t.corregir_patrones("Press New York", "nombre", "New York Press"), "Press New York")
        self.assertEqual(t.corregir_patrones("Remo Newton", "nombre", "Newton Row"), "Remo Newton")
        self.assertEqual(t.corregir_patrones("Curl New", "nombre", "Barbell Curl"), "Curl New")

    def test_prefijo_repetido_en_el_nombre(self):
        self.assertEqual(t.corregir_patrones("Sentadilla: Sentadilla frontal", "nombre", "Squat:  Front Squat"),
                         "Sentadilla frontal")
        self.assertEqual(t.corregir_patrones("Discos: Pike", "nombre", "Discs:  Pike"), "Discos: Pike")

    def test_sentadilla_no_es_un_objeto(self):
        self.assertEqual(t.corregir_patrones("Baje la sentadilla flexionando las caderas.", "ejecucion"),
                         "Baje en sentadilla flexionando las caderas.")
        self.assertEqual(t.corregir_patrones("Flexione la sentadilla doblando la rodilla.", "ejecucion"),
                         "Baje en sentadilla doblando la rodilla.")
        self.assertEqual(t.corregir_patrones("Realice la sentadilla.", "ejecucion"), "Realice la sentadilla.")

    def test_concordancia_con_sustantivos_femeninos(self):
        self.assertEqual(t.corregir_patrones("Tire del polea hacia atrás.", "ejecucion"), "Tire de la polea hacia atrás.")
        self.assertEqual(t.corregir_patrones("Acérquese al barra. El máquina sube.", "ejecucion"),
                         "Acérquese a la barra. La máquina sube.")
        self.assertEqual(t.corregir_patrones("Tire del cable.", "ejecucion"), "Tire del cable.")
        self.assertEqual(t.corregir_patrones("curl martillo", "musculos"), "curl martillo")

    def test_nombre_con_palabra_repetida_que_el_original_no_repite(self):
        self.assertEqual(t.motivo_rechazo("Flies:  Seated Fly", "Aperturas: sentado aperturas", "nombre"),
                         "nombre con palabra repetida")
        self.assertIsNone(t.motivo_rechazo("Squat:  Front Squat", "Sentadilla: sentadilla frontal", "nombre"))
        self.assertIsNone(t.motivo_rechazo("Flies:  Seated Fly", "Aperturas sentado", "nombre"))

    def test_rechaza_la_pierna_si_el_original_no_la_menciona(self):
        original = "Raise stirrup forward and upward until upper arm is well above horizontal. Lower and repeat."
        self.assertEqual(t.motivo_rechazo(original, "Eleve la pierna hacia delante y hacia arriba hasta que el brazo "
                                                    "quede por encima de la horizontal. Baje y repita.", "ejecucion"),
                         "menciona la pierna y el original no")
        self.assertIsNone(t.motivo_rechazo(original, "Eleve el estribo hacia adelante y hacia arriba hasta que el brazo "
                                                     "quede bien por encima de la horizontal. Baje y repita.", "ejecucion"))
        self.assertIsNone(t.motivo_rechazo("Lunge forward with first leg.", "Dé una zancada con la primera pierna.",
                                           "ejecucion"))

    def test_rechaza_equipamiento_sin_traducir_y_sustantivos_pegados(self):
        self.assertEqual(t.motivo_rechazo("Raise stirrup forward and upward. Lower and repeat.",
                                          "Elevar el pie de stirrup hacia delante. Bajar y repetir.", "ejecucion"),
                         "termino de equipamiento en ingles sin traducir")
        self.assertEqual(t.motivo_rechazo("Reposition roller pad lever and continue with opposite leg.",
                                          "Reposicione la almohadilla del rodillo máquina y continúe con la pierna contraria.",
                                          "ejecucion"),
                         "sustantivos de equipamiento pegados sin preposicion")
        self.assertIsNone(t.motivo_rechazo("Reposition roller pad lever and continue with opposite leg.",
                                           "Reubique el brazo de la máquina con la almohadilla de rodillo y continúe "
                                           "con la pierna contraria.", "ejecucion"))

    def test_el_lote_aplica_correcciones_antes_de_las_guardas(self):
        glosario = {"musculo_principal": {}, "musculos": {}, "terminos": {}}
        traductor = TraductorFalso({"Squat down until thighs are parallel to floor.":
                                    "Baje la sentadilla hasta que los muslos queden paralelos al suelo."})
        self.assertEqual(t.traducir_campo("Squat down until thighs are parallel to floor.", "ejecucion", glosario, traductor),
                         "Baje en sentadilla hasta que los muslos queden paralelos al suelo.")
        rechazos = []
        traductor = TraductorFalso({"Flies:  Seated Fly": "Aperturas: sentado aperturas"})
        self.assertIsNone(t.traducir_campo("Flies:  Seated Fly", "nombre", glosario, traductor, rechazos=rechazos))
        self.assertEqual(rechazos[0]["motivo"], "nombre con palabra repetida")


CATALOGO_POR_VERSION = {   # conteo real del 15/12/2026 (679 filas Dataset)
    "glosario-1.0/groq:openai/gpt-oss-120b": 255,
    "glosario-1.0/groq:qwen/qwen3.8-27b": 243,
    "glosario-1.0/gemini:gemini-3.5-flash-lite": 166,
    "glosario-1.0/ollama:phi3:latest": 14,
    "glosario-1.0/manual": 1,
}


def filas_de_catalogo(tamanios=CATALOGO_POR_VERSION):
    filas, n = [], 0
    for version, cantidad in tamanios.items():
        for _ in range(cantidad):
            n += 1
            original = json.dumps({"nombre": f"Exercise {n}", "ejecucion": "Do it."})
            filas.append((f"e{n:04d}", f"Ejercicio {n}", "Prep.", "Hágalo.", original, version))
    return filas


class MuestraEstratificadaTests(unittest.TestCase):
    def test_reparto_con_el_catalogo_real_incluye_todas_las_versiones(self):
        cuotas = t.asignar_estratos(CATALOGO_POR_VERSION, 30, 3)
        self.assertEqual(sum(cuotas.values()), 30)
        self.assertEqual(cuotas["glosario-1.0/manual"], 1)          # tiene una sola fila: entra entera
        self.assertEqual(cuotas["glosario-1.0/ollama:phi3:latest"], 3)
        self.assertEqual(cuotas["glosario-1.0/groq:openai/gpt-oss-120b"], 10)
        self.assertEqual(cuotas["glosario-1.0/groq:qwen/qwen3.8-27b"], 9)
        self.assertEqual(cuotas["glosario-1.0/gemini:gemini-3.5-flash-lite"], 7)

    def test_el_resto_respeta_la_proporcion_y_nunca_supera_el_estrato(self):
        cuotas = t.asignar_estratos({"a": 100, "b": 50, "c": 2}, 20, 2)
        self.assertEqual(cuotas, {"a": 11, "b": 7, "c": 2})
        self.assertEqual(t.asignar_estratos({"a": 4, "b": 1}, 30, 3), {"a": 4, "b": 1})

    def test_si_los_minimos_superan_la_cuota_se_respetan_los_minimos(self):
        self.assertEqual(t.asignar_estratos({"a": 10, "b": 10, "c": 10}, 5, 3), {"a": 3, "b": 3, "c": 3})

    def test_muestra_estratificada_reproducible_ordenada_y_sin_repetidos(self):
        filas = filas_de_catalogo()
        m1 = t.elegir_muestra(filas, 30, estratificar=True)
        m2 = t.elegir_muestra(filas, 30, estratificar=True)
        self.assertEqual(m1, m2)
        self.assertEqual(len({f[0] for f in m1}), 30)
        self.assertEqual([f[0] for f in m1], sorted(f[0] for f in m1))
        self.assertEqual({f[-1] for f in m1}, set(CATALOGO_POR_VERSION))

    def test_sin_estratificar_se_mantiene_la_muestra_aleatoria_simple(self):
        import random
        filas = filas_de_catalogo()
        self.assertEqual(t.elegir_muestra(filas, 30), random.Random(2026).sample(filas, 30))

    def test_exportar_muestra_escribe_el_csv_y_reporta_por_version(self):
        import csv
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "muestra.csv")
            reporte = t.exportar_muestra(CursorFalso(filas_de_catalogo()), 30, ruta, estratificar=True)
            with open(ruta, encoding="utf-8") as f:
                filas_csv = list(csv.DictReader(f))
        self.assertEqual(len(filas_csv), 30)
        self.assertEqual(reporte["glosario-1.0/manual"], {"catalogo": 1, "muestra": 1})
        self.assertEqual(reporte["glosario-1.0/ollama:phi3:latest"], {"catalogo": 14, "muestra": 3})
        for version, r in reporte.items():
            self.assertEqual(sum(1 for f in filas_csv if f["version"] == version), r["muestra"])
        texto = t.formatear_reporte_muestra(reporte, "muestra.csv")
        self.assertIn("Muestra de 30 ejercicios en muestra.csv", texto)
        self.assertIn("glosario-1.0/manual | 1 | 1", texto)

    def test_opciones_de_linea_de_comandos(self):
        a = t.crear_parser().parse_args(["--muestra", "30"])
        self.assertEqual((a.estratificar, a.minimo_estrato), (False, 3))
        a = t.crear_parser().parse_args(["--muestra", "30", "--estratificar", "--minimo-estrato", "5"])
        self.assertEqual((a.estratificar, a.minimo_estrato), (True, 5))


if __name__ == "__main__":
    unittest.main()
