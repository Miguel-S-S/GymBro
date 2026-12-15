"""Etapa 9a-3: traducción persistida del catálogo de ejercicios al español.

Lote reejecutable: solo procesa los ejercicios del dataset (origen = 'Dataset') que todavía no tienen traducción
(traduccion_version IS NULL). Los del proyecto y los propios del gimnasio ya se escriben en español.

Dos mecanismos, como en el plan aprobado de la Etapa 9a:
  1. Diccionario determinista revisado a mano (glosario_catalogo.json) para el músculo principal y las listas de músculos.
     Si una lista tiene una parte fuera del diccionario, esa lista se traduce con el modelo.
  2. Traducción automática con un modelo de lenguaje para el texto libre (nombre, preparación y ejecución), con
     temperatura 0 y el glosario de términos de entrenamiento como restricción. El modelo se elige con --proveedor:
     ollama (local, semilla fija), groq o gemini (API compatible con OpenAI con plan gratuito; clave en GROQ_API_KEY o
     GEMINI_API_KEY, nunca en el código).

El texto original queda en ejercicios.texto_original (jsonb) y la versión, en ejercicios.traduccion_version
("glosario-1.0/<modelo>" con Ollama, "glosario-1.0/<proveedor>:<modelo>" con una API). Las columnas de categoría que usa la lógica (zona y equipamiento) no se tocan: el cliente
las muestra en español con un diccionario. Los embeddings tampoco se regeneran (ver docs/traduccion-catalogo.md).

Al traducir el nombre, el modelo recibe como referencia el músculo principal y un extracto de la preparación y la
ejecución en inglés, para que no confunda un nombre corto con otro ejercicio. Solo debe devolver el nombre.

Robustez: cada llamada tiene un tiempo máximo (--timeout) y reintentos acotados (--reintentos) ante TimeoutError,
URLError o HTTPError 5xx/408. Ante un 429 se espera lo que pide el proveedor (Retry-After o retryDelay) sin gastar
reintentos; si pide más de --max-espera-429 segundos (cuota diaria) o la clave es rechazada (401/403), el lote confirma lo
hecho y termina con código 3. --pausa fija un mínimo entre llamadas para respetar el límite de pedidos por minuto. Si una fila falla tras agotar los reintentos, se informa como
[ERROR] y se sigue con la próxima; tras --max-errores-seguidos filas fallidas seguidas, el lote se detiene. Las filas se
confirman en la base cada --commit-cada filas guardadas (1 por defecto), así un corte no pierde lo ya traducido.

Uso:
  POSTGRES_PASSWORD=... GROQ_API_KEY=... python traducir_catalogo.py --proveedor groq [--modelo M] [--dry-run]
      [--limite N] [--commit-cada N] [--reintentos N] [--timeout SEG] [--pausa SEG] [--max-espera-429 SEG]
      [--max-errores-seguidos N]
  POSTGRES_PASSWORD=... OLLAMA_MODELO_TRADUCCION=<modelo> python traducir_catalogo.py [--dry-run] [--limite N] ...
  POSTGRES_PASSWORD=... python traducir_catalogo.py --muestra 30 --estratificar   # CSV para la revisión por muestreo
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


_PALABRAS_ES = {"de", "del", "la", "las", "el", "los", "con", "en", "y", "que", "para", "por", "una", "un", "al", "su",
                "sus", "se", "hasta", "sobre", "mientras", "hacia", "lentamente"}
_PALABRAS_EN = {"the", "of", "and", "with", "to", "your", "on", "in", "a", "an", "for", "from", "until", "while",
                "slowly", "up", "down", "back", "toward", "towards", "position", "hold", "grasp", "lower", "raise"}


def parece_espanol(texto: str) -> bool:
    """Heurística para textos del dataset que ya vienen en español (por ejemplo "Posición inicial estándar de
    estiramiento."): más palabras funcionales del español que del inglés, o letras propias del español sin ninguna
    palabra inglesa. Solo se usa para aceptar una salida igual al original; en inglés esa salida se sigue rechazando."""
    palabras = re.findall(r"[a-záéíóúüñ]+", (texto or "").lower())
    es = sum(p in _PALABRAS_ES for p in palabras)
    en = sum(p in _PALABRAS_EN for p in palabras)
    if en == 0 and re.search(r"[áéíóúñ¿¡]", texto or "", re.IGNORECASE):
        return True
    return es > en and es >= 1


def motivo_rechazo(original: str, traduccion: str, campo: str):
    """Guardas: no vacía, una sola línea, longitud razonable, distinta del original (salvo textos de 1 palabra o que ya
    estaban en español), sin restos de etiquetas o explicaciones y, para el nombre, un tope de largo y de palabras, sin
    punto ni dos puntos al final ni dos puntos internos que el original no tenga. Al final aplica las guardas de la revisión por muestreo (motivo_rechazo_semantico). Devuelve None si la salida es válida o el nombre de la regla que la rechazó (para el diagnóstico)."""
    if not traduccion:
        return "vacia"
    if "\n" in traduccion or "\r" in traduccion:
        return "varias lineas"
    largo_o, largo_t = len(original), len(traduccion)
    if largo_t > 3 * largo_o + 20:
        return f"demasiado larga ({largo_t} vs {largo_o} caracteres)"
    if largo_t < 0.3 * largo_o:
        return f"demasiado corta ({largo_t} vs {largo_o} caracteres)"
    if (traduccion.strip().lower() == original.strip().lower() and len(original.split()) > 1
            and not parece_espanol(original)):
        return "igual al original"
    if re.search(r"->|→|=>| = ", traduccion):   # "original -> traducción": el modelo mostró el par, no la traducción
        return "par original -> traduccion"
    if _ETIQUETA.match(traduccion) or re.search(r"\b(?:traducci[oó]n|translation|translated)\b", traduccion, re.IGNORECASE):
        return "resto de etiqueta o de la palabra traduccion"
    if campo == "nombre":
        if largo_t > 120:
            return "nombre de mas de 120 caracteres"
        if traduccion.endswith((".", ":")):
            return "nombre con punto final o dos puntos"
        if ":" in traduccion and ":" not in original:   # "Nombre: X" sería una etiqueta; si el original ya los tiene, no
            return "nombre con dos puntos que el original no tiene"
        if len(traduccion.split()) > max(10, 3 * len(original.split())):
            return "nombre con demasiadas palabras"
    return motivo_rechazo_semantico(original, traduccion, campo)


def salida_valida(original: str, traduccion: str, campo: str) -> bool:
    return motivo_rechazo(original, traduccion, campo) is None


# --- Correcciones y guardas surgidas de la revisión por muestreo (30 filas, 10/12/2026) ---
# Las correcciones son reemplazos deterministas cuyo resultado correcto no es ambiguo; con temperatura 0 el modelo repite
# el mismo error en cada corrida, así que rechazar la fila la dejaría sin traducir para siempre. Lo ambiguo se rechaza.

# Sustantivos femeninos frecuentes en el catálogo: "del polea" -> "de la polea", "al barra" -> "a la barra".
_FEMENINOS = ("polea|máquina|barra|mancuerna|pesa|banca|pelota|cuerda|soga|plataforma|almohadilla|colchoneta|rueda|"
              "tobillera|agarradera|manija|empuñadura|rodilla|cadera|pierna|espalda|cabeza|mano|muñeca")
_DEL_FEMENINO = re.compile(r"\b([Dd])el\s+(" + _FEMENINOS + r")\b")
_AL_FEMENINO = re.compile(r"\b([Aa])l\s+(" + _FEMENINOS + r")\b")
_EL_FEMENINO = re.compile(r"\b([Ee])l\s+(" + _FEMENINOS + r")\b")
# "Squat down" traducido como "Baje la sentadilla" o "Flexione la sentadilla": la sentadilla no es un objeto que se baja.
_SENTADILLA_OBJETO = re.compile(r"\b(?:[Bb]aje|[Ff]lexione|[Dd]oble)\s+la\s+sentadilla\b")
# Marca "New!" del dataset que el modelo copia al nombre ("Dominada a un brazo New").
_MARCA_NUEVO = re.compile(r"\s*\bNew\b!?", re.IGNORECASE)


def _mayuscula_inicial(texto: str) -> str:
    return texto[:1].upper() + texto[1:] if texto else texto


def corregir_patrones(texto: str, campo: str, original: str = "") -> str:
    """Correcciones deterministas sobre la salida ya limpia. En el nombre: quita la marca "New!" del dataset, quita el
    prefijo repetido ("Sentadilla: Sentadilla frontal" -> "Sentadilla frontal") y pone mayúscula inicial. En el texto
    libre: "Baje la sentadilla" -> "Baje en sentadilla" y la concordancia del artículo con sustantivos femeninos
    ("del polea" -> "de la polea")."""
    if not texto:
        return texto
    t = texto
    if campo == "nombre":
        if re.search(r"\bnew!", original or "", re.IGNORECASE):   # solo la marca "New!", no "New York"
            t = _MARCA_NUEVO.sub("", t).strip()
        if ":" in t:
            prefijo, resto = (p.strip() for p in t.split(":", 1))
            if prefijo and resto.lower().startswith(prefijo.lower()):
                t = resto
        return _mayuscula_inicial(" ".join(t.split()))
    if campo in ("preparacion", "ejecucion"):
        t = _SENTADILLA_OBJETO.sub(lambda m: ("B" if m.group(0)[0].isupper() else "b") + "aje en sentadilla", t)
        t = _DEL_FEMENINO.sub(lambda m: f"{m.group(1)}e la {m.group(2)}", t)
        t = _AL_FEMENINO.sub(lambda m: f"{m.group(1)} la {m.group(2)}", t)
        t = _EL_FEMENINO.sub(lambda m: f"{'L' if m.group(1) == 'E' else 'l'}a {m.group(2)}", t)
    return t


# Palabras en inglés del equipamiento que no deberían quedar en la preparación o la ejecución traducidas.
_INGLES_RESIDUAL = re.compile(r"\b(?:stirrups?|levers?|sled|pulleys?|dumbbells?|barbells?|roller|attachment|handles?|"
                              r"squat|lunge)\b", re.IGNORECASE)
# Dos sustantivos de equipamiento seguidos sin preposición ("almohadilla del rodillo máquina").
_SUSTANTIVOS_PEGADOS = re.compile(r"\b(?:rodillo|almohadilla|polea|barra|mancuerna|estribo)s?\s+(?:máquina|polea|barra|"
                                  r"mancuerna|estribo)s?\b", re.IGNORECASE)
_PIERNA = re.compile(r"\bpiernas?\b", re.IGNORECASE)
_PIERNA_EN = re.compile(r"\b(?:legs?|thighs?|knees?|lunge|squat|step|hips?|foot|feet|calf|calves)\b", re.IGNORECASE)


def _palabras_repetidas(texto: str) -> set:
    palabras = [p for p in re.findall(r"[a-záéíóúüñ]+", (texto or "").lower()) if len(p) >= 4]
    return {p for p in palabras if palabras.count(p) > 1}


def motivo_rechazo_semantico(original: str, traduccion: str, campo: str):
    """Guardas de la revisión por muestreo, para errores que no tienen una corrección única: palabra repetida en el
    nombre que el original no repite ("Aperturas: sentado aperturas"), términos de equipamiento sin traducir ("pie de
    stirrup"), dos sustantivos pegados ("rodillo máquina") y la pierna en un ejercicio cuyo original no la menciona
    (phi3 tradujo "Raise stirrup forward" como "Elevar la pierna..."). None si la salida pasa."""
    if campo == "nombre":
        if _palabras_repetidas(traduccion) and not _palabras_repetidas(original):
            return "nombre con palabra repetida"
        return None
    if campo not in ("preparacion", "ejecucion") or parece_espanol(original):
        return None
    if _INGLES_RESIDUAL.search(traduccion):
        return "termino de equipamiento en ingles sin traducir"
    if _SUSTANTIVOS_PEGADOS.search(traduccion):
        return "sustantivos de equipamiento pegados sin preposicion"
    if _PIERNA.search(traduccion) and not _PIERNA_EN.search(original):
        return "menciona la pierna y el original no"
    return None


class LoteDetenido(ErrorTraduccion):
    """Error que no se arregla pasando a la fila siguiente: cuota diaria agotada (429 con una espera mayor que
    --max-espera-429) o clave rechazada (401/403). El lote confirma lo pendiente y termina."""


# Proveedores con API compatible con OpenAI (/chat/completions). Los límites del plan gratuito NO están en el código:
# cambian con el tiempo y se consultan en la consola de cada proveedor (ver docs/traduccion-catalogo.md).
PROVEEDORES = {
    "groq": {"url": "https://api.groq.com/openai/v1", "clave": "GROQ_API_KEY", "modelo": "qwen/qwen3.8-27b",
             "semilla": True, "pausa": 2.0},
    "gemini": {"url": "https://generativelanguage.googleapis.com/v1beta/openai", "clave": "GEMINI_API_KEY",
               "modelo": "gemini-2.5-flash", "semilla": False, "pausa": 4.0},
}
_RETRY_DELAY = re.compile(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"')
_PENSAMIENTO = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def esfuerzo_por_defecto(proveedor: str, modelo: str):
    """reasoning_effort que conviene mandar: sin razonamiento cuando el modelo lo permite (menos tokens y latencia).
    Qwen 3 en Groq y Gemini 2.5 aceptan 'none'; GPT-OSS no, su mínimo es 'low'. None = no se manda el parámetro."""
    m = modelo.lower()
    if proveedor == "groq" and "qwen" in m:
        return "none"
    if proveedor == "groq" and "gpt-oss" in m:
        return "low"
    if proveedor == "gemini" and m.startswith("gemini-2.5"):
        return "none"
    return None


class _TraductorHttp:
    """Bucle de reintentos común a Ollama y a las API remotas.

    Ante TimeoutError, URLError o HTTPError 5xx/408 reintenta hasta `reintentos` veces, con una espera creciente
    (espera, 2*espera, ...). Un HTTP 429 (límite de pedidos o de tokens) se trata aparte: se espera lo que indica el
    proveedor (cabecera Retry-After o retryDelay en el cuerpo) y no consume reintentos; si esa espera supera
    `max_espera_429` segundos, o tras `max_esperas_429` esperas seguidas, se lanza LoteDetenido (normalmente es la cuota
    diaria). 401/403 también detienen el lote. Los demás 4xx no se reintentan: la fila queda con error."""

    nombre = "el modelo"

    def __init__(self, timeout: float = 300, reintentos: int = 2, espera: float = 5, pausa: float = 0,
                 max_espera_429: float = 90, max_esperas_429: int = 8,
                 dormir=time.sleep, abrir=urllib.request.urlopen, avisar=print, reloj=time.monotonic):
        self.timeout = timeout
        self.reintentos = reintentos
        self.espera = espera
        self.pausa = pausa
        self.max_espera_429 = max_espera_429
        self.max_esperas_429 = max_esperas_429
        self._dormir, self._abrir, self._avisar, self._reloj = dormir, abrir, avisar, reloj
        self._ultimo = None

    def _pedido(self, mensajes: list) -> urllib.request.Request:
        raise NotImplementedError

    def _contenido(self, datos: dict) -> str:
        raise NotImplementedError

    @staticmethod
    def _reintentable(error: Exception) -> bool:
        if isinstance(error, urllib.error.HTTPError):
            return error.code >= 500 or error.code in (408, 429)
        return isinstance(error, (TimeoutError, urllib.error.URLError, ConnectionError))

    @staticmethod
    def espera_indicada(error: urllib.error.HTTPError, cuerpo: str):
        """Segundos que pide esperar el proveedor ante un 429: cabecera Retry-After (Groq) o retryDelay (Gemini)."""
        valor = error.headers.get("retry-after") if error.headers is not None else None
        try:
            if valor is not None:
                return float(valor)
        except ValueError:
            pass
        m = _RETRY_DELAY.search(cuerpo or "")
        return float(m.group(1)) if m else None

    def _respetar_pausa(self):
        """Pausa mínima entre llamadas (--pausa), para no chocar con el límite de pedidos por minuto."""
        if self.pausa and self._ultimo is not None:
            faltan = self.pausa - (self._reloj() - self._ultimo)
            if faltan > 0:
                self._dormir(faltan)
        self._ultimo = self._reloj()

    def __call__(self, mensajes: list) -> str:
        intentos = self.reintentos + 1
        intento, esperas_429 = 1, 0
        while True:
            self._respetar_pausa()
            try:
                with self._abrir(self._pedido(mensajes), timeout=self.timeout) as r:
                    datos = r.read().decode("utf-8")
            except urllib.error.HTTPError as e:
                cuerpo = ""
                try:
                    cuerpo = e.read().decode("utf-8", "replace")[:2000]
                except Exception:
                    pass
                if e.code in (401, 403):
                    raise LoteDetenido(f"{self.nombre} rechazó la clave (HTTP {e.code}). Revisar la variable de entorno "
                                       f"de la clave. {cuerpo[:200]}") from e
                if e.code == 429:
                    segundos = self.espera_indicada(e, cuerpo)
                    esperas_429 += 1
                    if segundos is None:
                        segundos = min(self.espera * (2 ** (esperas_429 - 1)), self.max_espera_429)
                    if segundos > self.max_espera_429 or esperas_429 > self.max_esperas_429:
                        raise LoteDetenido(f"límite de {self.nombre} (HTTP 429, pide esperar {segundos:g} s): "
                                           f"probablemente la cuota diaria. Volver a ejecutar más tarde. {cuerpo[:200]}") from e
                    self._avisar(f"  [LIMITE 429] espera de {segundos:g} s ({esperas_429}/{self.max_esperas_429})")
                    self._dormir(segundos + 0.5)
                    continue
                if not self._reintentable(e):
                    raise ErrorTraduccion(f"{self.nombre} respondió {e} {cuerpo[:200]}".strip()) from e
                error = e
            except (TimeoutError, urllib.error.URLError, ConnectionError) as e:
                error = e
            else:
                try:
                    return self._contenido(json.loads(datos))
                except (ValueError, KeyError, TypeError, IndexError) as e:
                    raise ErrorTraduccion(f"respuesta inesperada de {self.nombre}: {datos[:200]}") from e
            if intento >= intentos:
                raise ErrorTraduccion(f"{type(error).__name__} tras {intentos} intento(s): {error}") from error
            pausa = self.espera * intento
            self._avisar(f"  [REINTENTO {intento}/{self.reintentos}] {type(error).__name__}: {error}. Espera de {pausa:g} s")
            self._dormir(pausa)
            intento += 1


class TraductorOllama(_TraductorHttp):
    """Cliente mínimo de Ollama local (/api/chat) con temperatura 0 y semilla fija para resultados reproducibles."""

    nombre = "Ollama"

    def __init__(self, modelo: str, url: str, **kwargs):
        super().__init__(**kwargs)
        self.modelo = modelo
        self.url = url.rstrip("/") + "/api/chat"

    def _pedido(self, mensajes):
        cuerpo = json.dumps({"model": self.modelo, "messages": mensajes, "stream": False,
                             "options": {"temperature": 0, "seed": 42}}).encode("utf-8")
        return urllib.request.Request(self.url, data=cuerpo, headers={"Content-Type": "application/json"})

    def _contenido(self, datos):
        return datos["message"]["content"]


class TraductorApi(_TraductorHttp):
    """Cliente de una API compatible con OpenAI (/chat/completions): Groq o Gemini (AI Studio). Temperatura 0; semilla
    fija donde el proveedor la documenta (Groq); reasoning_effort para apagar o acotar el razonamiento del modelo.
    La clave va solo en la cabecera Authorization y nunca se imprime."""

    def __init__(self, proveedor: str, modelo: str, clave: str, url: str = None, esfuerzo: str = None, **kwargs):
        super().__init__(**kwargs)
        datos = PROVEEDORES[proveedor]
        self.nombre = proveedor.capitalize()
        self.modelo = modelo
        self._clave = clave
        self.url = (url or datos["url"]).rstrip("/") + "/chat/completions"
        self.semilla = datos["semilla"]
        self.esfuerzo = esfuerzo

    def _pedido(self, mensajes):
        cuerpo = {"model": self.modelo, "messages": mensajes, "temperature": 0, "stream": False}
        if self.semilla:
            cuerpo["seed"] = 42
        if self.esfuerzo:
            cuerpo["reasoning_effort"] = self.esfuerzo
        return urllib.request.Request(self.url, data=json.dumps(cuerpo).encode("utf-8"),
                                      headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._clave}",
                                               "User-Agent": "gymbro-traducir-catalogo"})

    def _contenido(self, datos):
        contenido = datos["choices"][0]["message"]["content"]
        if contenido is None:
            raise KeyError("content vacío")
        return _PENSAMIENTO.sub("", contenido).strip()


def traducir_campo(texto: str, campo: str, glosario: dict, traductor, contexto: dict = None, rechazos: list = None):
    """Traduce con el modelo; None si la salida no pasa las guardas (el campo queda sin traducir). Si se pasa la lista
    `rechazos`, se le agrega lo necesario para diagnosticar cada rechazo: campo, original, respuesta cruda, salida limpia
    y regla que la rechazó. Los errores de red o de tiempo (ErrorTraduccion) se propagan: los maneja el lote."""
    if not texto or not texto.strip():
        return texto
    mensajes = armar_mensajes(texto, campo, terminos_relevantes(texto, glosario), contexto)
    crudo = traductor(mensajes)
    salida = corregir_patrones(limpiar_salida(crudo, campo), campo, texto)
    motivo = motivo_rechazo(texto, salida, campo)
    if motivo is None:
        return salida
    if rechazos is not None:
        rechazos.append({"campo": campo, "original": texto, "respuesta": crudo, "limpia": salida, "motivo": motivo})
    return None


def traducir_fila(fila: dict, glosario: dict, traductor, rechazos: list = None) -> tuple:
    """Devuelve (valores traducidos, campos que fallaron). Si algo falla, la fila no se guarda (todo o nada).
    El músculo principal se resuelve primero para pasarlo, junto con la preparación y la ejecución, como contexto
    del nombre."""
    nuevos = {}
    mp = traducir_musculo_principal(fila["musculo_principal"], glosario)
    nuevos["musculo_principal"] = mp if mp is not None else traducir_campo(fila["musculo_principal"], "musculos", glosario,
                                                                           traductor, rechazos=rechazos)
    for campo in CAMPOS_TEXTO:
        contexto = contexto_nombre(fila, nuevos["musculo_principal"]) if campo == "nombre" else None
        nuevos[campo] = traducir_campo(fila[campo], campo, glosario, traductor, contexto, rechazos)
    for campo in CAMPOS_MUSCULOS:
        valor = traducir_lista_musculos(fila[campo], glosario)
        nuevos[campo] = valor if valor is not None else traducir_campo(fila[campo], "musculos", glosario, traductor,
                                                                       rechazos=rechazos)
    fallidos = [c for c, v in nuevos.items() if v is None]
    return nuevos, fallidos


def texto_original(fila: dict) -> str:
    return json.dumps({c: fila[c] for c in CAMPOS_TEXTO + ("musculo_principal",) + CAMPOS_MUSCULOS}, ensure_ascii=False)


COLUMNAS = ("id",) + CAMPOS_TEXTO + ("musculo_principal",) + CAMPOS_MUSCULOS

SQL_PENDIENTES = (
    "SELECT " + ", ".join(COLUMNAS) + " FROM ejercicios "
    "WHERE origen = 'Dataset' AND traduccion_version IS NULL ORDER BY id LIMIT %s"
)
# Variantes: solo ciertos ids (--ids) o salteando los ya omitidos por las guardas (registro de omitidos).
SQL_PENDIENTES_IDS = (
    "SELECT " + ", ".join(COLUMNAS) + " FROM ejercicios "
    "WHERE origen = 'Dataset' AND traduccion_version IS NULL AND id::text = ANY(%s) ORDER BY id LIMIT %s"
)
SQL_PENDIENTES_EXCLUYENDO = (
    "SELECT " + ", ".join(COLUMNAS) + " FROM ejercicios "
    "WHERE origen = 'Dataset' AND traduccion_version IS NULL AND NOT (id::text = ANY(%s)) ORDER BY id LIMIT %s"
)
RUTA_OMITIDOS = "omitidos_traduccion.jsonl"


def leer_omitidos(ruta: str) -> list:
    """Ids registrados como omitidos en corridas anteriores (una línea JSON por fila omitida)."""
    if not ruta or not os.path.exists(ruta):
        return []
    ids = []
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            try:
                ids.append(str(json.loads(linea)["id"]))
            except (ValueError, KeyError, TypeError):
                continue
    return sorted(set(ids))


def registrar_omitido(ruta: str, fila: dict, version: str, rechazos: list):
    with open(ruta, "a", encoding="utf-8") as f:
        f.write(json.dumps({"id": str(fila["id"]), "nombre": fila["nombre"], "version": version,
                            "fecha": time.strftime("%Y-%m-%dT%H:%M:%S"), "rechazos": rechazos}, ensure_ascii=False) + "\n")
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
                  confirmar=None, commit_cada: int = 1, max_errores_seguidos: int = 3, reloj=time.monotonic,
                  ids: list = None, excluir: list = None, ruta_omitidos: str = None, diagnostico: bool = False) -> dict:
    """Traduce las filas pendientes. `confirmar` (por ejemplo conn.commit) se llama cada `commit_cada` filas guardadas
    y al final, para que un corte no pierda lo ya traducido. Una fila que falla por red o tiempo (ErrorTraduccion) no
    llega a ejecutar SQL, así que la transacción queda sana: se informa y se sigue; tras `max_errores_seguidos` filas
    fallidas seguidas (0 = sin tope) el lote se detiene. Con dry_run no se escribe ni se confirma nada.

    Cada fila omitida por las guardas muestra la regla que la rechazó; con `diagnostico`, también la respuesta cruda y
    la limpia. Si hay `ruta_omitidos` (y no es dry_run), la fila se agrega a ese registro JSONL. `ids` limita el lote a
    esos ejercicios; `excluir` los saltea (por ejemplo, los ya omitidos, para no gastar cuota en cada corrida)."""
    if ids:
        cur.execute(SQL_PENDIENTES_IDS, (list(ids), limite))
    elif excluir:
        cur.execute(SQL_PENDIENTES_EXCLUYENDO, (list(excluir), limite))
    else:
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
            rechazos = []
            nuevos, fallidos = traducir_fila(fila, glosario, traductor, rechazos)
        except LoteDetenido as e:
            resumen["errores"] += 1
            salida(f"[DETENIDO] {i}/{len(filas)} {fila['id']}: {e}")
            resumen["detenido"] = True
            resumen["motivo"] = "cuota o clave"
            break
        except ErrorTraduccion as e:
            resumen["errores"] += 1
            errores_seguidos += 1
            salida(f"[ERROR] {i}/{len(filas)} {fila['id']}: {e}. La fila queda sin traducir.")
            if max_errores_seguidos and errores_seguidos >= max_errores_seguidos:
                salida(f"[DETENIDO] {errores_seguidos} filas seguidas con error: revisar el proveedor (--timeout, modelo, red o memoria).")
                resumen["detenido"] = True
                break
            continue
        errores_seguidos = 0
        if fallidos:
            resumen["fallidos"] += 1
            detalle = "; ".join(f"{r['campo']}: {r['motivo']}" for r in rechazos)
            salida(f"[OMITIDO] {i}/{len(filas)} {fila['id']} ({fila['nombre']}): no pasó las guardas en "
                   f"{', '.join(fallidos)} [{detalle}]")
            if diagnostico:
                for r in rechazos:
                    salida(f"    campo {r['campo']} | original: {r['original']!r}")
                    salida(f"    respuesta cruda: {r['respuesta']!r}")
                    salida(f"    salida limpia:   {r['limpia']!r}")
            if ruta_omitidos and not dry_run:
                registrar_omitido(ruta_omitidos, fila, version, rechazos)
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


def asignar_estratos(tamanios: dict, cantidad: int, minimo: int) -> dict:
    """Cuántas filas tomar de cada estrato (versión de traducción) para una muestra de `cantidad`.

    Primero cada estrato recibe `minimo` filas (o todas, si tiene menos), así ninguna versión queda afuera aunque sea
    chica. El resto de la cuota se reparte en proporción a las filas que le quedan a cada estrato, por el método del
    mayor resto (empates por nombre de versión, para que sea reproducible). Si los mínimos ya superan `cantidad`, la
    muestra es más grande que lo pedido: se prioriza que aparezcan todas las versiones.
    """
    asignado = {v: min(n, minimo) for v, n in tamanios.items()}
    resto = cantidad - sum(asignado.values())
    disponibles = {v: tamanios[v] - asignado[v] for v in tamanios}
    total_disp = sum(disponibles.values())
    if resto <= 0 or total_disp == 0:
        return asignado
    resto = min(resto, total_disp)
    cuotas = {v: resto * d / total_disp for v, d in disponibles.items()}
    for v, c in cuotas.items():
        asignado[v] += int(c)
    faltan = resto - sum(int(c) for c in cuotas.values())
    orden = sorted((v for v in cuotas if asignado[v] < tamanios[v]),
                   key=lambda v: (-(cuotas[v] - int(cuotas[v])), v))
    for v in orden[:faltan]:
        asignado[v] += 1
    return asignado


def elegir_muestra(filas: list, cantidad: int, semilla: int = 2026, estratificar: bool = False,
                   minimo_estrato: int = 3) -> list:
    """Filas de la muestra, ordenadas por id. La versión de traducción es la última columna de cada fila."""
    azar = random.Random(semilla)
    if not estratificar:
        return azar.sample(filas, min(cantidad, len(filas)))
    estratos = {}
    for fila in filas:
        estratos.setdefault(fila[-1], []).append(fila)
    cuotas = asignar_estratos({v: len(f) for v, f in estratos.items()}, cantidad, minimo_estrato)
    muestra = []
    for version in sorted(estratos):
        muestra.extend(azar.sample(estratos[version], cuotas[version]))
    return sorted(muestra, key=lambda f: f[0])


def exportar_muestra(cur, cantidad: int, ruta: str, semilla: int = 2026, estratificar: bool = False,
                     minimo_estrato: int = 3) -> dict:
    """CSV con original y traducción de una muestra aleatoria reproducible, para la revisión humana por muestreo.

    Con `estratificar`, la muestra se toma por traduccion_version (ver asignar_estratos). Devuelve cuántas filas de cada
    versión salieron en la muestra y cuántas tiene cada versión en el catálogo.
    """
    cur.execute("SELECT id, nombre, preparacion, ejecucion, texto_original::text, traduccion_version FROM ejercicios "
                "WHERE traduccion_version IS NOT NULL ORDER BY id")
    filas = cur.fetchall()
    muestra = elegir_muestra(filas, cantidad, semilla, estratificar, minimo_estrato)
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "nombre_original", "nombre", "ejecucion_original", "ejecucion", "version", "correcta (si/no)", "correccion"])
        for id_, nombre, _prep, ejec, original, version in muestra:
            o = json.loads(original)
            w.writerow([id_, o.get("nombre"), nombre, o.get("ejecucion"), ejec, version, "", ""])
    reporte = {}
    for fila in filas:
        reporte.setdefault(fila[-1], {"catalogo": 0, "muestra": 0})["catalogo"] += 1
    for fila in muestra:
        reporte[fila[-1]]["muestra"] += 1
    return reporte


def formatear_reporte_muestra(reporte: dict, ruta: str) -> str:
    total = sum(r["muestra"] for r in reporte.values())
    lineas = [f"Muestra de {total} ejercicios en {ruta}", "  version | en la muestra | en el catalogo"]
    for version in sorted(reporte, key=lambda v: (-reporte[v]["catalogo"], v)):
        r = reporte[version]
        lineas.append(f"  {version} | {r['muestra']} | {r['catalogo']}")
    return "\n".join(lineas)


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
    p.add_argument("--proveedor", choices=("ollama",) + tuple(PROVEEDORES), default="ollama",
                   help="ollama (local), groq o gemini (API con plan gratuito; clave en GROQ_API_KEY o GEMINI_API_KEY)")
    p.add_argument("--modelo", help="modelo a usar; por defecto OLLAMA_MODELO_TRADUCCION (ollama), "
                                    + ", ".join(f"{k}: {v['modelo']}" for k, v in PROVEEDORES.items()))
    p.add_argument("--esfuerzo-razonamiento", choices=("auto", "omitir", "none", "low", "medium", "high"), default="auto",
                   help="reasoning_effort para las API (auto: none en Qwen 3 y Gemini 2.5, low en GPT-OSS)")
    p.add_argument("--dry-run", action="store_true", help="traduce y muestra, sin guardar (igual consume cuota de la API)")
    p.add_argument("--limite", type=int, default=1000)
    p.add_argument("--muestra", type=int, help="exporta una muestra de N filas traducidas a muestra_traduccion.csv y termina")
    p.add_argument("--estratificar", action="store_true",
                   help="con --muestra, toma filas de cada traduccion_version (mínimo por versión y el resto proporcional)")
    p.add_argument("--minimo-estrato", type=_entero_positivo(1), default=3,
                   help="con --estratificar, filas mínimas por versión (o todas si tiene menos); por defecto 3")
    p.add_argument("--commit-cada", type=_entero_positivo(1), default=1,
                   help="confirma en la base cada N filas guardadas (por defecto 1: no se pierde nada ante un corte)")
    p.add_argument("--reintentos", type=_entero_positivo(0), default=2,
                   help="reintentos por llamada ante TimeoutError, URLError o HTTPError 5xx/408 (por defecto 2)")
    p.add_argument("--espera", type=float, default=5,
                   help="segundos de espera antes del primer reintento; crece en cada intento (por defecto 5)")
    p.add_argument("--timeout", type=_segundos, default=None,
                   help="segundos máximos por llamada (por defecto 300 con ollama y 60 con las API)")
    p.add_argument("--pausa", type=float, default=None,
                   help="segundos mínimos entre llamadas (por defecto 0 con ollama, 2 con groq y 4 con gemini)")
    p.add_argument("--max-espera-429", type=_segundos, default=90,
                   help="si un 429 pide esperar más que esto, el lote se detiene: suele ser la cuota diaria (por defecto 90)")
    p.add_argument("--max-errores-seguidos", type=_entero_positivo(0), default=3,
                   help="detiene el lote tras N filas seguidas con error de red o tiempo; 0 = sin tope (por defecto 3)")
    p.add_argument("--diagnostico", action="store_true",
                   help="en cada fila omitida muestra el original, la respuesta cruda del modelo y la salida limpia")
    p.add_argument("--ids", nargs="+", metavar="ID", help="procesa solo estos ejercicios (si siguen pendientes)")
    p.add_argument("--reintentar-omitidos", action="store_true",
                   help=f"vuelve a procesar las filas registradas en {RUTA_OMITIDOS} (por defecto se saltean)")
    return p


def crear_traductor(a, entorno=os.environ):
    """Devuelve (traductor, etiqueta del modelo para traduccion_version). Sale con un mensaje si falta configuración.
    Con ollama la etiqueta es el modelo solo (compatible con lo ya documentado); con una API lleva el proveedor
    adelante ("groq:qwen/qwen3.8-27b") para que la auditoría muestre dónde se tradujo cada fila."""
    comunes = dict(reintentos=a.reintentos, espera=a.espera, max_espera_429=a.max_espera_429)
    if a.proveedor == "ollama":
        modelo = (a.modelo or entorno.get("OLLAMA_MODELO_TRADUCCION") or entorno.get("OLLAMA_MODELO_GENERACION") or "").strip()
        if not modelo:
            sys.exit("Definí OLLAMA_MODELO_TRADUCCION (o OLLAMA_MODELO_GENERACION) con un modelo de Ollama instalado, o usá --modelo.")
        traductor = TraductorOllama(modelo, entorno.get("OLLAMA_HOST", "http://localhost:11434"),
                                    timeout=a.timeout or 300, pausa=a.pausa or 0, **comunes)
        return traductor, modelo
    datos = PROVEEDORES[a.proveedor]
    clave = (entorno.get(datos["clave"]) or "").strip()
    if not clave:
        sys.exit(f"Falta la variable de entorno {datos['clave']} con la clave de {a.proveedor} (ver docs/traduccion-catalogo.md).")
    modelo = (a.modelo or datos["modelo"]).strip()
    esfuerzo = {"auto": esfuerzo_por_defecto(a.proveedor, modelo), "omitir": None}.get(a.esfuerzo_razonamiento,
                                                                                       a.esfuerzo_razonamiento)
    traductor = TraductorApi(a.proveedor, modelo, clave, url=entorno.get("TRADUCCION_API_URL"), esfuerzo=esfuerzo,
                             timeout=a.timeout or 60, pausa=datos["pausa"] if a.pausa is None else a.pausa, **comunes)
    return traductor, f"{a.proveedor}:{modelo}"


def main(argv=None):
    a = crear_parser().parse_args(argv)

    conn = conectar()
    cur = conn.cursor()
    try:
        if a.muestra:
            reporte = exportar_muestra(cur, a.muestra, "muestra_traduccion.csv", estratificar=a.estratificar,
                                       minimo_estrato=a.minimo_estrato)
            print(formatear_reporte_muestra(reporte, "muestra_traduccion.csv"))
            return
        traductor, etiqueta = crear_traductor(a)
        glosario = cargar_glosario()
        version = f"{glosario['version']}/{etiqueta}"[:80]
        print(f"Proveedor {a.proveedor}, version {version}{', sin guardar' if a.dry_run else ''}")
        try:
            excluir = [] if (a.ids or a.reintentar_omitidos) else leer_omitidos(RUTA_OMITIDOS)
            if excluir:
                print(f"Se saltean {len(excluir)} ejercicios ya omitidos (ver {RUTA_OMITIDOS}; --reintentar-omitidos los incluye)")
            resumen = ejecutar_lote(cur, glosario, traductor, version, a.limite, a.dry_run, confirmar=conn.commit,
                                    commit_cada=a.commit_cada, max_errores_seguidos=a.max_errores_seguidos,
                                    ids=a.ids, excluir=excluir, ruta_omitidos=RUTA_OMITIDOS, diagnostico=a.diagnostico)
        except KeyboardInterrupt:
            conn.rollback()  # solo se pierden las filas aún sin confirmar (ninguna con --commit-cada 1)
            sys.exit("Interrumpido. Lo confirmado queda guardado; volver a ejecutar para retomar lo que falta.")
        except Exception:
            conn.rollback()  # error de base u otro inesperado: no se deja la transacción abierta ni a medias
            raise
        print(f"Resumen: {resumen} (version {version}{', sin guardar' if a.dry_run else ''})")
        if resumen.get("detenido"):
            sys.exit(3 if resumen.get("motivo") else 2)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
