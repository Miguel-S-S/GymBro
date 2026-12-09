"""Etapa 9a-3: traducción persistida del catálogo de ejercicios al español.

Lote reejecutable: solo procesa los ejercicios del dataset (origen = 'Dataset') que todavía no tienen traducción
(traduccion_version IS NULL). Los del proyecto y los propios del gimnasio ya se escriben en español.

Dos mecanismos, como en el plan aprobado de la Etapa 9a:
  1. Diccionario determinista revisado a mano (glosario_catalogo.json) para el músculo principal y las listas de músculos.
     Si una lista tiene una parte fuera del diccionario, esa lista se traduce con el modelo.
  2. Traducción automática con un modelo local de Ollama para el texto libre (nombre, preparación y ejecución), con
     temperatura 0, semilla fija y el glosario de términos de entrenamiento como restricción.

El texto original queda en ejercicios.texto_original (jsonb) y la versión, en ejercicios.traduccion_version
("glosario-1.0/<modelo>"). Las columnas de categoría que usa la lógica (zona y equipamiento) no se tocan: el cliente
las muestra en español con un diccionario. Los embeddings tampoco se regeneran (ver docs/traduccion-catalogo.md).

Al traducir el nombre, el modelo recibe como referencia el músculo principal y un extracto de la preparación y la
ejecución en inglés, para que no confunda un nombre corto con otro ejercicio. Solo debe devolver el nombre.

Robustez en equipos lentos: cada llamada a Ollama tiene un tiempo máximo (--timeout) y reintentos acotados
(--reintentos) ante TimeoutError, URLError o HTTPError. Si una fila falla tras agotar los reintentos, se informa como
[ERROR] y se sigue con la próxima; tras --max-errores-seguidos filas fallidas seguidas, el lote se detiene. Las filas se
confirman en la base cada --commit-cada filas guardadas (1 por defecto), así un corte no pierde lo ya traducido.

Uso:
  POSTGRES_PASSWORD=... OLLAMA_MODELO_TRADUCCION=<modelo> python traducir_catalogo.py [--dry-run] [--limite N]
      [--commit-cada N] [--reintentos N] [--timeout SEG] [--max-errores-seguidos N]
  POSTGRES_PASSWORD=... python traducir_catalogo.py --muestra 30   # CSV para la revisión por muestreo
"""
import argparse
import csv
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RUTA_GLOSARIO = Path(__file__).with_name("glosario_catalogo.json")
CAMPOS_TEXTO = ("nombre", "preparacion", "ejecucion")
CAMPOS_MUSCULOS = ("sinergistas", "estabilizadores")
LARGO_EXTRACTO = 220  # caracteres de preparación/ejecución que se pasan como contexto al traducir el nombre


class ErrorTraduccion(Exception):
    """La llamada al modelo falló después de agotar los reintentos (tiempo de espera, red o HTTP)."""


def cargar_glosario(ruta: Path = RUTA_GLOSARIO) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def _buscar(diccionario: dict, clave: str):
    clave = clave.strip().lower()
    for k, v in diccionario.items():
        if k.lower() == clave:
            return v
    return None


def traducir_musculo_principal(valor: str, glosario: dict):
    """Diccionario determinista; None si el valor no está (entonces se traduce con el modelo)."""
    if not valor or not valor.strip():
        return valor
    return _buscar(glosario["musculo_principal"], valor)


def traducir_lista_musculos(valor: str, glosario: dict):
    """Lista separada por comas: cada parte por diccionario. None si alguna parte no está en el diccionario."""
    if not valor or not valor.strip():
        return valor
    partes = [p.strip() for p in valor.split(",")]
    traducidas = [_buscar(glosario["musculos"], p) for p in partes if p]
    if any(t is None for t in traducidas):
        return None
    return ", ".join(traducidas)


def terminos_relevantes(texto: str, glosario: dict) -> dict:
    """Solo los términos del glosario que aparecen en el texto (palabra completa, sin distinguir mayúsculas)."""
    return {en: es for en, es in glosario["terminos"].items()
            if re.search(r"(?<![\w-])" + re.escape(en) + r"(?![\w-])", texto or "", re.IGNORECASE)}


def extracto(texto: str, largo: int = LARGO_EXTRACTO) -> str:
    """Primeras palabras de un texto, en una línea, cortado en un límite de palabra."""
    t = " ".join((texto or "").split())
    if len(t) <= largo:
        return t
    return t[:largo].rsplit(" ", 1)[0] + "..."


def contexto_nombre(fila: dict, musculo_principal_es: str = None) -> dict:
    """Referencia para traducir el nombre: músculo principal y extractos de preparación y ejecución (originales)."""
    contexto = {}
    musculo = musculo_principal_es or fila.get("musculo_principal")
    if musculo and musculo.strip():
        contexto["Músculo principal"] = musculo.strip()
    for campo, etiqueta in (("preparacion", "Preparación"), ("ejecucion", "Ejecución")):
        if fila.get(campo) and fila[campo].strip():
            contexto[etiqueta] = extracto(fila[campo])
    return contexto


def armar_mensajes(texto: str, campo: str, terminos: dict, contexto: dict = None) -> list:
    """Mensajes para /api/chat. El texto a traducir siempre va al final del mensaje del usuario, después de la
    última línea de instrucción; el contexto (solo para el nombre) va antes, marcado como referencia."""
    tipo = {
        "nombre": "el nombre de un ejercicio de gimnasio. Devolvé solo el nombre traducido: corto, sin punto final, "
                  "sin describir el movimiento ni repetir el contexto",
        "preparacion": "la preparación de un ejercicio de gimnasio (posición inicial)",
        "ejecucion": "la ejecución de un ejercicio de gimnasio",
        "musculos": "una lista de músculos separada por comas. Conservá las comas",
    }[campo]
    glosario = "\n".join(f"- {en} = {es}" for en, es in terminos.items()) or "- (sin términos)"
    sistema = (
        "Sos un traductor técnico de inglés a español rioplatense neutro, con el vocabulario que se usa en los gimnasios "
        "de Argentina. Traducí con fidelidad, sin agregar ni quitar indicaciones, y usá el modo imperativo con 'usted' "
        "en las instrucciones. Respetá este glosario obligatorio:\n" + glosario + "\n"
        "Devolvé solo la traducción, en una línea, sin comillas, sin prefijos como 'Traducción:' y sin explicaciones."
    )
    usuario = ""
    if contexto:
        referencia = "\n".join(f"- {k}: {v}" for k, v in contexto.items())
        usuario = ("Contexto del ejercicio, solo como referencia para entender qué movimiento es "
                   "(no lo traduzcas ni lo incluyas en la respuesta):\n" + referencia + "\n\n")
    usuario += f"Traducí {tipo}:\n{texto}"
    return [
        {"role": "system", "content": sistema},
        {"role": "user", "content": usuario},
    ]


# Etiquetas que algunos modelos anteponen a la respuesta ("Traducción:", "Nombre traducido:", "Here is the translation:").
_ETIQUETA = re.compile(
    r"^\s*(?:\*\*)?(?:"
    r"(?:la\s+)?traducci[oó]n(?:\s+(?:al|en)\s+espa[nñ]ol)?(?:\s+(?:del?\s+)?\w+)?"
    r"|(?:here\s+is\s+)?(?:the\s+)?(?:spanish\s+)?translation(?:\s+\w+){0,3}"
    r"|aqu[ií]\s+(?:est[aá]|tiene|va)(?:\s+\w+){0,5}"
    r"|nombre(?:\s+traducido)?|preparaci[oó]n|ejecuci[oó]n|respuesta|resultado|answer|output|name|spanish|espa[nñ]ol"
    r")\s*(?:\*\*)?\s*:\s*(?:\*\*)?\s*",
    re.IGNORECASE)
# Líneas que son comentarios del modelo, no parte de la traducción.
_EXPLICACION = re.compile(
    r"^\s*[(\[*_-]*\s*(?:nota|note|explicaci[oó]n|explanation|aclaraci[oó]n|comentario|observaci[oó]n|"
    r"esta\s+traducci[oó]n|this\s+translation|i\s+(?:have|translated|kept|used)|"
    r"(?:he|se\s+ha)\s+(?:traducido|mantenido|usado|utilizado))\b",
    re.IGNORECASE)
_PARENTESIS_FINAL = re.compile(r"\s*[(\[]\s*(?:nota|note|traducci[oó]n|translation|literal|or|o\s)[^)\]]*[)\]]\s*$",
                               re.IGNORECASE)
# Muletillas de cortesía al inicio ("Sure!", "¡Claro!").
_CORTESIA = re.compile(r"^\s*[¡!]?\s*(?:sure|of course|certainly|claro|por supuesto|desde luego|perfecto)\s*[!,.:]+\s*",
                       re.IGNORECASE)
_COMILLAS = '"“”«»\'`'


def limpiar_salida(texto: str, campo: str = None) -> str:
    """Quita lo que el modelo agrega alrededor de la traducción: bloques de código, etiquetas ("Traducción:"),
    líneas de explicación, notas entre paréntesis al final y comillas. Si quedan varias líneas de traducción
    se devuelven tal cual (salida_valida las rechaza): no se adivina cuál es la buena."""
    t = (texto or "").strip()
    t = re.sub(r"^```[\w-]*\s*|\s*```$", "", t).strip()
    lineas = []
    for linea in t.splitlines():
        linea = linea.strip()
        if not linea:
            continue
        sin_etiqueta = _ETIQUETA.sub("", _CORTESIA.sub("", linea, count=1), count=1).strip()
        if not sin_etiqueta:          # línea que es solo una etiqueta ("Traducción:")
            continue
        if lineas and _EXPLICACION.match(linea):
            break                     # desde acá, comentarios del modelo
        if not lineas and _EXPLICACION.match(linea):
            continue
        lineas.append(sin_etiqueta)
    t = "\n".join(lineas)
    t = _PARENTESIS_FINAL.sub("", t).strip()
    t = t.strip().strip(_COMILLAS).strip()
    if campo == "nombre":
        t = t.rstrip(" .").strip().strip(_COMILLAS).strip()
    return t


def salida_valida(original: str, traduccion: str, campo: str) -> bool:
    """Guardas: no vacía, una sola línea, longitud razonable, distinta del original (salvo textos de 1 palabra), sin
    restos de etiquetas o explicaciones y, para el nombre, un tope de largo y de palabras, sin punto ni dos puntos."""
    if not traduccion or "\n" in traduccion or "\r" in traduccion:
        return False
    largo_o, largo_t = len(original), len(traduccion)
    if largo_t > 3 * largo_o + 20 or largo_t < 0.3 * largo_o:
        return False
    if traduccion.strip().lower() == original.strip().lower() and len(original.split()) > 1:
        return False
    if re.search(r"->|→|=>| = ", traduccion):   # "original -> traducción": el modelo mostró el par, no la traducción
        return False
    if _ETIQUETA.match(traduccion) or re.search(r"\b(?:traducci[oó]n|translation|translated)\b", traduccion, re.IGNORECASE):
        return False
    if campo == "nombre":
        if largo_t > 120 or traduccion.endswith((".", ":")) or ":" in traduccion:
            return False
        if len(traduccion.split()) > max(10, 3 * len(original.split())):
            return False
    return True


class TraductorOllama:
    """Cliente mínimo de Ollama (/api/chat) con temperatura 0 y semilla fija para resultados reproducibles.

    Ante TimeoutError, URLError o HTTPError reintenta hasta `reintentos` veces, con una espera creciente
    (espera, 2*espera, ...). Los HTTP 4xx distintos de 408 y 429 (por ejemplo, 404 si el modelo no está instalado)
    no se reintentan porque repetir el pedido no los arregla. Si no lo logra, lanza ErrorTraduccion."""

    def __init__(self, modelo: str, url: str, timeout: float = 300, reintentos: int = 2, espera: float = 5,
                 dormir=time.sleep, abrir=urllib.request.urlopen, avisar=print):
        self.modelo = modelo
        self.url = url.rstrip("/") + "/api/chat"
        self.timeout = timeout
        self.reintentos = reintentos
        self.espera = espera
        self._dormir, self._abrir, self._avisar = dormir, abrir, avisar

    @staticmethod
    def _reintentable(error: Exception) -> bool:
        if isinstance(error, urllib.error.HTTPError):
            return error.code >= 500 or error.code in (408, 429)
        return isinstance(error, (TimeoutError, urllib.error.URLError, ConnectionError))

    def __call__(self, mensajes: list) -> str:
        cuerpo = json.dumps({"model": self.modelo, "messages": mensajes, "stream": False,
                             "options": {"temperature": 0, "seed": 42}}).encode("utf-8")
        intentos = self.reintentos + 1
        for intento in range(1, intentos + 1):
            pedido = urllib.request.Request(self.url, data=cuerpo, headers={"Content-Type": "application/json"})
            try:
                with self._abrir(pedido, timeout=self.timeout) as r:
                    datos = r.read().decode("utf-8")
            except (TimeoutError, urllib.error.URLError, ConnectionError) as e:
                if not self._reintentable(e):
                    raise ErrorTraduccion(f"Ollama respondió {e}") from e
                if intento == intentos:
                    raise ErrorTraduccion(f"{type(e).__name__} tras {intentos} intento(s): {e}") from e
                pausa = self.espera * intento
                self._avisar(f"  [REINTENTO {intento}/{self.reintentos}] {type(e).__name__}: {e}. Espera de {pausa:g} s")
                self._dormir(pausa)
                continue
            try:
                return json.loads(datos)["message"]["content"]
            except (ValueError, KeyError, TypeError) as e:
                raise ErrorTraduccion(f"respuesta inesperada de Ollama: {datos[:200]}") from e


def traducir_campo(texto: str, campo: str, glosario: dict, traductor, contexto: dict = None):
    """Traduce con el modelo; None si la salida no pasa las guardas (el campo queda sin traducir).
    Los errores de red o de tiempo (ErrorTraduccion) se propagan: los maneja el lote."""
    if not texto or not texto.strip():
        return texto
    mensajes = armar_mensajes(texto, campo, terminos_relevantes(texto, glosario), contexto)
    salida = limpiar_salida(traductor(mensajes), campo)
    return salida if salida_valida(texto, salida, campo) else None


def traducir_fila(fila: dict, glosario: dict, traductor) -> tuple:
    """Devuelve (valores traducidos, campos que fallaron). Si algo falla, la fila no se guarda (todo o nada).
    El músculo principal se resuelve primero para pasarlo, junto con la preparación y la ejecución, como contexto
    del nombre."""
    nuevos = {}
    mp = traducir_musculo_principal(fila["musculo_principal"], glosario)
    nuevos["musculo_principal"] = mp if mp is not None else traducir_campo(fila["musculo_principal"], "musculos", glosario, traductor)
    for campo in CAMPOS_TEXTO:
        contexto = contexto_nombre(fila, nuevos["musculo_principal"]) if campo == "nombre" else None
        nuevos[campo] = traducir_campo(fila[campo], campo, glosario, traductor, contexto)
    for campo in CAMPOS_MUSCULOS:
        valor = traducir_lista_musculos(fila[campo], glosario)
        nuevos[campo] = valor if valor is not None else traducir_campo(fila[campo], "musculos", glosario, traductor)
    fallidos = [c for c, v in nuevos.items() if v is None]
    return nuevos, fallidos


def texto_original(fila: dict) -> str:
    return json.dumps({c: fila[c] for c in CAMPOS_TEXTO + ("musculo_principal",) + CAMPOS_MUSCULOS}, ensure_ascii=False)


COLUMNAS = ("id",) + CAMPOS_TEXTO + ("musculo_principal",) + CAMPOS_MUSCULOS

SQL_PENDIENTES = (
    "SELECT " + ", ".join(COLUMNAS) + " FROM ejercicios "
    "WHERE origen = 'Dataset' AND traduccion_version IS NULL ORDER BY id LIMIT %s"
)
SQL_GUARDAR = (
    "UPDATE ejercicios SET nombre = %s, preparacion = %s, ejecucion = %s, musculo_principal = %s, sinergistas = %s, "
    "estabilizadores = %s, texto_original = %s::jsonb, traduccion_version = %s, fecha_modificacion = now() "
    "WHERE id = %s AND traduccion_version IS NULL"
)


def conectar():
    import psycopg2  # solo para ejecutar el lote; las pruebas no lo necesitan
    if not os.environ.get("POSTGRES_PASSWORD"):
        sys.exit("Falta la variable de entorno POSTGRES_PASSWORD (ver docs/configuracion-secretos.md).")
    return psycopg2.connect(dbname=os.environ.get("POSTGRES_DB", "gymbro_db"), user=os.environ.get("POSTGRES_USER", "postgres"),
                            password=os.environ["POSTGRES_PASSWORD"], host=os.environ.get("POSTGRES_HOST", "localhost"),
                            port=os.environ.get("POSTGRES_PORT", "5433"))


def ejecutar_lote(cur, glosario: dict, traductor, version: str, limite: int, dry_run: bool, salida=print,
                  confirmar=None, commit_cada: int = 1, max_errores_seguidos: int = 3, reloj=time.monotonic) -> dict:
    """Traduce las filas pendientes. `confirmar` (por ejemplo conn.commit) se llama cada `commit_cada` filas guardadas
    y al final, para que un corte no pierda lo ya traducido. Una fila que falla por red o tiempo (ErrorTraduccion) no
    llega a ejecutar SQL, así que la transacción queda sana: se informa y se sigue; tras `max_errores_seguidos` filas
    fallidas seguidas (0 = sin tope) el lote se detiene. Con dry_run no se escribe ni se confirma nada."""
    cur.execute(SQL_PENDIENTES, (limite,))
    filas = [dict(zip(COLUMNAS, r)) for r in cur.fetchall()]
    resumen = {"pendientes": len(filas), "traducidos": 0, "fallidos": 0, "errores": 0, "confirmados": 0}
    sin_confirmar, errores_seguidos = 0, 0

    def confirmar_pendientes():
        nonlocal sin_confirmar
        if sin_confirmar and confirmar is not None and not dry_run:
            confirmar()
            resumen["confirmados"] += sin_confirmar
            sin_confirmar = 0

    for i, fila in enumerate(filas, 1):
        inicio = reloj()
        try:
            nuevos, fallidos = traducir_fila(fila, glosario, traductor)
        except ErrorTraduccion as e:
            resumen["errores"] += 1
            errores_seguidos += 1
            salida(f"[ERROR] {i}/{len(filas)} {fila['id']}: {e}. La fila queda sin traducir.")
            if max_errores_seguidos and errores_seguidos >= max_errores_seguidos:
                salida(f"[DETENIDO] {errores_seguidos} filas seguidas con error: revisar Ollama (--timeout, modelo, memoria).")
                resumen["detenido"] = True
                break
            continue
        errores_seguidos = 0
        if fallidos:
            resumen["fallidos"] += 1
            salida(f"[OMITIDO] {i}/{len(filas)} {fila['id']}: no pasó las guardas en {', '.join(fallidos)}")
            continue
        resumen["traducidos"] += 1
        salida(f"[OK] {i}/{len(filas)} {fila['nombre']} -> {nuevos['nombre']} ({reloj() - inicio:.0f} s)")
        if not dry_run:
            cur.execute(SQL_GUARDAR, (nuevos["nombre"], nuevos["preparacion"], nuevos["ejecucion"], nuevos["musculo_principal"],
                                      nuevos["sinergistas"], nuevos["estabilizadores"], texto_original(fila), version, fila["id"]))
            sin_confirmar += 1
            if sin_confirmar >= commit_cada:
                confirmar_pendientes()
    confirmar_pendientes()
    return resumen


def exportar_muestra(cur, cantidad: int, ruta: str, semilla: int = 2026) -> int:
    """CSV con original y traducción de una muestra aleatoria reproducible, para la revisión humana por muestreo."""
    cur.execute("SELECT id, nombre, preparacion, ejecucion, texto_original::text, traduccion_version FROM ejercicios "
                "WHERE traduccion_version IS NOT NULL ORDER BY id")
    filas = cur.fetchall()
    muestra = random.Random(semilla).sample(filas, min(cantidad, len(filas)))
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "nombre_original", "nombre", "ejecucion_original", "ejecucion", "version", "correcta (si/no)", "correccion"])
        for id_, nombre, _prep, ejec, original, version in muestra:
            o = json.loads(original)
            w.writerow([id_, o.get("nombre"), nombre, o.get("ejecucion"), ejec, version, "", ""])
    return len(muestra)


def _entero_positivo(minimo: int):
    def convertir(valor: str) -> int:
        n = int(valor)
        if n < minimo:
            raise argparse.ArgumentTypeError(f"debe ser >= {minimo}")
        return n
    return convertir


def _segundos(valor: str) -> float:
    n = float(valor)
    if n <= 0:
        raise argparse.ArgumentTypeError("debe ser > 0")
    return n


def crear_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true", help="traduce y muestra, sin guardar")
    p.add_argument("--limite", type=int, default=1000)
    p.add_argument("--muestra", type=int, help="exporta una muestra de N filas traducidas a muestra_traduccion.csv y termina")
    p.add_argument("--commit-cada", type=_entero_positivo(1), default=1,
                   help="confirma en la base cada N filas guardadas (por defecto 1: no se pierde nada ante un corte)")
    p.add_argument("--reintentos", type=_entero_positivo(0), default=2,
                   help="reintentos por llamada a Ollama ante TimeoutError, URLError o HTTPError (por defecto 2)")
    p.add_argument("--espera", type=float, default=5,
                   help="segundos de espera antes del primer reintento; crece en cada intento (por defecto 5)")
    p.add_argument("--timeout", type=_segundos, default=300,
                   help="segundos máximos por llamada a Ollama (por defecto 300)")
    p.add_argument("--max-errores-seguidos", type=_entero_positivo(0), default=3,
                   help="detiene el lote tras N filas seguidas con error de red o tiempo; 0 = sin tope (por defecto 3)")
    return p


def main(argv=None):
    a = crear_parser().parse_args(argv)

    conn = conectar()
    cur = conn.cursor()
    try:
        if a.muestra:
            n = exportar_muestra(cur, a.muestra, "muestra_traduccion.csv")
            print(f"Muestra de {n} ejercicios en muestra_traduccion.csv")
            return
        modelo = (os.environ.get("OLLAMA_MODELO_TRADUCCION") or os.environ.get("OLLAMA_MODELO_GENERACION") or "").strip()
        if not modelo:
            sys.exit("Definí OLLAMA_MODELO_TRADUCCION (o OLLAMA_MODELO_GENERACION) con un modelo de Ollama instalado.")
        glosario = cargar_glosario()
        traductor = TraductorOllama(modelo, os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
                                    timeout=a.timeout, reintentos=a.reintentos, espera=a.espera)
        version = f"{glosario['version']}/{modelo}"[:80]
        try:
            resumen = ejecutar_lote(cur, glosario, traductor, version, a.limite, a.dry_run, confirmar=conn.commit,
                                    commit_cada=a.commit_cada, max_errores_seguidos=a.max_errores_seguidos)
        except KeyboardInterrupt:
            conn.rollback()  # solo se pierden las filas aún sin confirmar (ninguna con --commit-cada 1)
            sys.exit("Interrumpido. Lo confirmado queda guardado; volver a ejecutar para retomar lo que falta.")
        except Exception:
            conn.rollback()  # error de base u otro inesperado: no se deja la transacción abierta ni a medias
            raise
        print(f"Resumen: {resumen} (version {version}{', sin guardar' if a.dry_run else ''})")
        if resumen.get("detenido"):
            sys.exit(2)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
