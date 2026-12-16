# Etapa 9b-4 (RF-16) — Explicación de la rutina con el modelo local

Integrado en main en el commit `392a9f2` (16/12/2026), con CI en verde. La evidencia se tomó sobre el árbol de trabajo, antes del commit, partiendo de `d09beea`. Evidencia: `docs/pfc/evidencia/etapa9b4-*.txt`. Sin migración. Cierra la **DV-17**.

> **Fuente de la DV-17.** La desviación viene de *Consolidación 5 — Cierre de alcance y nuevas desviaciones (25/11/2026)*. Su texto es: "Explicación al Socio por RAG (caso b): se limita la 9b-2 al caso (a)". Los Profesores Orientadores la aceptaron. Antes de esta etapa no figuraba en `docs/`; se agregó en `docs/arquitectura/estado-implementacion.md`, marcada como resuelta por la 9b-4. La 9b-4 resuelve la necesidad de explicar la rutina, pero **no con RAG**: el modelo solo redacta hechos de la propia rutina (ver Limitaciones).

> **PUNTO DE ESPERA 2.** La medición de fidelidad con un modelo real queda pendiente de la prueba de hardware y de la elección de `OLLAMA_MODELO_GENERACION`. **Ningún modelo real se probó en esta etapa**: toda la verificación usa un redactor falso y Ollama reemplazado por un doble.

## Qué se hizo

La IA no decide nada. El motor ya generó la rutina; esta etapa solo la explica a partir de **hechos deterministas** (función pura), con una **plantilla de frases fijas** siempre disponible y una **redacción opcional** del modelo local que se acepta únicamente si pasa cinco guardas en código.

| Pedido | Estado | Dónde |
|---|---|---|
| Hechos deterministas y plantilla (función pura) | Implementado y verificado | `GymBro.Domain/Rules/ExplicadorPrescripcion.cs` |
| `IGeneradorExplicaciones`, servicio con acceso, hechos, llamada, guardas G1 a G5, plantilla de respaldo y auditoría; DTO | Implementado y verificado (con redactor falso) | `GymBro.Application/Services/ExplicacionPrescripcionService.cs`, `DTOs/ExplicacionDtos.cs` |
| Cliente HTTP al servicio de IA, con el tiempo máximo de los sustitutos | Implementado; el HTTP real no se ejercitó (se reemplaza en las pruebas) | `GymBro.Infrastructure/ExternalServices/GeneradorExplicacionesIa.cs` |
| Registro en DI y `Explicacion:TerminosProhibidos` sin secretos | Implementado | `GymBro.Api/Program.cs`, `appsettings.json` |
| `GET /api/Socio/{socioId}/prescripciones/{prescripcionId}/explicacion` | Implementado y verificado con dobles y contra PostgreSQL descartable | `PrescripcionesController` |
| `POST /explicar-prescripcion` en GymBro.IA (503 sin `OLLAMA_MODELO_GENERACION`, `format="json"`, temperatura 0) | Implementado y verificado con Ollama falso | `GymBro.IA/explicaciones.py`, `main.py` |
| Botón "¿Por qué esta rutina?" en Mi rutina y panel de solo lectura en la revisión | Implementado y verificado (pruebas de componente) | `features/rutinas/explicacion-rutina.ts`, `mi-rutina.ts`, `revisiones-pendientes.ts` |
| Auditoría `EXPLICACION_RUTINA` sin texto | Implementado y verificado | `ExplicacionPrescripcionService` |
| Script de medición de fidelidad (especificación 1.6) | No se hizo en esta etapa. Implementado en la 9b-5; pendiente de ejecución (PUNTO DE ESPERA 2) | `GymBro.IA/evaluacion/evaluar_explicaciones.py` |

### Comportamiento

- **Acceso.** `ISocioAccessService.AsegurarAccesoAsync(socioId)` primero: el Administrador de la Plataforma recibe 403 (RNF-01, también por los roles del controlador) y un socio no visible, 404. Si la prescripción no existe o no es de ese socio, 404; entonces no se llama al modelo ni se audita.
- **Hechos.** Origen, estado, objetivo y nivel (de `Socio.Objetivo` y `Socio.Nivel`), cantidad de ejercicios y series, zonas omitidas, uso del filtro de equipamiento y, por línea, ejercicio, zona, músculo, equipamiento, series, rango y unidad, RIR, descanso **en segundos**, rol, grupo, tempo, carga sugerida, origen de la dosis y resumen del motivo de selección.
- **Origen de la dosis (cuatro valores aprobados).** Tabla de dosificación del catálogo; dosis por defecto (se deduce de las Observaciones de la línea); configuración del protocolo de piernas; indicación de quien armó la rutina (manual).
- **Sin datos de salud.** No se copian al resultado las Observaciones de la prescripción (el baseline guarda ahí IMC, hipertensión y diabetes) ni el `EntradaSnapshot` (limitaciones articulares y FC de reposo). De las Observaciones solo se leen las zonas omitidas y el uso del filtro de equipamiento. Las exclusiones por limitación se dicen de forma genérica: "se excluyeron ejercicios por una limitación registrada". El esquema de GymBro.IA descarta además cualquier campo desconocido.
- **Guardas** (`ExplicacionPrescripcionService.Verificar`, estática). Si una falla se descarta **toda** la respuesta del modelo y se devuelve la plantilla; nunca se mezclan textos.
  - G1: JSON con la forma pedida; los `lineaId` son exactamente los de la rutina (sin faltantes, sobrantes ni repetidos); ningún texto vacío.
  - G2: cada número del texto de una línea está entre los números de los hechos de esa línea; el texto general, entre los de los hechos generales. Los dígitos del identificador de la línea no cuentan. Se aceptan decimales con coma o con punto.
  - G3: ningún nombre del catálogo ajeno a la rutina (palabras completas, sin distinguir mayúsculas ni tildes).
  - G4: ningún término de `Explicacion:TerminosProhibidos`, buscado al comienzo de una palabra (así "cura" no salta con "procura", pero sí con "curar").
  - G5: línea de 300 caracteres como máximo y texto general de 600.
- **Fuente y motivo.** `fuente` es `modelo` o `plantilla`; con `plantilla`, `motivoPlantilla` es `G1` a `G5` o `modelo_no_disponible` (servicio de IA sin modelo, Ollama caído o error de comunicación).
- **Auditoría.** `EXPLICACION_RUTINA` con fuente, motivo, modelo, cantidad de líneas y latencia. Sin el texto. Las guardas fallidas van además al registro de eventos (sin datos de salud).

## Decisiones y desvíos respecto de la especificación

1. **DV-17 no existía en `docs/`.** Se agregó con el texto de la Consolidación 5 (fuente indicada arriba), marcada como resuelta por la 9b-4.
2. **Objetivo y nivel salen de `Socio`.** Nunca se analiza ni se copia el texto de las Observaciones o del snapshot hacia el modelo (decisión del autor).
3. **Revisión: solo el estado.** Se informa "aprobada", "aprobada con ajustes del revisor" o "pendiente de revisión", sin quién revisó (decisión del autor). No se cargan las revisiones.
4. **G3, regla aprobada.** Palabra completa, sin distinguir mayúsculas, ignorando los nombres contenidos en el nombre de un ejercicio de la rutina. Además, y según la propuesta presentada, se ignoran los nombres de una sola palabra. No se ignoran los nombres que *contienen* un nombre de la rutina (esa parte de la propuesta inicial se descartó por dejar pasar variantes ajenas). Los candidatos son los ejercicios visibles para quien llama (filtro de tenant) cuya zona es una de las zonas de la rutina; para eso se agregó `IEjercicioRepository.GetNombresPorZonasAsync`.
5. **Registro en DI en `GymBro.Api/Program.cs`**, no en Infrastructure: es donde ya están registrados `GeneradorSustitutosIa` y el resto.
6. **Python con `unittest`, no `pytest`.** El proyecto no usa `pytest` (D-10b1-7, sin dependencias nuevas) y no está instalado en el entorno virtual.
7. **`OrigenGeneracion` real del protocolo.** Es `PROTOCOLO_PIERNAS_DETERMINISTA`, no "PIERNAS" como decía la especificación; los otros dos son `BASELINE_DETERMINISTA` y `MANUAL`.
8. **Versión de .NET.** El prompt decía .NET 9; los proyectos son `net10.0`. Sin efecto.
9. **Reducción de volumen por alerta: no se informa** (decisión del autor, 16/12/2026). La primera versión incluía el hecho `reduccionPorAlerta`; se quitó porque revela que existe una alerta de seguridad. La explicación muestra las series ya reducidas, sin decir por qué.

## Limitaciones

- **Fidelidad no medida.** No hay cifras de cuántas respuestas de un modelo real pasan las guardas, ni de su latencia. La calidad de la redacción no está evaluada. La medición queda pendiente del PUNTO DE ESPERA 2; hasta entonces el Cap. 4 informa solo la verificación con un modelo falso.
- **Integración con redactor falso.** `ExplicacionIntegracionTests` (10 pruebas) se ejecutó contra PostgreSQL + pgvector descartable (Testcontainers) con el redactor reemplazado por un doble: cubre 403, 404, aislamiento entre gimnasios, la consulta real de nombres por zona, la auditoría y que la rutina no cambia. No ejercita el HTTP real hacia GymBro.IA ni a Ollama.
- **G2 y las unidades.** El prompt exige el descanso en segundos y los hechos lo dan así; si el modelo lo escribe en minutos ("1,5 minutos"), el número no está en los hechos y la respuesta se descarta (cae a la plantilla). También se descarta cualquier número que el modelo calcule por su cuenta, aunque sea correcto.
- **G3.** Un ejercicio ajeno de **una sola palabra** (por ejemplo, "Dominadas") no se detecta. Tampoco uno que no esté en el catálogo visible de esas zonas.
- **Texto de las Observaciones.** Las zonas omitidas y el uso del filtro de equipamiento se leen del texto que arman `PrescripcionBaselineService` y `PrescripcionPiernasService`. Si cambia ese formato, los hechos se vuelven incompletos. Una prueba (`Los_hechos_de_la_explicacion_leen_el_formato_real_de_las_observaciones_del_baseline`) usa la salida real del baseline para detectarlo; el protocolo de piernas se prueba con un texto copiado de su formato.
- **Idioma de los valores.** La zona se muestra en español con un diccionario (el mismo criterio que el cliente); el equipamiento se envía como está guardado, que puede estar en inglés.
- **Sin RAG.** El modelo no consulta documentos ni el catálogo: no puede justificar con bibliografía. Eso corresponde a lo que la DV-17 dejó fuera.
- **Dato de salud implícito.** Decir que se excluyeron ejercicios por "una limitación registrada" revela que existe una, aunque no cuál ni de qué nivel. Lo pide la especificación; lo ven el propio socio y quienes ya tienen acceso a sus datos.
- **Sin persistencia.** El texto se genera en cada consulta; el modelo puede redactar distinto en dos consultas (la temperatura 0 reduce, pero no garantiza, que sea igual).

## Pruebas

Sobre el árbol de trabajo (`etapa9b4-*.txt`; el commit indicado es el de partida, `d09beea`):

| Verificación | Resultado |
|---|---|
| `dotnet build GymBro.slnx --artifacts-path .tmp-artifacts` | 0 errores, 5 advertencias de `npm audit` del proyecto del cliente, ajenas a esta etapa. En la corrida del 16/12 figuran como críticas las de `vite` y `@angular/build` (servidor de desarrollo); las dependencias no se modificaron |
| Pruebas unitarias (`GymBro.Tests`) | 449 superadas, 0 fallidas; 64 son de esta etapa (hechos y plantilla, guardas, servicio con dobles y una prueba de regresión del formato real del baseline) |
| Pruebas de integración (`GymBro.Tests.Integration`, Testcontainers) | 624 superadas, 0 fallidas; 10 son de esta etapa (`etapa9b4-dotnet-test-integracion.txt`) |
| Pruebas de Python (`unittest`, GymBro.IA) | 93 superadas, 0 fallidas; 8 son de esta etapa |
| Pruebas del cliente (`ng test`) | 272 superadas en 42 archivos; 8 son de esta etapa (5 del panel y 3 de Mi rutina) |
| `ng build` | correcto |

Para ejecutar solo las unitarias sin tocar la API en ejecución: `dotnet test GymBro.Tests/GymBro.Tests.csproj --artifacts-path .tmp-artifacts`.

## Archivos

Modificados: `GymBro.Api/Controllers/PrescripcionesController.cs`, `GymBro.Api/Program.cs`, `GymBro.Api/appsettings.json`, `GymBro.Domain/Repositories/IEjercicioRepository.cs`, `GymBro.Infrastructure/Repositories/EjercicioRepository.cs`, `GymBro.IA/main.py`, `GymBro.Tests/PrescripcionBaselineServiceTests.cs`, `GymBro.Tests/SesionEntrenamientoServiceTests.cs`, `GymBro.Web/src/app/core/api/prescripciones.api.ts`, `core/models/acceso.models.ts`, `features/mi/mi-rutina.ts`, `features/revisiones/revisiones-pendientes.ts`, `docs/arquitectura/estado-implementacion.md`, `requisitos.md`, `casos-de-uso.md`.

Nuevos: `GymBro.Domain/Rules/ExplicadorPrescripcion.cs`, `GymBro.Application/DTOs/ExplicacionDtos.cs`, `GymBro.Application/Services/ExplicacionPrescripcionService.cs`, `GymBro.Infrastructure/ExternalServices/GeneradorExplicacionesIa.cs`, `GymBro.IA/explicaciones.py`, `GymBro.IA/test_explicaciones.py`, `GymBro.Tests/ExplicadorPrescripcionTests.cs`, `ExplicacionVerificarTests.cs`, `ExplicacionServiceTests.cs`, `GymBro.Tests.Integration/ExplicacionIntegracionTests.cs`, `GymBro.Web/src/app/features/rutinas/explicacion-rutina.ts` y `.spec.ts`, `features/mi/mi-rutina.spec.ts`, `docs/pfc/etapas/etapa-9b4-informe.md`, `docs/pfc/evidencia/etapa9b4-*.txt`.

## Pendientes

- **PUNTO DE ESPERA 2:** elegir y configurar `OLLAMA_MODELO_GENERACION` y medir la fidelidad con un modelo real.
- Ejecutar `GymBro.IA/evaluacion/evaluar_explicaciones.py` (especificación 1.6, implementado en la 9b-5) tras el PUNTO DE ESPERA 2.