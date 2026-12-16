# Estado de implementación de GymBro

> Generado desde el código, las pruebas y la evidencia de la rama **`cierre-pfc`** (Etapa 14), integrada en `main` el 07/12/2026 y actualizado con las correcciones posteriores. Categorías: **Implementado y verificado** (código y pruebas o ejecución guardada), **Parcial**, **Especificado** (pedido, no implementado), **Pendiente** (implementado, falta una acción externa), **Desviación** (difiere del pedido, con motivo) y **Trabajo futuro**.

## Implementado y verificado

| Funcionalidad | Dónde | Verificación |
|---|---|---|
| Autenticación JWT, cuatro roles, invitaciones, vinculación | `AuthController`, `InvitacionService`, `VinculacionService` | `MatrizAutorizacionTests`, `VinculacionesPlataformaTests` |
| Aislamiento multigimnasio y Ley 25.326 (la plataforma no accede a datos de salud) | `GymBroDbContext`, `SocioAccessService` | `MatrizAutorizacionTests` |
| Rutina baseline y protocolo de piernas determinista con revisión humana opcional | `PrescripcionBaselineService`, `PrescripcionPiernasService`, `RevisionPrescripcionService` | `PlanificadorPiernasTests`, `ProtocoloPiernasIntegracionTests`, `RevisionDecisionTests` |
| Sesiones solo con rutina vigente; RIR; vínculo con la línea prescrita | `SesionEntrenamientoService` | `SesionEntrenamientoServiceTests`, `VinculoSesionLineaTests` |
| Indicadores de cumplimiento por ejercicio (Socio, Dueño y Personal Trainer) | `core/util/cumplimiento.ts` | `cumplimiento.spec.ts`, `sesion-detalle.spec.ts` (Etapas 8d y 8e) |
| Bienestar diario con FC de reposo | `BienestarService` | `BienestarTests` |
| Reglas de seguridad R-RIR-1, R-PROG-1, R-FC-1 y límites R-LIM | `ReglasSeguridadService`, `ValidadorPrescripcion` | `ReglasSeguridadIntegracionTests` |
| Catálogo global y propio, equipamiento | `EjercicioGimnasioService`, `EquipamientoService` | `CatalogoGimnasioTests`, `AdministracionCatalogoTests` |
| Búsqueda semántica con filtros duros y consulta por el cuerpo | `BuscadorSemanticoService`, `GymBro.IA/main.py` | `BusquedaSemanticaTests`, `test_main.py` (Etapa 9b-1) |
| Sugerencia de sustitutos verificada en código (con generador falso) | `SugerenciaSustitutosService`, `sustitutos.py` | `SugerenciaSustitutosTests`, `test_sustitutos.py` (Etapa 9b-2) |
| Explicación de la rutina (RF-16, Etapa 9b-4): hechos deterministas, plantilla siempre disponible, redacción opcional con el modelo local y guardas G1 a G5 en código; sin datos de salud hacia el modelo; el texto no se guarda (auditoría `EXPLICACION_RUTINA` sin texto). Verificada con un generador falso y Ollama reemplazado por un doble, incluida la integración contra PostgreSQL descartable: **no se probó con un modelo real** | `ExplicadorPrescripcion`, `ExplicacionPrescripcionService`, `GeneradorExplicacionesIa`, `PrescripcionesController` (`GET .../explicacion`), `GymBro.IA/explicaciones.py`, `explicacion-rutina.ts` | `ExplicadorPrescripcionTests`, `ExplicacionVerificarTests`, `ExplicacionServiceTests`, `test_explicaciones.py`, `ExplicacionIntegracionTests`, `explicacion-rutina.spec.ts`, `mi-rutina.spec.ts` (`etapa9b4-*`) |
| Asistencia con QR firmado (2 minutos) y manual, idempotente | `AsistenciaService`, `TokenAsistencia` | `AsistenciaCuotasTests` (Etapa 11) |
| Cuotas, pago manual y morosidad derivada; plataforma en solo lectura | `CuotaService`, `CuotaSocio` | `AsistenciaCuotasTests` |
| KPIs K1 a K4 | `KpisProgresion` | `KpisProgresionTests`; recuperación de parámetros en `GeneradorSinteticoTests` |
| Generador sintético reproducible con los servicios reales; eliminación acotada | `GeneradorSintetico`, `AlmacenSintetico` | `GeneradorSinteticoTests`, `etapa7e-corrida-60x12.txt`, `etapa7e-reproducibilidad.txt` |
| Esquema `analitica` y roles de solo lectura y de puntuación | `rol-analitica.sql` | `RolAnaliticaTests` |
| Modelo de abandono (separación temporal, línea base, regresión logística, bosque aleatorio, intervalos) y puntuación por lotes | `GymBro.Analytics` | `test_abandono.py`, ejecución real (`etapa10b1-ejecucion.txt`) |
| Aplicación de análisis y tableros | `GymBro.Analytics/app/principal.py`, `estadistica.py` | `test_estadistica.py`, `test_app.py`, `etapa12-aplicacion.txt` |
| Comprobación de salud `/salud` | `Program.cs` | `MatrizAutorizacionTests` |
| CI sintácticamente válida | `.github/workflows/ci.yml` | `etapa13-ci-validacion.txt` (no se ejecutó en GitHub) |
| Configuración del compose válida | `docker-compose.full.yml` | `etapa13-compose-config.txt` |

## Correcciones posteriores al cierre (07/12/2026, pruebas manuales)

| Corrección | Dónde | Verificación |
|---|---|---|
| Dos generaciones simultáneas (limitación L2 de la 7d) responden 409 con mensaje propio en lugar de 500 | `ManejadorExcepciones` | `ManejadorExcepcionesTests` |
| Auditoría de cuotas con el mismo formato que el resto (`GENERACION_CUOTAS`, `PAGO_CUOTA`) | `CuotaService` | `AsistenciaCuotasTests` |
| Observación de la rutina baseline sin texto libre del dataset en inglés ni sugerencia de dieta; orientación general traducida | `PrescripcionBaselineService.OrientacionEnEspanol` | `PrescripcionBaselineServiceTests` |
| Retiro de `ComparacionSeriesDto.Mensaje` (propuesta P-8e-1) | `SesionEntrenamientoService`, `sesion.models.ts` | `SesionEntrenamientoServiceTests`, `sesion-detalle.spec.ts` |
| Campos de sinergistas y estabilizadores en el formulario de ejercicio propio; perfil de inicio `GymBro.slnLaunch`; texto de revisión pendiente sin mencionar al entrenador; retiro de `WeatherForecastController` | Cliente y raíz de la solución | `ejercicio-form-dialog.spec.ts` (PR #1) |
| Etapa 9b-3: aplicar un sustituto como ajuste de la decisión `Editada` (opción 1 del 28/11/2026). El revisor elige "Usar este sustituto" y confirma con "Guardar cambios"; el servidor exige ejercicio visible para el gimnasio del socio, activo, con equipamiento declarado, que no esté ya en la rutina y que no agregue violaciones R-LIM; no se admite en el protocolo de piernas; la auditoría `REVISION_RUTINA` registra el cambio | `RevisionPrescripcionService`, `revisiones-pendientes.ts`, `sustitutos-panel.ts` | `AplicarSustitutoTests`, `revisiones-pendientes.spec.ts`, `sustitutos-panel.spec.ts` |
| Etapa 7c: armado y edición manual de rutinas por el Personal Trainer asignado, el Dueño y el propio Socio (`POST /api/Socio/{id}/prescripciones/manual`). Queda `Aprobada` por quien la arma, con su traza de revisión, origen `MANUAL` y `ExcluidaEstudio`; editar arma una rutina nueva a partir de otra (la anterior y sus sesiones no cambian). Rechaza valores imposibles, repetidos y ejercicios no disponibles o sin equipamiento; los límites R-LIM advierten y quedan registrados. La revisión muestra rol, tempo y carga sugerida del protocolo (limitación L1 de la 7d) | `RutinaManualService`, `rutina-editor-dialog.ts`, `rutinas-panel.ts`, `mi-rutina.ts` | `RutinaManualTests`, `rutina-editor-dialog.spec.ts` |
| Etapa 9a-3: traducción persistida del catálogo. Migración `Etapa9a3_TraduccionCatalogo` (`texto_original` jsonb, `traduccion_version`); lote reejecutable `traducir_catalogo.py` (diccionario determinista para músculos y modelo local con glosario para el texto libre, con guardas); zona en español en las pantallas del catálogo. Verificado con pruebas. Ejecutado sobre la base del autor (15/12/2026): 679 filas de origen Dataset, 0 pendientes. Cuatro procedimientos registrados en `traduccion_version`: groq:openai/gpt-oss-120b 255, groq:qwen/qwen3.8-27b 257, gemini:gemini-3.5-flash-lite 166, manual 1. Las 14 filas iniciales de phi3:latest se retradujeron con qwen | `GymBro.IA/traducir_catalogo.py`, `glosario_catalogo.json`, `catalogo-etiquetas.ts`, `docs/traduccion-catalogo.md` | `test_traducir_catalogo.py`, `MigracionTraduccionCatalogoTests`, `catalogo-etiquetas.spec.ts` |

## Parcial

| Funcionalidad | Qué falta | Referencia |
|---|---|---|
| Lectura del QR con la cámara | Solo con `BarcodeDetector`; no se probó en dispositivos reales | `etapa-11-informe.md` (DV-16) |
| Ids derivados de la semilla en el generador | Las filas que crean los servicios usan ids aleatorios; el resumen compara contenido | `etapa-7e-informe.md` (desvío 1) |
| Despliegue con contenedores | Las cuatro imágenes se construyen y la de la API pasó una prueba de humo; el sistema completo no se levantó con `docker compose up` ni se observó la CI en GitHub | `etapa13-docker-build.txt`, `etapa13-humo-api.txt` |

## Especificado, pero no implementado

| Funcionalidad | Motivo | Referencia |
|---|---|---|
| Medición de fidelidad de la explicación (`GymBro.IA/evaluacion/evaluar_explicaciones.py`) | Ya no corresponde a esta categoría: desde la 9b-5 está **Implementado, pendiente de ejecución (PUNTO DE ESPERA 2)**. Ver Pendiente | `etapa-9b5-informe.md` |

## Pendiente (acciones externas)

| Pendiente | Responsable |
|---|---|
| PUNTO DE ESPERA 1: etiquetar `docs/pfc/evaluacion/banco-consultas.csv` y ejecutar la evaluación (recall@k, MRR) | Autores y Personal Trainer |
| PUNTO DE ESPERA 2: prueba de hardware de Ollama, elección de `OLLAMA_MODELO_GENERACION`, medición de sustitutos y de la fidelidad de la explicación (RF-16) | Autor |
| Aplicar en `gymbro_db` las migraciones `Etapa11_AsistenciaYCuotas` y `Etapa10b1_PrediccionAbandono` | Desarrollador |
| Ejecutar `rol-analitica.sql` con contraseñas reales; configurar `Asistencia:ClaveQr` | Desarrollador |
| Ejecutar el generador sintético en la base de desarrollo del autor | Desarrollador |
| Revisar la muestra estratificada (`--muestra 30 --estratificar`) y los términos Squat/Squatting y Lever | Autor |
| Medición de fidelidad de la explicación: **Implementado, pendiente de ejecución (PUNTO DE ESPERA 2)**. Ejecutar `evaluar_explicaciones.py` sobre una base descartable con datos `Sintetico`; hasta entonces no hay cifras de un modelo real | Autor |

## Desviación

| Desviación | Motivo | Referencia |
|---|---|---|
| DV-19: el Dueño gestiona un solo gimnasio | `Usuario` tiene un único `GimnasioId` y el aislamiento multigimnasio se apoya en ese valor (claim `gimnasio_id` y filtros globales). Soportar varios gimnasios exige un gimnasio activo seleccionable o filtros por conjunto, con impacto en autorización y pruebas; el autor decidió el 09/12/2026 mantener un solo gimnasio. Se declara en los Capítulos 2 y 4 y pasa a trabajo futuro | Decisión del autor (09/12/2026); `Consolidacion 5` |
| DV-17: explicación al Socio por RAG (caso b); se limita la 9b-2 al caso (a). **Resuelta por la Etapa 9b-4 (RF-16)**: el Socio, su Personal Trainer y el Dueño pueden pedir "¿Por qué esta rutina?". La explicación **no** usa recuperación sobre documentos (RAG): el modelo local solo redacta hechos deterministas de la propia rutina y su salida se verifica en código; sin modelo, o si falla una guarda, se responde con una plantilla determinista | Aceptada por los Profesores Orientadores en la Consolidación 5 (25/11/2026); resuelta en `etapa-9b4-informe.md` | `Consolidacion 5`; `etapa-9b4-informe.md` |
| DV-14: aplicación de análisis sin SSO con el JWT | Fuera de alcance; usuario y contraseña de configuración | `etapa-12-informe.md` |
| DV-16: cámara solo con `BarcodeDetector`; código de 60 caracteres incómodo de tipear | Compatibilidad de navegadores; alternativa manual | `etapa-11-informe.md` |
| La plataforma ve nombre y apellido del socio en asistencia y cuotas | Regla 3 del pedido (todo lo que no sea dato de salud); proyección explícita sin datos de salud | `etapa-11-informe.md` (D-11-1) |
| Ejecuciones de analítica sobre base descartable y no sobre `gymbro_db` | Regla de no migrar bases no descartables | `etapa-10b1-informe.md` |
| Plantilla de variables del despliegue en `docker-compose.full.env.example` y no en `.env.example` | El archivo `.env.example` no se pudo leer por permisos del entorno, y no se modifica a ciegas | `etapa-13-informe.md` |

## Trabajo futuro

- Análisis dentro de cada socio (medidas repetidas o modelos mixtos) en la aplicación de análisis.
- Analítica con datos reales, tras una revisión legal y ética (consentimiento, Ley 25.326).
- Flujo de despliegue en Azure (no ejecutado; correspondencia en `docs/despliegue.md`).
- Dueño con varios gimnasios (DV-19): gimnasio activo seleccionable sobre una relación Dueño–gimnasios.
- Regenerar los embeddings sobre el catálogo traducido y repetir la evaluación de la 9b-1.
- Edición de líneas del protocolo de piernas por línea en la pantalla de revisión (la L1 de la 7d se resolvió en la 7c solo para mostrar rol, tempo y carga sugerida).
