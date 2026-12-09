# Traducción del catálogo al español (Etapa 9a-3)

## Qué hace

El catálogo que se cargó desde el dataset de Kaggle está en inglés. La Etapa 9a-3 lo traduce **una sola vez y lo guarda**,
sin traducir en cada consulta. Lo hace así por latencia, porque el resultado es reproducible y porque así se puede revisar.

| Campo | Mecanismo | Dónde queda |
|---|---|---|
| Nombre, preparación, ejecución | Modelo local de Ollama, temperatura 0, semilla 42, con el glosario de `GymBro.IA/glosario_catalogo.json` como restricción | Se reemplaza el texto visible |
| Músculo principal, sinergistas, estabilizadores | Diccionario determinista revisado a mano; si una parte no está en el diccionario, esa lista pasa al modelo | Se reemplaza el texto visible |
| Zona objetivo | Diccionario determinista en el cliente (`core/util/catalogo-etiquetas.ts`) | No se modifica en la base: la usan los alias de zona del baseline |
| Equipamiento | Nombre del tipo normalizado (Etapa 9a-2), que ya está en español | No se modifica en la base: lo usa el mapeo de equipamiento |

El texto original se conserva en `ejercicios.texto_original` (jsonb). La versión del glosario y el modelo quedan en
`ejercicios.traduccion_version`, por ejemplo `glosario-1.0/qwen2.5:7b`. Solo se procesan los ejercicios con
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
original (salvo textos de una palabra), sin restos de etiquetas ni de la palabra "traducción", sin pares
"original -> traducción" y, en el nombre, como máximo 120 caracteres y max(10, 3 × palabras del original) palabras, sin
punto final ni dos puntos. Si alguno falla, la fila queda sin traducir y se informa como `[OMITIDO]`.

### Robustez ante cortes y equipos lentos

En una CPU con `phi3:latest`, cada ejercicio tarda unos 40 a 50 segundos y algunas llamadas superaron los 300 segundos.

- **Commit incremental:** cada fila guardada se confirma en la base enseguida (`--commit-cada 1`). Con `--commit-cada N`
  se confirma cada N filas y el resto al final. Un corte (error, Ctrl+C, apagado) solo puede perder las filas sin
  confirmar, que se vuelven a traducir en la próxima ejecución.
- **Reintentos:** ante `TimeoutError`, `URLError` (Ollama caído o conexión cortada) o `HTTPError` 5xx, 408 o 429, cada
  llamada se reintenta hasta `--reintentos` veces, con una espera que crece (`--espera`, por defecto 5 s, luego 10 s).
  Un HTTP 4xx distinto (por ejemplo, 404 porque el modelo no está instalado) no se reintenta.
- **Fila con error:** si una fila falla después de los reintentos, o Ollama devuelve una respuesta inesperada, se informa
  como `[ERROR]` y el lote sigue con la próxima. Esa fila no llega a ejecutar SQL, así que la transacción queda sana.
  Tras `--max-errores-seguidos` filas seguidas con error (por defecto 3) el lote se detiene, confirma lo pendiente y
  termina con código 2. Ante un error de base de datos u otro inesperado, se hace `rollback` de lo no confirmado y se
  muestra el error.

## Cómo ejecutarlo

1. Aplicar la migración `Etapa9a3_TraduccionCatalogo` (la API lo hace al iniciar, o con `dotnet ef database update`).
2. Con Ollama en marcha y un modelo de generación instalado, desde `GymBro.IA`:

   ```powershell
   $env:POSTGRES_PASSWORD = "<contraseña>"; $env:OLLAMA_MODELO_TRADUCCION = "<modelo>"
   python traducir_catalogo.py --dry-run --limite 10   # prueba sin guardar
   python traducir_catalogo.py                          # traduce y guarda
   ```

   Se puede cortar y volver a ejecutar: retoma lo que falta.

   | Opción | Por defecto | Para qué |
   |---|---|---|
   | `--dry-run` | no | Traduce y muestra, sin guardar ni confirmar nada |
   | `--limite N` | 1000 | Cantidad máxima de ejercicios pendientes a procesar |
   | `--muestra N` | — | Exporta la muestra para revisión y termina (no llama al modelo) |
   | `--commit-cada N` | 1 | Confirma en la base cada N filas guardadas |
   | `--reintentos N` | 2 | Reintentos por llamada a Ollama ante tiempo agotado o error de red/HTTP |
   | `--espera S` | 5 | Segundos antes del primer reintento (crece en cada intento) |
   | `--timeout S` | 300 | Tiempo máximo por llamada a Ollama |
   | `--max-errores-seguidos N` | 3 | Detiene el lote tras N filas seguidas con error; 0 = sin tope |

   Ejemplo para una CPU lenta: `python traducir_catalogo.py --limite 20 --timeout 600 --reintentos 2`.
3. **Revisión por muestreo:** `python traducir_catalogo.py --muestra 30` genera `muestra_traduccion.csv` con el original
   y la traducción de 30 ejercicios elegidos al azar con semilla fija. Una persona marca cada fila como correcta o no.
   El informe debe describir el resultado como "traducción automática revisada por muestreo", con el tamaño de la muestra
   y el porcentaje correcto que se obtenga.

## Límites

- **No se ejecutó todavía** sobre la base del autor: falta elegir el modelo (PUNTO DE ESPERA 2) y la revisión por muestreo.
- La versión guardada (`glosario-1.0/<modelo>`) no distingue el pedido al modelo: las filas que ya se hayan guardado
  antes del contexto para el nombre no se vuelven a traducir solas. Si hay nombres mal traducidos, se pueden revertir
  con su `texto_original` y poner `traduccion_version` en NULL para que el lote los retome.
- Los embeddings no se regeneran: siguen calculados sobre el texto en inglés. Regenerarlos en español (poner `embedding` en
  NULL y ejecutar `generador_embeddings.py`) cambiaría los resultados de la evaluación de recuperación de la 9b-1, así que
  queda como decisión del autor.
- `traducir_dataset.py` y `gymbro_datasets/gym_exercise_dataset.csv` (traducción con Google de una prueba anterior) no se
  usan: el seeder espera los encabezados en inglés del dataset original.
