"""Etapa 9b-5: medicion de la fidelidad de la explicacion de rutinas (RF-16). Solo informa lo que se ejecuta.

Para cada socio lista sus prescripciones (GET api/Socio/{socioId}/prescripciones) y pide la explicacion de cada una
(GET .../{prescripcionId}/explicacion). Mide:
  - cuantas respuestas redacto el modelo y pasaron las guardas (fuente=modelo), y su porcentaje;
  - cuantas cayeron a la plantilla, por motivo (G1 a G5, modelo_no_disponible u otros);
  - latencia media, mediana y maxima de cada llamada, medida del lado del cliente (incluye API, IA y modelo);
  - modelo informado (la API solo lo informa cuando fuente=modelo).
La salida JSON tiene ids y conteos: no guarda el texto de las explicaciones ni otros datos de los socios.

USAR SOLO SOBRE UNA BASE DESCARTABLE CON DATOS Sintetico. La API no expone el origen de los datos, asi que este script
no puede comprobarlo. Cada explicacion pedida deja ademas una fila de auditoria EXPLICACION_RUTINA en esa base.

Requisitos: GymBro.Api y GymBro.IA (con OLLAMA_MODELO_GENERACION) y Ollama en ejecucion.
Variables: GYMBRO_API_URL (por defecto http://localhost:5069), GYMBRO_API_TOKEN (Dueno o Personal Trainer).
Uso: python GymBro.IA/evaluacion/evaluar_explicaciones.py [--socios ID ...] [--limite N] [--salida CARPETA]
Codigos de salida: 0 midio al menos una explicacion; 1 no pudo medir ninguna o falta configuracion.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import statistics
import sys
import time
from pathlib import Path

import requests

SALIDA = Path(__file__).resolve().parents[2] / "docs" / "pfc" / "evaluacion" / "resultados"
MOTIVOS = ("G1", "G2", "G3", "G4", "G5", "modelo_no_disponible", "otros")


class ErrorMedicion(Exception):
    """No se puede medir: el mensaje dice por que."""


def _pedir(sesion, url: str, token: str, timeout: float):
    try:
        r = sesion.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=timeout)
    except requests.RequestException as e:
        return None, type(e).__name__
    if r.status_code == 401:
        raise ErrorMedicion("La API rechazo el token (401). Revise GYMBRO_API_TOKEN: puede estar vencido.")
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}"
    try:
        return r.json(), None
    except ValueError:
        return None, "respuesta que no es JSON"


def medir(sesion, api: str, token: str, socios: list[str] | None, limite: int | None, timeout: float,
          reloj=time.perf_counter) -> tuple[list[dict], list[dict]]:
    """Devuelve (registros, errores). Ninguno de los dos contiene textos ni nombres."""
    if not socios:
        datos, error = _pedir(sesion, f"{api}/api/Socio", token, timeout)
        if error:
            raise ErrorMedicion(f"No se pudo listar los socios: {error}.")
        socios = [s["id"] for s in datos]
    if not socios:
        raise ErrorMedicion("No hay socios visibles para este token.")

    registros: list[dict] = []
    errores: list[dict] = []
    prescripciones_vistas = 0
    for socio in socios:
        if limite is not None and len(registros) >= limite:
            break
        base = f"{api}/api/Socio/{socio}/prescripciones"
        rutinas, error = _pedir(sesion, base, token, timeout)
        if error:
            errores.append({"socioId": socio, "error": error})
            continue
        prescripciones_vistas += len(rutinas)
        for rutina in rutinas:
            if limite is not None and len(registros) >= limite:
                break
            inicio = reloj()
            datos, error = _pedir(sesion, f"{base}/{rutina['id']}/explicacion", token, timeout)
            latencia = (reloj() - inicio) * 1000
            if error:
                errores.append({"socioId": socio, "prescripcionId": rutina["id"], "error": error})
                continue
            fuente = datos.get("fuente")
            motivo = datos.get("motivoPlantilla")
            if fuente != "modelo" and motivo not in MOTIVOS:
                motivo = "otros"
            registros.append({
                "socioId": socio,
                "prescripcionId": rutina["id"],
                "fuente": "modelo" if fuente == "modelo" else "plantilla",
                "motivoPlantilla": None if fuente == "modelo" else motivo,
                "modelo": datos.get("modelo"),
                "latencia_ms": round(latencia, 1),
            })

    if not registros:
        if prescripciones_vistas == 0 and not errores:
            raise ErrorMedicion("Los socios consultados no tienen prescripciones: no hay nada que medir.")
        detalle = "; ".join(sorted({e["error"] for e in errores})) or "sin detalle"
        raise ErrorMedicion(f"No se obtuvo ninguna explicacion. Errores: {detalle}.")
    return registros, errores


def resumir(registros: list[dict]) -> dict:
    total = len(registros)
    del_modelo = sum(r["fuente"] == "modelo" for r in registros)
    motivos = {m: 0 for m in MOTIVOS}
    for r in registros:
        if r["fuente"] == "plantilla":
            motivos[r["motivoPlantilla"]] += 1
    latencias = [r["latencia_ms"] for r in registros]
    return {
        "total": total,
        "fuente_modelo": del_modelo,
        "porcentaje_modelo": round(100.0 * del_modelo / total, 1) if total else None,
        "motivos_plantilla": motivos,
        "latencia_media_ms": round(statistics.fmean(latencias), 1) if total else None,
        "latencia_mediana_ms": round(statistics.median(latencias), 1) if total else None,
        "latencia_max_ms": max(latencias) if total else None,
        "modelos": sorted({r["modelo"] for r in registros if r["modelo"]}),
    }


def _positivo(valor: str) -> int:
    n = int(valor)
    if n < 1:
        raise argparse.ArgumentTypeError("debe ser 1 o mayor")
    return n


def main(argv: list[str] | None = None, sesion=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--socios", nargs="+", help="ids de socios; sin esta opcion, todos los visibles para el token")
    ap.add_argument("--limite", type=_positivo, help="maximo de explicaciones a medir")
    ap.add_argument("--salida", type=Path, default=SALIDA, help="carpeta de la salida JSON")
    ap.add_argument("--timeout", type=float, default=300, help="segundos maximos por llamada")
    args = ap.parse_args(argv)

    api = os.environ.get("GYMBRO_API_URL", "http://localhost:5069").rstrip("/")
    token = os.environ.get("GYMBRO_API_TOKEN")
    if not token:
        print("Falta GYMBRO_API_TOKEN.", file=sys.stderr)
        return 1
    try:
        registros, errores = medir(sesion or requests.Session(), api, token, args.socios, args.limite, args.timeout)
    except ErrorMedicion as e:
        print(e, file=sys.stderr)
        return 1

    resumen = resumir(registros)
    ahora = dt.datetime.now()
    args.salida.mkdir(parents=True, exist_ok=True)
    destino = args.salida / f"medicion-explicaciones-{ahora.strftime('%Y%m%d-%H%M%S')}.json"
    destino.write_text(json.dumps({"fecha": ahora.isoformat(timespec="seconds"), "resumen": resumen,
                                   "detalle": registros, "errores": errores}, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
    if errores:
        print(f"Aviso: {len(errores)} llamadas fallaron y no entran en el resumen.")
    if resumen["motivos_plantilla"]["modelo_no_disponible"] == resumen["total"]:
        print("Aviso: el modelo no respondio nunca; esta corrida no mide fidelidad.")
    print(f"Salida guardada en {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
