# Traducción del catálogo al español (Etapa 9a-3)

## Qué hace

El catálogo que se cargó desde el dataset de Kaggle está en inglés. La Etapa 9a-3 lo traduce **una sola vez y lo guarda**,
sin traducir en cada consulta. Lo hace así por latencia, porque el resultado es reproducible y porque así se puede revisar.

| Campo | Mecanismo | Dónde queda |
|---|---|---|
| Nombre, preparación, ejecución | Modelo de lenguaje elegido con `--proveedor` (Ollama local, Groq o Gemini), temperatura 0, con el glosario de `GymBro.IA/glosario_catalogo.json` como restricción | Se reemplaza el texto visible |
| Músculo principal, sinergistas, estabilizadores | Diccionario determinista revisado a mano; si una parte no está en el diccionario, esa lista pasa al modelo | Se reemplaza el texto visible |
| Zona objetivo | Diccionario determinista en el cliente (`core/util/catalogo-etiquetas.ts`) | No se modifica en la base: la usan los alias de zona del baseline |
| Equipamiento | Nombre del tipo normalizado (Etapa 9a-2), que ya está en español | No se modifica en la base: lo usa el mapeo de equipamiento |

El texto original se conserva en `ejercicios.texto_original` (jsonb). La versión del glosario y el modelo quedan en
`ejercicios.traduccion_version`: con Ollama, `glosario-1.0/<modelo>` (por ejemplo `glosario-1.0/phi3:latest`); con una
API, `glosario-1.0/<proveedor>:<modelo>` (por ejemplo `glosario-1.0/groq:qwen/qwen3.8-27b`). Así la auditoría muestra
con qué proveedor y modelo se tradujo cada fila. Solo se procesan los ejercicios con
`origen = 'Dataset'` que todavía no tienen traducción. Los del proyecto y los propios del gimnasio ya se escriben en español.

Al traducir el **nombre**, el modelo recibe como contexto de referencia el músculo principal (ya traducido por el
diccionario, si está) y un extracto de unos 220 caracteres de la preparación y la ejecución originales. El pedido aclara
que ese contexto no se traduce ni se incluye, y que debe devolver solo el nombre, corto y sin punto final. Sin ese
contexto, un modelo chico como `phi3` confundía nombres cortos ("Glute Kickback" salía como "Patada de tríceps").
El glosario que se inyecta en el pedido sale solo de los términos del nombre, no del contexto.

Antes de validar, la salida se limpia: se quitan bloques de código, etiquetas iniciales ("Traducción:", "Traducción al
español:", "Nombre traducido:", "Here is the translation:", "Respuesta:"), muletillas ("Sure!", "¡Claro!"), líneas de
explicación ("Nota: ...", "Explanation: ..."), notas finales entre paréntesis y comillas; en el nombre, también el punto
final. Si después de limpiar quedan dos líneas de traducción, no se elige ninguna.

Una fila se guarda solo si todos sus campos pasan las guardas: salida no vacía, una línea, largo razonable, distinta del
original (salvo textos de una palabra o que ya estaban en español en el dataset, como "Posición inicial estándar de
estiramiento."), sin restos de etiquetas ni de la palabra "traducción", sin pares "original -> traducción" y, en el
nombre, como máximo 120 caracteres y max(10, 3 × palabras del original) palabras, sin punto ni dos puntos al final, y
sin dos puntos internos salvo que el original los tenga ("Close Grip Push-up: Incline on bar"). Si alguno falla, la
fila queda sin traducir y se informa como `[OMITIDO]`. Las dos excepciones salieron de los dos falsos rechazos de la
primera corrida real con Groq (09/12/2026); "ya está en español" se decide con una heurística de palabras funcionales,
y una salida idéntica a un original en inglés se sigue rechazando.

**Filas omitidas.** La línea `[OMITIDO]` indica el campo y la regla que lo rechazó (por ejemplo `preparacion: varias
lineas` o `nombre: igual al original`). Con `--diagnostico` se muestran además el original, la respuesta cruda del modelo
y la salida ya limpia, para distinguir un falso rechazo de una alucinación. Fuera de `--dry-run`, cada fila omitida se
agrega a `omitidos_traduccion.jsonl` (en la carpeta desde donde se ejecuta; no se versiona) y las corridas siguientes
la saltean, así no gasta cuota de la API en cada corrida. Para volver a intentarlas: `--reintentar-omitidos` (todas) o
`--ids <id> <id>` (algunas). Una fila omitida sigue con `traduccion_version` en NULL: nunca se guarda a medias.

## Proveedor del modelo (decisión del 09/12/2026)

### Por qué se dejó de usar Ollama local para el lote completo

En el equipo del autor (i7-1165G7, 16 GB de RAM, sin GPU dedicada) `phi3:latest` (~3,9 GB) deja unos 2,3 GB libres y el
sistema pagina en el disco (RAM al 89–97 %). Aun con `OLLAMA_KEEP_ALIVE=0` y `OLLAMA_NUM_PARALLEL=1`, el primer
ejercicio tardó unos 45 s y los siguientes dieron `TimeoutError` a los 180 s por intento; el proceso de Ollama llegó a
quedar trabado en `Stopping...` con la CPU al 100 %. Con esas cifras el catálogo no es viable en local. Ollama sigue
disponible (`--proveedor ollama`, opción por defecto) para equipos con más memoria o con GPU.

### Opción elegida: API compatible con OpenAI con plan gratuito (Groq por defecto, Gemini como alternativa)

El script llama a `/chat/completions` de Groq o de Gemini (AI Studio) desde la máquina del autor. Se descartó el flujo en
Google Colab con GPU T4 porque obliga a exportar los pendientes, levantar Ollama en una sesión que se corta y reimportar
un archivo de actualización: suma pasos manuales donde se puede perder la auditoría, mientras que con la API el script
conserva sin cambios la conexión a PostgreSQL, el glosario determinista, `texto_original`, el commit por fila y la
reanudación idempotente. Colab queda como alternativa si ninguna API gratuita alcanzara.

| Criterio | Groq (elegido) | Gemini (AI Studio) | Ollama local (CPU) |
|---|---|---|---|
| Límites gratuitos publicados | Sí, por modelo, en la documentación oficial | Solo visibles en AI Studio con la cuenta iniciada | Sin cuota; limita el hardware |
| Señal ante el límite | 429 con cabecera `retry-after` | 429 con `retryDelay` en el cuerpo | — |
| Uso del contenido enviado | La documentación dice que por defecto no retiene los datos de inferencia (salvo registros de abuso hasta 30 días) | El plan gratuito declara "Content used to improve our products" | Queda en el equipo |
| Integración | Misma API para ambos proveedores (`TraductorApi`); solo cambian la URL, la clave y el modelo | Ídem | `TraductorOllama` |

Límites del plan gratuito de Groq consultados el 09/12/2026 en
[console.groq.com/docs/rate-limits](https://console.groq.com/docs/rate-limits) (pueden cambiar; la consola de cada cuenta
muestra los vigentes en *Settings → Limits*): `qwen/qwen3.8-27b`, `openai/gpt-oss-120b` y `openai/gpt-oss-20b`, cada
uno con 30 pedidos/min, 1.000 pedidos/día, 8.000 tokens/min y 200.000 tokens/día. El modelo por defecto es
`qwen/qwen3.8-27b` con `reasoning_effort: none`, que según la documentación de Groq no usa tokens de razonamiento
(GPT-OSS no permite apagarlo; su mínimo es `low`, que gasta tokens de la cuota).

**Datos enviados:** solo nombres, preparación y ejecución de ejercicios de un dataset público de Kaggle. No se envían
datos de socios ni ningún dato personal, así que el uso del contenido por el proveedor no plantea un problema de
privacidad; igual queda registrado aquí.

**Cuánto tarda (estimación, no medición):** con el pedido actual (una llamada por campo de texto, con el glosario), el
catálogo del dataset (hasta 597 ejercicios, las filas de `gym_exercise_dataset.csv`) requiere unas 1.800 llamadas y del orden de 450.000 tokens. El
cuello de botella son los 200.000 tokens/día de un modelo, así que con Groq el lote completo lleva **unos 2 a 3 días**,
con corridas de unos 30 a 40 minutos por día hasta agotar la cuota. Cuando la cuota se agota, el script se detiene solo
(ver más abajo) y al día siguiente retoma lo que falta. No conviene repartir el catálogo entre varios modelos para
terminar antes: cada fila quedaría traducida por un modelo distinto y la revisión por muestreo dejaría de describir
un único procedimiento.

**Parámetros por proveedor:**

| | Groq | Gemini |
|---|---|---|
| Clave | `GROQ_API_KEY` | `GEMINI_API_KEY` |
| Modelo por defecto | `qwen/qwen3.8-27b` | `gemini-2.5-flash` |
| `reasoning_effort` (auto) | `none` en Qwen 3, `low` en GPT-OSS | `none` en Gemini 2.5 |
| Semilla | 42 | No se manda: la documentación de compatibilidad no la menciona |
| Pausa mínima entre llamadas | 2 s (30 pedidos/min) | 4 s |
| Tiempo máximo por llamada | 60 s | 60 s |

Temperatura 0 en todos los casos. Una API remota no garantiza resultados idénticos entre corridas aunque se fije la
semilla; la reproducibilidad del procedimiento se apoya en `texto_original`, la versión guardada y la revisión por
muestreo, no en volver a obtener el mismo texto.

### Impacto en el informe

- **Caps. 3 y 4:** el cambio de Ollama local a una API externa con plan gratuito, el modelo realmente usado (el que
  quede en `traduccion_version`) y el motivo (diagnóstico de memoria y tiempos en CPU) deben reflejarse en el Capítulo 3
  (herramientas) y en el Capítulo 4 (resultados y desvíos). Ollama sigue siendo el proveedor del microservicio de IA
  (`main.py`, `sustitutos.py`); este cambio solo afecta al lote de traducción.
- **Revisión humana:** la muestra de 30 ejercicios revisados a mano (`--muestra 30`) sigue siendo necesaria con
  cualquier proveedor. Es la única evidencia de calidad de la traducción.

### Robustez ante cortes, equipos lentos y límites de la API

En una CPU con `phi3:latest`, cada ejercicio tarda unos 40 a 50 segundos y algunas llamadas superaron los 300 segundos.

- **Commit incremental:** cada fila guardada se confirma en la base enseguida (`--commit-cada 1`). Con `--commit-cada N`
  se confirma cada N filas y el resto al final. Un corte (error, Ctrl+C, apagado) solo puede perder las filas sin
  confirmar, que se vuelven a traducir en la próxima ejecución.
- **Reintentos:** ante `TimeoutError`, `URLError` (servicio caído o conexión cortada) o `HTTPError` 5xx o 408, cada
  llamada se reintenta hasta `--reintentos` veces, con una espera que crece (`--espera`, por defecto 5 s, luego 10 s).
  Un HTTP 4xx distinto (por ejemplo, 404 porque el modelo no está instalado o 400 por un parámetro no aceptado) no se
  reintenta.
- **Límite de la API (429):** se espera lo que indica el proveedor (`retry-after` en Groq, `retryDelay` en Gemini; si no
  dice nada, una espera exponencial) y se repite el mismo pedido sin gastar reintentos. Si pide esperar más de
  `--max-espera-429` segundos (por defecto 90), o hubo 8 esperas seguidas, se interpreta como cuota diaria agotada: el
  lote informa `[DETENIDO]`, confirma lo pendiente y termina con **código 3**. Volver a ejecutar al día siguiente retoma
  lo que falta. Lo mismo ocurre si la clave es rechazada (401/403); el mensaje nunca muestra la clave.
- **Pausa entre llamadas:** `--pausa` fija un mínimo de segundos entre pedidos para no chocar con el límite por minuto.
- **Fila con error:** si una fila falla después de los reintentos, o el modelo devuelve una respuesta inesperada, se informa
  como `[ERROR]` y el lote sigue con la próxima. Esa fila no llega a ejecutar SQL, así que la transacción queda sana.
  Tras `--max-errores-seguidos` filas seguidas con error (por defecto 3) el lote se detiene, confirma lo pendiente y
  termina con código 2. Ante un error de base de datos u otro inesperado, se hace `rollback` de lo no confirmado y se
  muestra el error.

## Revisión por muestreo y correcciones (10/12/2026)

En la muestra de 30 filas (`--muestra 30`), 16 necesitaron corrección y 14 quedaron como estaban. Las correcciones manuales
están en `GymBro.IA/correcciones/2026-12-10_revision_muestra_30.sql` (cada `UPDATE` dice qué fila cambia y por qué; no
modifica `texto_original` ni `traduccion_version`). Las 2 filas de `phi3:latest` de la muestra tenían errores de sentido
(la ejecución de "Front Raise: One Arm" habla de la pierna y deja "stirrup" sin traducir); se retraducen junto con las
otras filas de phi3 (bloque C del mismo archivo, que primero restaura el texto original). Actualización (15/12/2026): las
14 filas iniciales de `phi3:latest` se retradujeron con `qwen/qwen3.8-27b`; no quedan filas de phi3.

Patrones que el script ahora trata, para que no se repitan en lo que falta traducir:

| Patrón visto en la muestra | Tratamiento |
|---|---|
| Nombre con minúscula inicial ("curl martillo") | Corrección: mayúscula inicial |
| Marca "New!" del dataset copiada al nombre ("Dominada a un brazo New") | Corrección: se quita, solo si el original tiene "New!" |
| Prefijo repetido ("Sentadilla: Sentadilla frontal") | Corrección: queda "Sentadilla frontal" |
| "Baje la sentadilla", "Flexione la sentadilla" ("Squat down") | Corrección: "Baje en sentadilla" |
| Artículo masculino con sustantivo femenino ("Tire del polea") | Corrección: "de la polea", "a la", "la" |
| Palabra repetida en el nombre que el original no repite ("Aperturas: sentado aperturas") | Rechazo |
| Equipamiento en inglés en la preparación o la ejecución ("pie de stirrup") | Rechazo |
| Dos sustantivos de equipamiento pegados ("almohadilla del rodillo máquina") | Rechazo |
| La traducción menciona la pierna y el original no (phi3 en "Front Raise: One Arm") | Rechazo |

Las correcciones son reemplazos deterministas con un único resultado posible: como la temperatura es 0, el modelo
repetiría el mismo error y rechazar la fila la dejaría sin traducir. Lo que no tiene una corrección única se rechaza y
queda en `omitidos_traduccion.jsonl` para revisarlo con `--diagnostico`. Aplicadas sobre la muestra, las reglas nuevas
no rechazan ninguna de las 14 filas correctas. No detectan el nombre desordenado "de pie Extensión de cadera: Inclinado"
ni la ejecución sin sentido de "Seated Leg Raise" (phi3): esos errores solo los encuentra la revisión humana.

## Cómo ejecutarlo

1. Aplicar la migración `Etapa9a3_TraduccionCatalogo` (la API lo hace al iniciar, o con `dotnet ef database update`).
2. Con Groq (recomendado en equipos sin GPU), desde `GymBro.IA` en PowerShell. La clave se crea en
   [console.groq.com/keys](https://console.groq.com/keys) y **no se guarda en el repositorio**:

   ```powershell
   $env:POSTGRES_PASSWORD = "<contraseña>"; $env:GROQ_API_KEY = "<clave>"
   python traducir_catalogo.py --proveedor groq --dry-run --limite 3   # prueba sin guardar (sí consume cuota)
   python traducir_catalogo.py --proveedor groq --limite 5            # 5 ejercicios reales
   python traducir_catalogo.py --proveedor groq                       # el resto; repetir cada día hasta terminar
   ```

   Con Gemini: `$env:GEMINI_API_KEY = "<clave>"` (de [aistudio.google.com/apikey](https://aistudio.google.com/apikey)) y
   `--proveedor gemini`. Con Ollama local: `$env:OLLAMA_MODELO_TRADUCCION = "<modelo>"` y sin `--proveedor`.
   Se puede cortar y volver a ejecutar: retoma lo que falta. **Todo el catálogo debería traducirse con el mismo
   proveedor y modelo** (ver arriba).

   | Opción | Por defecto | Para qué |
   |---|---|---|
   | `--proveedor` | `ollama` | `ollama`, `groq` o `gemini` |
   | `--modelo M` | ver tabla de proveedores | Modelo a usar (con Ollama, también `OLLAMA_MODELO_TRADUCCION`) |
   | `--esfuerzo-razonamiento` | `auto` | `reasoning_effort` para las API; `omitir` no lo manda |
   | `--dry-run` | no | Traduce y muestra, sin guardar ni confirmar nada (con una API, igual consume cuota) |
   | `--limite N` | 1000 | Cantidad máxima de ejercicios pendientes a procesar |
   | `--muestra N` | — | Exporta la muestra para revisión y termina (no llama al modelo) |
   | `--estratificar` | no | Con `--muestra`, toma filas de cada `traduccion_version` (mínimo por versión y el resto proporcional) |
   | `--minimo-estrato N` | 3 | Con `--estratificar`, filas mínimas por versión (o todas si tiene menos) |
   | `--commit-cada N` | 1 | Confirma en la base cada N filas guardadas |
   | `--reintentos N` | 2 | Reintentos por llamada ante tiempo agotado o error de red/HTTP 5xx |
   | `--espera S` | 5 | Segundos antes del primer reintento (crece en cada intento) |
   | `--timeout S` | 300 (Ollama) / 60 (API) | Tiempo máximo por llamada |
   | `--pausa S` | 0 / 2 (Groq) / 4 (Gemini) | Mínimo de segundos entre llamadas |
   | `--max-espera-429 S` | 90 | Si un 429 pide esperar más, el lote se detiene (cuota diaria) |
   | `--max-errores-seguidos N` | 3 | Detiene el lote tras N filas seguidas con error; 0 = sin tope |
   | `--diagnostico` | no | En las filas omitidas, muestra original, respuesta cruda y salida limpia |
   | `--ids ID ...` | — | Procesa solo esos ejercicios (si siguen pendientes) |
   | `--reintentar-omitidos` | no | Incluye las filas registradas en `omitidos_traduccion.jsonl` |

   Códigos de salida: 0 terminó; 2 se detuvo por errores seguidos; 3 se detuvo por cuota agotada o clave rechazada.
   `TRADUCCION_API_URL` permite apuntar a otra URL compatible (las pruebas usan un servidor local simulado).
3. **Revisión por muestreo:** `python traducir_catalogo.py --muestra 30` genera `muestra_traduccion.csv` con el original
   y la traducción de 30 ejercicios elegidos al azar con semilla fija. Una persona marca cada fila como correcta o no.

   Como el catálogo terminó traducido con varias versiones (dos modelos de Groq, Gemini y una fila manual), la
   muestra para el informe se toma con `--muestra 30 --estratificar`: cada versión aporta un mínimo de 3 filas (o todas
   si tiene menos) y el resto de la cuota se reparte en proporción al tamaño de cada versión, por mayor resto. Con el
   conteo final del 15/12/2026 (679 filas: `groq:openai/gpt-oss-120b` 255, `groq:qwen/qwen3.8-27b` 257,
   `gemini:gemini-3.5-flash-lite` 166 y `manual` 1) salen 10, 11, 8 y 1. El script imprime cuántas filas de cada
   versión salieron en la muestra y cuántas tiene cada una en el catálogo; el porcentaje correcto conviene informarlo
   por versión, aclarando que las versiones chicas están sobrerrepresentadas respecto de su peso en el catálogo.
   El informe debe describir el resultado como "traducción automática revisada por muestreo", con el tamaño de la muestra
   y el porcentaje correcto que se obtenga.

   La fila `manual` es "Mountain Climber". La corrección de su nombre está en
   `GymBro.IA/correcciones/2026-12-15_mountain_climber.sql` (pasa de "Escalador de montaña en suspensión" a
   "Escaladores").

   TODO (Miguel): confirmar si se aplicó y con qué texto. En una consulta de solo lectura a `gymbro_db` durante la etapa
   9b-5, la fila todavía tenía el nombre "Escalador de montaña en suspensión".

## Límites

- Ejecutado sobre la base del autor (15/12/2026): 679 filas de origen Dataset, 0 pendientes. Las pruebas automáticas de
  Groq y Gemini usan un servidor simulado. Falta la revisión de la muestra estratificada.
- Las cifras de tiempo y tokens del lote con Groq son una estimación hecha sobre los textos del CSV, no una medición.
- La versión guardada (`glosario-1.0/<modelo>`) no distingue el pedido al modelo: las filas que ya se hayan guardado
  antes del contexto para el nombre no se vuelven a traducir solas. Si hay nombres mal traducidos, se pueden revertir
  con su `texto_original` y poner `traduccion_version` en NULL para que el lote los retome.
- Los embeddings no se regeneran: siguen calculados sobre el texto en inglés. Regenerarlos en español (poner `embedding` en
  NULL y ejecutar `generador_embeddings.py`) cambiaría los resultados de la evaluación de recuperación de la 9b-1, así que
  queda como decisión del autor.
- `traducir_dataset.py` y `gymbro_datasets/gym_exercise_dataset.csv` (traducción con Google de una prueba anterior) no se
  usan: el seeder espera los encabezados en inglés del dataset original.
