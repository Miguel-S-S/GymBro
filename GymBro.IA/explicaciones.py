"""Etapa 9b-4 (RF-16): redaccion de la explicacion de una rutina con un modelo de lenguaje local (Ollama).

La IA NO decide nada: recibe SOLO hechos deterministas de la rutina ya generada (los arma GymBro.Api) y los redacta en
espanol. No recibe datos de salud (IMC, hipertension, diabetes, limitaciones): el esquema de la peticion no tiene esos
campos y pydantic descarta cualquier campo desconocido. Este servicio devuelve el texto del modelo tal cual; GymBro.Api
lo verifica en codigo (guardas G1 a G5: forma, numeros, ejercicios ajenos, terminos prohibidos y largo) y, si alguna falla,
responde con una plantilla determinista.

El modelo se configura con OLLAMA_MODELO_GENERACION (sin valor por defecto: la eleccion depende de la prueba de hardware,
PUNTO DE ESPERA 2), igual que en sustitutos.py. Sin modelo configurado u Ollama caido, responde 503 sin efectos.
"""
from __future__ import annotations

import json
import os
import time
from typing import List, Optional

import ollama
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()

MAX_LINEAS = 20


class MotivoLinea(BaseModel):
    posicion: Optional[int] = None
    posicionEnRotacion: Optional[int] = None
    cantidadCandidatos: Optional[int] = None
    huboExclusionesPorLimitacion: bool = False
    huboExclusionesPorEquipamiento: bool = False


class HechosLinea(BaseModel):
    lineaId: str
    orden: int
    ejercicio: str
    zona: Optional[str] = None
    musculoPrincipal: Optional[str] = None
    equipamiento: Optional[str] = None
    series: int
    minimo: int
    maximo: int
    unidad: str
    rir: Optional[int] = None
    descansoSegundos: int
    rol: Optional[str] = None
    grupo: Optional[str] = None
    tempoExcentricoSeg: Optional[int] = None
    cargaSugeridaKg: Optional[float] = None
    origenDosis: str
    motivo: Optional[MotivoLinea] = None


class HechosGenerales(BaseModel):
    origen: str
    estado: str
    objetivo: str
    nivel: str
    cantidadEjercicios: int
    seriesTotales: int
    zonasOmitidas: List[str] = Field(default_factory=list)
    filtroEquipamiento: bool = False
    protocoloVersion: Optional[str] = None
    numeroGeneracion: Optional[int] = None


class Hechos(BaseModel):
    general: HechosGenerales
    lineas: List[HechosLinea] = Field(min_length=1, max_length=MAX_LINEAS)


class PeticionExplicacion(BaseModel):
    hechos: Hechos


SISTEMA = (
    "Sos un asistente de un gimnasio. Tu tarea es redactar, en espanol rioplatense neutro, por que una rutina de "
    "entrenamiento quedo armada como quedo, usando SOLO los datos que se te dan. No decidas nada ni cambies ningun valor. "
    "Escribi 1 o 2 oraciones por cada ejercicio y un texto general breve. No agregues ejercicios, numeros, diagnosticos "
    "ni consejos de alimentacion, y no uses otros numeros que los dados. El descanso esta en segundos: escribilo siempre "
    "en segundos, nunca en minutos. "
    'Responde UNICAMENTE con JSON con esta forma: {"general": "<texto>", "lineas": [{"lineaId": "<lineaId dado>", '
    '"texto": "<texto>"}]}, con exactamente una entrada por cada lineaId dado y repitiendo ese lineaId sin cambios.'
)


def armar_mensajes(p: PeticionExplicacion) -> list[dict]:
    datos = p.hechos.model_dump(exclude_none=True)
    usuario = (
        "Redacta la explicacion de esta rutina a partir de estos hechos (JSON):\n"
        + json.dumps(datos, ensure_ascii=False, indent=1)
    )
    return [{"role": "system", "content": SISTEMA}, {"role": "user", "content": usuario}]


@router.post("/explicar-prescripcion")
def explicar_prescripcion(p: PeticionExplicacion):
    modelo = os.environ.get("OLLAMA_MODELO_GENERACION", "").strip()
    if not modelo:
        raise HTTPException(status_code=503, detail="No hay modelo de generacion configurado (OLLAMA_MODELO_GENERACION).")
    inicio = time.perf_counter()
    try:
        r = ollama.chat(model=modelo, messages=armar_mensajes(p), format="json",
                        options={"temperature": 0, "num_predict": 1500})
    except Exception as e:  # Ollama caido o modelo no instalado
        raise HTTPException(status_code=503, detail=f"Ollama no disponible: {e}")
    latencia = (time.perf_counter() - inicio) * 1000
    mensaje = r["message"] if isinstance(r, dict) else r.message
    contenido = mensaje["content"] if isinstance(mensaje, dict) else mensaje.content
    return {"modelo": modelo, "respuesta": contenido, "latencia_ms": latencia}
