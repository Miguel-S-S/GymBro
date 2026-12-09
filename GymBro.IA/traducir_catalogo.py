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

Uso:
  POSTGRES_PASSWORD=... OLLAMA_MODELO_TRADUCCION=<modelo> python traducir_catalogo.py [--dry-run] [--limite N]
  POSTGRES_PASSWORD=... python traducir_catalogo.py --muestra 30   # CSV para la revisión por muestreo
"""
import argparse
import csv
import json
import os
import random
import re
import sys
import urllib.request
from pathlib import Path

RUTA_GLOSARIO = Path(__file__).with_name("glosario_catalogo.json")
CAMPOS_TEXTO = ("nombre", "preparacion", "ejecucion")
CAMPOS_MUSCULOS = ("sinergistas", "estabilizadores")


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


def armar_mensajes(texto: str, campo: str, terminos: dict) -> list:
    tipo = {
        "nombre": "el nombre de un ejercicio de gimnasio. Devolvé un nombre corto, sin punto final",
        "preparacion": "la preparación de un ejercicio de gimnasio (posición inicial)",
        "ejecucion": "la ejecución de un ejercicio de gimnasio",
        "musculos": "una lista de músculos separada por comas. Conservá las comas",
    }[campo]
    glosario = "\n".join(f"- {en} = {es}" for en, es in terminos.items()) or "- (sin términos)"
    sistema = (
        "Sos un traductor técnico de inglés a español rioplatense neutro, con el vocabulario que se usa en los gimnasios "
        "de Argentina. Traducí con fidelidad, sin agregar ni quitar indicaciones, y usá el modo imperativo con 'usted' "
        "en las instrucciones. Respetá este glosario obligatorio:\n" + glosario + "\n"
        "Devolvé solo la traducción, en una línea, sin comillas ni explicaciones."
    )
    return [
        {"role": "system", "content": sistema},
        {"role": "user", "content": f"Traducí {tipo}:\n{texto}"},
    ]


def limpiar_salida(texto: str) -> str:
    t = (texto or "").strip()
    t = re.sub(r"^(traducci[oó]n\s*:\s*)", "", t, flags=re.IGNORECASE)
    return t.strip().strip('"“”«»\'').strip()


def salida_valida(original: str, traduccion: str, campo: str) -> bool:
    """Guardas mínimas: no vacía, una sola línea, longitud razonable y distinta del original (salvo textos de 1 palabra)."""
    if not traduccion or "\n" in traduccion:
        return False
    largo_o, largo_t = len(original), len(traduccion)
    if largo_t > 3 * largo_o + 20 or largo_t < 0.3 * largo_o:
        return False
    if traduccion.strip().lower() == original.strip().lower() and len(original.split()) > 1:
        return False
    if campo == "nombre" and largo_t > 120:
        return False
    return True


class TraductorOllama:
    """Cliente mínimo de Ollama (/api/chat) con temperatura 0 y semilla fija para resultados reproducibles."""

    def __init__(self, modelo: str, url: str):
        self.modelo = modelo
        self.url = url.rstrip("/") + "/api/chat"

    def __call__(self, mensajes: list) -> str:
        cuerpo = json.dumps({"model": self.modelo, "messages": mensajes, "stream": False,
                             "options": {"temperature": 0, "seed": 42}}).encode("utf-8")
        pedido = urllib.request.Request(self.url, data=cuerpo, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(pedido, timeout=300) as r:
            return json.loads(r.read().decode("utf-8"))["message"]["content"]


def traducir_campo(texto: str, campo: str, glosario: dict, traductor):
    """Traduce con el modelo; None si la salida no pasa las guardas (el campo queda sin traducir)."""
    if not texto or not texto.strip():
        return texto
    salida = limpiar_salida(traductor(armar_mensajes(texto, campo, terminos_relevantes(texto, glosario))))
    return salida if salida_valida(texto, salida, campo) else None


def traducir_fila(fila: dict, glosario: dict, traductor) -> tuple:
    """Devuelve (valores traducidos, campos que fallaron). Si algo falla, la fila no se guarda (todo o nada)."""
    nuevos, fallidos = {}, []
    for campo in CAMPOS_TEXTO:
        nuevos[campo] = traducir_campo(fila[campo], campo, glosario, traductor)
    mp = traducir_musculo_principal(fila["musculo_principal"], glosario)
    nuevos["musculo_principal"] = mp if mp is not None else traducir_campo(fila["musculo_principal"], "musculos", glosario, traductor)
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


def ejecutar_lote(cur, glosario: dict, traductor, version: str, limite: int, dry_run: bool, salida=print) -> dict:
    cur.execute(SQL_PENDIENTES, (limite,))
    filas = [dict(zip(COLUMNAS, r)) for r in cur.fetchall()]
    resumen = {"pendientes": len(filas), "traducidos": 0, "fallidos": 0}
    for fila in filas:
        nuevos, fallidos = traducir_fila(fila, glosario, traductor)
        if fallidos:
            resumen["fallidos"] += 1
            salida(f"[OMITIDO] {fila['id']}: no pasó las guardas en {', '.join(fallidos)}")
            continue
        resumen["traducidos"] += 1
        salida(f"[OK] {fila['nombre']} -> {nuevos['nombre']}")
        if not dry_run:
            cur.execute(SQL_GUARDAR, (nuevos["nombre"], nuevos["preparacion"], nuevos["ejecucion"], nuevos["musculo_principal"],
                                      nuevos["sinergistas"], nuevos["estabilizadores"], texto_original(fila), version, fila["id"]))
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


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true", help="traduce y muestra, sin guardar")
    p.add_argument("--limite", type=int, default=1000)
    p.add_argument("--muestra", type=int, help="exporta una muestra de N filas traducidas a muestra_traduccion.csv y termina")
    a = p.parse_args(argv)

    conn = conectar()
    cur = conn.cursor()
    if a.muestra:
        n = exportar_muestra(cur, a.muestra, "muestra_traduccion.csv")
        print(f"Muestra de {n} ejercicios en muestra_traduccion.csv")
        return
    modelo = (os.environ.get("OLLAMA_MODELO_TRADUCCION") or os.environ.get("OLLAMA_MODELO_GENERACION") or "").strip()
    if not modelo:
        sys.exit("Definí OLLAMA_MODELO_TRADUCCION (o OLLAMA_MODELO_GENERACION) con un modelo de Ollama instalado.")
    glosario = cargar_glosario()
    traductor = TraductorOllama(modelo, os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
    version = f"{glosario['version']}/{modelo}"[:80]
    resumen = ejecutar_lote(cur, glosario, traductor, version, a.limite, a.dry_run)
    if not a.dry_run:
        conn.commit()
    print(f"Resumen: {resumen} (version {version}{', sin guardar' if a.dry_run else ''})")


if __name__ == "__main__":
    main()
