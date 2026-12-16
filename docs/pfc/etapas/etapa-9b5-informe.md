# Etapa 9b-5 — Sincronización documental y medición de fidelidad de la explicación

Rama `main`, sobre `392a9f2`. Cambios sin commitear. No cambia el comportamiento de la aplicación: no se tocó código de `GymBro.Domain`, `GymBro.Application`, `GymBro.Infrastructure`, `GymBro.Api` ni `GymBro.Web`. Sin migración ni dependencias nuevas.

## Qué se hizo

| Pedido | Estado |
|---|---|
| Informe de la 9b-4: integrado en `main` en `392a9f2` | Hecho. El resultado de la CI ("en verde") lo informó el autor; en esta etapa no se verificó |
| `estado-implementacion.md`: 9a-3 ejecutada, pendiente de revisión de la muestra, medición de fidelidad | Hecho |
| `docs/traduccion-catalogo.md`: conteo final y nota sobre phi3 | Hecho, con un TODO sobre la fila manual |
| `evaluar_explicaciones.py` y sus pruebas | **Implementado; verificado solo con la API simulada.** No se ejecutó contra la API ni contra un modelo |

Los conteos de la 9a-3 (255, 257, 166 y 1; 679 filas, ninguna pendiente ni de phi3) se comprobaron con una consulta de solo lectura a `gymbro_db` (16/12/2026). Las cuotas de la muestra estratificada de 30 filas (10, 11, 8 y 1) salen de ejecutar `asignar_estratos` con esos conteos.

## El script

`python GymBro.IA/evaluacion/evaluar_explicaciones.py [--socios ID ...] [--limite N] [--salida CARPETA] [--timeout S]`, con `GYMBRO_API_URL` y `GYMBRO_API_TOKEN`.

- Informa total, cantidad y porcentaje con `fuente=modelo`, conteo por motivo (G1 a G5, `modelo_no_disponible`, `otros`), latencia media, mediana y máxima, y modelos.
- Guarda en `docs/pfc/evaluacion/resultados/` un JSON con fecha, resumen, ids y errores; sin textos ni nombres.
- Sale con código 1 y un mensaje si falta el token, no hay socios o prescripciones, o no obtiene ninguna explicación.

## Desvíos y limitaciones

1. **Datos `Sintetico`:** la API no expone el origen de los datos del socio, así que el script no puede comprobarlo. Usarlo solo sobre una base descartable queda a cargo de quien lo ejecuta.
2. **Modelo informado:** la API devuelve `modelo` solo con `fuente=modelo`. Si todo cae a la plantilla, la lista queda vacía; hay que anotar aparte el valor de `OLLAMA_MODELO_GENERACION`.
3. **Latencia:** se mide del lado del cliente, con API, GymBro.IA y modelo incluidos.
4. **Auditoría:** cada explicación pedida agrega una fila `EXPLICACION_RUTINA` en la base medida.
5. **`estado-implementacion.md`:** la medición pasó a la sección "Pendiente" (implementado, falta una acción externa). En "Especificado" quedó una fila que remite ahí.
6. **Fila manual de la 9a-3:** en `gymbro_db` todavía tenía el nombre "Escalador de montaña en suspensión", así que no se afirma que `2026-12-15_mountain_climber.sql` se haya aplicado. No se modificó la base. TODO en `docs/traduccion-catalogo.md`.
7. **Pruebas de `evaluacion/`:** `python -m unittest discover -s GymBro.IA` no las incluye (la carpeta no es un paquete), así que se ejecutan aparte.

## Pruebas

| Suite | Resultado | Evidencia |
|---|---|---|
| Python, `GymBro.IA` | 93 superadas, 0 fallidas | `etapa9b5-python-test.txt` |
| Python, `GymBro.IA/evaluacion` | 13 superadas, 0 fallidas (7 nuevas y 6 de `test_metricas.py`) | `etapa9b5-python-evaluacion-test.txt` |
| .NET unitarias (`GymBro.Tests`) | 449 superadas, 0 fallidas | `etapa9b5-dotnet-test.txt` |

No se ejecutaron las pruebas de integración, `ng test` ni `ng build`: no se tocó el código que cubren.

## Archivos

Nuevos: `GymBro.IA/evaluacion/evaluar_explicaciones.py`, `test_evaluar_explicaciones.py`, `docs/pfc/etapas/etapa-9b5-informe.md`, `docs/pfc/evidencia/etapa9b5-*.txt`.

Modificados: `docs/arquitectura/estado-implementacion.md`, `docs/pfc/etapas/etapa-9b4-informe.md`, `docs/traduccion-catalogo.md`.

## Pendiente

- Ejecutar `evaluar_explicaciones.py` con `OLLAMA_MODELO_GENERACION` configurado (PUNTO DE ESPERA 2).
- Confirmar la corrección de "Mountain Climber".
- Revisar la muestra estratificada y los términos Squat/Squatting y Lever.
