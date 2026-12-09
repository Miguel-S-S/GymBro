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

Una fila se guarda solo si todos sus campos pasan las guardas (salida no vacía, una línea, largo razonable y distinta
del original). Si alguno falla, la fila queda sin traducir y se informa como `[OMITIDO]`.

## Cómo ejecutarlo

1. Aplicar la migración `Etapa9a3_TraduccionCatalogo` (la API lo hace al iniciar, o con `dotnet ef database update`).
2. Con Ollama en marcha y un modelo de generación instalado, desde `GymBro.IA`:

   ```powershell
   $env:POSTGRES_PASSWORD = "<contraseña>"; $env:OLLAMA_MODELO_TRADUCCION = "<modelo>"
   python traducir_catalogo.py --dry-run --limite 10   # prueba sin guardar
   python traducir_catalogo.py                          # traduce y guarda
   ```

   Se puede cortar y volver a ejecutar: retoma lo que falta.
3. **Revisión por muestreo:** `python traducir_catalogo.py --muestra 30` genera `muestra_traduccion.csv` con el original
   y la traducción de 30 ejercicios elegidos al azar con semilla fija. Una persona marca cada fila como correcta o no.
   El informe debe describir el resultado como "traducción automática revisada por muestreo", con el tamaño de la muestra
   y el porcentaje correcto que se obtenga.

## Límites

- **No se ejecutó todavía** sobre la base del autor: falta elegir el modelo (PUNTO DE ESPERA 2) y la revisión por muestreo.
- Los embeddings no se regeneran: siguen calculados sobre el texto en inglés. Regenerarlos en español (poner `embedding` en
  NULL y ejecutar `generador_embeddings.py`) cambiaría los resultados de la evaluación de recuperación de la 9b-1, así que
  queda como decisión del autor.
- `traducir_dataset.py` y `gymbro_datasets/gym_exercise_dataset.csv` (traducción con Google de una prueba anterior) no se
  usan: el seeder espera los encabezados en inglés del dataset original.
