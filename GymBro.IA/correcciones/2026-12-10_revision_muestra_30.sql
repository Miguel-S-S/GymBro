-- =====================================================================================================================
-- Etapa 9a-3: correcciones manuales de la revisión por muestreo (30 filas, muestra_traduccion.csv del 10/12/2026)
-- =====================================================================================================================
-- Qué hace
--   Bloque A (activo): corrige 16 de las 30 filas de la muestra. Las otras 14 no se tocan (lista al final).
--   Bloque B (comentado): texto manual para las 2 filas de phi3 de la muestra, SOLO si se decide no retraducirlas.
--   Bloque C (comentado): devuelve las 14 filas de phi3 al texto original para que traducir_catalogo.py las retraduzca.
--   Bloque D (solo lectura): busca en todo el catálogo los mismos patrones de error fuera de la muestra.
--
-- Qué NO hace
--   * No modifica texto_original (el original en inglés queda como estaba).
--   * El bloque A NO modifica traduccion_version: la fila sigue atribuida al modelo que la tradujo y la corrección
--     manual queda registrada en este archivo versionado. (Los bloques B y C sí la cambian; ver cada uno.)
--   * No toca zona, equipamiento ni embeddings.
--
-- Seguridad
--   * Cada UPDATE filtra por id, por traduccion_version y por el texto actual: si la fila ya cambió (por ejemplo, se
--     retradujo), no se modifica nada y psql informa "UPDATE 0".
--   * Termina con ROLLBACK. Revisar la salida de la verificación y, si está bien, reemplazar ROLLBACK por COMMIT.
--
-- Uso:  psql -h localhost -p 5433 -U postgres -d gymbro_db -f 2026-12-10_revision_muestra_30.sql
-- =====================================================================================================================

BEGIN;

-- ---------------------------------------------------------------------------------------------------------------------
-- Bloque A. Errores de sentido o de gramática
-- ---------------------------------------------------------------------------------------------------------------------

-- A1. Standing Hip Adduction (gpt-oss). "hacia y cruzando" no es castellano; "almohadilla del rodillo máquina" junta
--     sustantivos sin sentido. El original dice "Reposition roller pad lever": el brazo de la máquina con el rodillo.
UPDATE ejercicios SET fecha_modificacion = now(),
       ejecucion = 'Lleve la pierna hacia la pierna de apoyo hasta cruzarla. Vuelva a la posición inicial y repita. Reubique el brazo de la máquina con la almohadilla de rodillo y continúe con la pierna contraria.'
 WHERE id = 'a45184f4-e81d-4e0c-8027-0f8f0932282f' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND ejecucion LIKE 'Mueva la pierna hacia y cruzando%';

-- A2. Squat (gpt-oss). "Flexione la sentadilla" (la sentadilla no se flexiona), "manténgase" donde el original dice
--     "Stand" (incorporarse) y todo en una sola oración. Nombre con minúscula inicial.
--     Nota: "wrapped leg" se conserva literal ("pierna envuelta"); el original no aclara el dispositivo.
UPDATE ejercicios SET fecha_modificacion = now(),
       nombre = 'Sentadilla',
       ejecucion = 'Baje en sentadilla flexionando la rodilla hacia adelante y llevando la cadera hacia atrás. Mantenga la espalda recta y la rodilla de apoyo apuntando en la misma dirección que el pie de apoyo. Descienda hasta que el muslo quede apenas por debajo de la paralela al suelo. Vuelva a la posición de pie con la mínima asistencia de la pierna envuelta. Incorpórese hasta la posición original, con la rodilla y la cadera de la pierna de apoyo extendidas. Vuelva y repita. Continúe con la pierna opuesta.'
 WHERE id = 'd5c603c6-32f5-4899-a554-7e0d9c92c914' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND nombre = 'sentadilla' AND ejecucion LIKE 'Flexione la sentadilla%';

-- A3. Standing Hip Extension: Bent-over (gpt-oss). Nombre desordenado ("de pie Extensión de cadera: Inclinado") y
--     "Tire del polea" (concordancia; además el original habla del accesorio del cable, no de la polea).
UPDATE ejercicios SET fecha_modificacion = now(),
       nombre = 'Extensión de cadera de pie: con el torso inclinado',
       ejecucion = replace(ejecucion, 'Tire del polea hacia atrás', 'Tire del accesorio de la polea hacia atrás')
 WHERE id = 'e64cd7e2-90e6-4453-a9f6-47f703355a02' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND nombre = 'de pie Extensión de cadera: Inclinado';

-- A4. Discs: Pike (gpt-oss). "Pike" es el nombre del movimiento (posición en V invertida), no "pico". "Rear end" son
--     los glúteos, no "la parte posterior".
UPDATE ejercicios SET fecha_modificacion = now(),
       nombre = 'Discos: Pike',
       ejecucion = replace(ejecucion, 'eleve la parte posterior lo más alto posible', 'eleve los glúteos lo más alto posible')
 WHERE id = 'cbf4d13c-adb3-45b2-8e82-da6be2a387de' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND nombre = 'Discos: Pico';

-- A5. Squat: Full Squat (gpt-oss). "Baje la sentadilla" -> "Baje en sentadilla" ("Squat down").
UPDATE ejercicios SET fecha_modificacion = now(),
       ejecucion = replace(ejecucion, 'Baje la sentadilla', 'Baje en sentadilla')
 WHERE id = 'f2d08fa8-abb8-4280-a51d-a0d0e5b17e7e' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND ejecucion LIKE 'Baje la sentadilla%';

-- A6. Reverse Calf Raise (gpt-oss). "Tire la parte delantera" (falta "de"); "Lleve" es más claro.
UPDATE ejercicios SET fecha_modificacion = now(),
       ejecucion = replace(ejecucion, 'Tire la parte delantera de ambos pies', 'Lleve la parte delantera de ambos pies')
 WHERE id = 'c293eb6d-02a8-4f98-a8aa-ac4bc5361ea2' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND ejecucion LIKE 'Tire la parte delantera de ambos pies%';

-- A7. Lying Leg Raise (Gemini). "las cadera" -> "las caderas".
UPDATE ejercicios SET fecha_modificacion = now(),
       ejecucion = replace(ejecucion, 'flexionando las cadera hasta', 'flexionando las caderas hasta')
 WHERE id = '626dffec-065e-46cb-b0d7-58a56dc8ad2c' AND traduccion_version = 'glosario-1.0/gemini:gemini-3.5-flash-lite'
   AND ejecucion LIKE '%flexionando las cadera hasta%';

-- A8. Lunge: Rear Lunge (gpt-oss). Infinitivo mezclado con imperativo en la misma oración ("... y vuelva ..., repetir").
UPDATE ejercicios SET fecha_modificacion = now(),
       ejecucion = replace(ejecucion, ', repetir el movimiento', '. Repita el movimiento')
 WHERE id = 'c7a00cd5-3872-4093-ba7f-ecc76c951ed0' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND ejecucion LIKE '%, repetir el movimiento%';

-- A9. Hip Adduction (Gemini). Mismo caso: "Vuelva ... y repetir" -> "y repita".
--     Nota: el original dice "by abduction hip" (error del dataset: el ejercicio es de aducción). La traducción lo
--     reproduce con fidelidad y no se corrige aquí.
UPDATE ejercicios SET fecha_modificacion = now(),
       ejecucion = replace(ejecucion, 'Vuelva a la posición inicial y repetir.', 'Vuelva a la posición inicial y repita.')
 WHERE id = '86d11b4f-f05c-41ac-b7ca-fd398f6e85e6' AND traduccion_version = 'glosario-1.0/gemini:gemini-3.5-flash-lite'
   AND ejecucion LIKE '%Vuelva a la posición inicial y repetir.%';

-- ---------------------------------------------------------------------------------------------------------------------
-- Bloque A (cont.). Limpieza cosmética del nombre
-- ---------------------------------------------------------------------------------------------------------------------

-- A10. One Arm Pull-up New! (gpt-oss). Resto de la marca "New!" del dataset.
UPDATE ejercicios SET fecha_modificacion = now(), nombre = 'Dominada a un brazo'
 WHERE id = 'e267eaa2-73de-4c59-8ef5-72eae6501e68' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND nombre = 'Dominada a un brazo New';

-- A11. Flies: Seated Fly (gpt-oss). "Aperturas: sentado aperturas" repite la palabra.
UPDATE ejercicios SET fecha_modificacion = now(), nombre = 'Aperturas sentado'
 WHERE id = 'b3ea1eb2-7e2e-433c-a895-97d0a315d876' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND nombre = 'Aperturas: sentado aperturas';

-- A12. Squat: Front Squat (Qwen). "Sentadilla: Sentadilla frontal" repite el prefijo (criterio de "Sentadilla completa").
UPDATE ejercicios SET fecha_modificacion = now(), nombre = 'Sentadilla frontal'
 WHERE id = '294646d9-51e6-4adf-b4d8-b626aa72ae32' AND traduccion_version = 'glosario-1.0/groq:qwen/qwen3.8-27b'
   AND nombre = 'Sentadilla: Sentadilla frontal';

-- A13. Leg Presses: 45° Leg Press (gpt-oss). Minúscula inicial; "a 45°".
UPDATE ejercicios SET fecha_modificacion = now(), nombre = 'Prensa de piernas a 45°'
 WHERE id = '9aafbd7d-b5f7-428f-a781-3299553e64cc' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND nombre = 'prensa de piernas 45°';

-- A14. Chin-up (gpt-oss). Minúscula inicial en el nombre y en "repetir." de la ejecución.
UPDATE ejercicios SET fecha_modificacion = now(), nombre = 'Dominada supina',
       ejecucion = replace(ejecucion, 'extendidos. repetir.', 'extendidos. Repetir.')
 WHERE id = 'da53ebd3-d83c-40c6-a77a-d8437c79c626' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND nombre = 'dominada supina';

-- A15. Hammer Curl (Gemini). Minúscula inicial.
UPDATE ejercicios SET fecha_modificacion = now(), nombre = 'Curl martillo'
 WHERE id = '7cca815d-7f65-4c17-af1a-d819cfaa0c58' AND traduccion_version = 'glosario-1.0/gemini:gemini-3.5-flash-lite'
   AND nombre = 'curl martillo';

-- A16. Upper Trapezius (gpt-oss). Minúscula inicial.
UPDATE ejercicios SET fecha_modificacion = now(), nombre = 'Trapecio superior'
 WHERE id = 'f041aad9-dde0-416d-b963-85f361a2dbae' AND traduccion_version = 'glosario-1.0/groq:openai/gpt-oss-120b'
   AND nombre = 'trapecio superior';

-- Verificación: debe mostrar las 16 filas con el texto nuevo (fecha_modificacion de esta transacción).
SELECT id, texto_original->>'nombre' AS nombre_original, nombre, ejecucion, traduccion_version
  FROM ejercicios
 WHERE id IN ('a45184f4-e81d-4e0c-8027-0f8f0932282f', 'd5c603c6-32f5-4899-a554-7e0d9c92c914',
              'e64cd7e2-90e6-4453-a9f6-47f703355a02', 'cbf4d13c-adb3-45b2-8e82-da6be2a387de',
              'f2d08fa8-abb8-4280-a51d-a0d0e5b17e7e', 'c293eb6d-02a8-4f98-a8aa-ac4bc5361ea2',
              '626dffec-065e-46cb-b0d7-58a56dc8ad2c', 'c7a00cd5-3872-4093-ba7f-ecc76c951ed0',
              '86d11b4f-f05c-41ac-b7ca-fd398f6e85e6', 'e267eaa2-73de-4c59-8ef5-72eae6501e68',
              'b3ea1eb2-7e2e-433c-a895-97d0a315d876', '294646d9-51e6-4adf-b4d8-b626aa72ae32',
              '9aafbd7d-b5f7-428f-a781-3299553e64cc', 'da53ebd3-d83c-40c6-a77a-d8437c79c626',
              '7cca815d-7f65-4c17-af1a-d819cfaa0c58', 'f041aad9-dde0-416d-b963-85f361a2dbae')
   AND fecha_modificacion = now()
 ORDER BY nombre;

ROLLBACK;   -- Revisar la verificación. Si las 16 filas están bien, cambiar por COMMIT y volver a ejecutar.

-- ---------------------------------------------------------------------------------------------------------------------
-- Filas de la muestra que NO se modifican (14)
-- ---------------------------------------------------------------------------------------------------------------------
--   Correctas: Grip, Lunge, Decline Push-up on stability ball, Incline Chest Press, Incline Shoulder Raise,
--   Single Leg Squat, Vertical Leg Raise, Donkey Calf Raise, Glute-Ham Raise, 45° Reverse Calf Raise,
--   Straight-back Straight-leg Deadlift ("jale" es aceptable; el nombre omite "espalda recta", sin pérdida práctica),
--   Lying Hip Adduction (el original ya es confuso; la traducción es fiel).
--   Las 2 de phi3 (Front Raise: One Arm y Leg Raises: Seated Leg Raise) tienen errores graves, pero se retraducen
--   con el resto de las 14 filas de phi3 (bloque C). Si se prefiere corregirlas a mano, usar el bloque B.

-- ---------------------------------------------------------------------------------------------------------------------
-- Bloque B (comentado). Corrección manual de las 2 filas de phi3 de la muestra, EN LUGAR de retraducirlas.
-- CAMBIA traduccion_version a 'glosario-1.0/manual': ya no fueron traducidas por phi3 y el conteo por
-- traduccion_version del informe tiene que reflejarlo (phi3 pasaría de 14 a 12 filas). Se usa la misma versión
-- 'glosario-1.0/manual' que ya tiene la fila traducida a mano (ver 2026-12-15_mountain_climber.sql).
-- El filtro LIKE '%phi3%' cubre tanto 'glosario-1.0/phi3:latest' (lo que muestra el CSV) como 'glosario-1.0/ollama:phi3:latest'.
-- ---------------------------------------------------------------------------------------------------------------------
-- BEGIN;
-- UPDATE ejercicios SET fecha_modificacion = now(), traduccion_version = 'glosario-1.0/manual',
--        nombre = 'Elevación frontal: un brazo',
--        ejecucion = 'Eleve el estribo hacia adelante y hacia arriba hasta que el brazo quede bien por encima de la horizontal. Baje y repita. Repita con el brazo opuesto.'
--  WHERE id = '00a77c8c-b607-44c1-b78e-d518a3616d94' AND traduccion_version LIKE 'glosario-1.0/%phi3%';
-- UPDATE ejercicios SET fecha_modificacion = now(), traduccion_version = 'glosario-1.0/manual',
--        nombre = 'Elevación de piernas sentado',
--        ejecucion = 'Eleve las piernas flexionando las caderas y las rodillas mientras lleva el torso ligeramente hacia adelante para mantener el equilibrio. Vuelva extendiendo las caderas y las rodillas e inclinando el torso hacia atrás para compensar. Repita.'
--  WHERE id = '02793fbf-a459-4f25-8310-ced3fd672246' AND traduccion_version LIKE 'glosario-1.0/%phi3%';
-- COMMIT;
-- Nota: phi3 también tradujo la preparación y las listas de músculos de estas filas; el bloque B no las revisa.

-- ---------------------------------------------------------------------------------------------------------------------
-- Bloque C (comentado). Preparar las 14 filas de phi3 para retraducirlas con Groq/Gemini.
-- traducir_catalogo.py solo toma filas con traduccion_version IS NULL y guarda en texto_original lo que lee de las
-- columnas visibles. Si solo se pusiera la versión en NULL, el script traduciría el texto de phi3 (ya en español) y
-- pisaría texto_original con él. Por eso primero se restauran las columnas desde texto_original.
-- CAMBIA traduccion_version a NULL en esas 14 filas (hasta que el script las vuelva a traducir).
-- ---------------------------------------------------------------------------------------------------------------------
-- BEGIN;
-- UPDATE ejercicios SET fecha_modificacion = now(), traduccion_version = NULL,
--        nombre            = texto_original->>'nombre',
--        preparacion       = texto_original->>'preparacion',
--        ejecucion         = texto_original->>'ejecucion',
--        musculo_principal = texto_original->>'musculo_principal',
--        sinergistas       = texto_original->>'sinergistas',
--        estabilizadores   = texto_original->>'estabilizadores'
--  WHERE origen = 'Dataset' AND traduccion_version LIKE 'glosario-1.0/%phi3%' AND texto_original IS NOT NULL;
-- -- Debe informar UPDATE 14. Luego: python traducir_catalogo.py --proveedor groq --modelo <el mismo de la mayoría>
-- COMMIT;

-- ---------------------------------------------------------------------------------------------------------------------
-- Bloque D (solo lectura). Los mismos patrones en todo el catálogo traducido, fuera de la muestra
-- ---------------------------------------------------------------------------------------------------------------------
SELECT id, traduccion_version, nombre, left(ejecucion, 120) AS ejecucion,
       concat_ws(', ',
         CASE WHEN nombre ~ '^[a-záéíóúñ]' THEN 'minuscula inicial' END,
         CASE WHEN nombre ~* '\mnew!?$' THEN 'marca New' END,
         CASE WHEN split_part(nombre, ':', 2) <> '' AND lower(trim(split_part(nombre, ':', 2))) LIKE lower(trim(split_part(nombre, ':', 1))) || '%' THEN 'prefijo repetido' END,
         CASE WHEN coalesce(preparacion, '') || ' ' || coalesce(ejecucion, '') ~ '(Baje|Flexione|Doble) la sentadilla' THEN 'sentadilla como objeto' END,
         CASE WHEN coalesce(preparacion, '') || ' ' || coalesce(ejecucion, '') ~* '\m(del|al|el) (polea|máquina|barra|mancuerna|banca|pelota|cuerda|plataforma|almohadilla)\M' THEN 'articulo masculino con sustantivo femenino' END,
         CASE WHEN coalesce(preparacion, '') || ' ' || coalesce(ejecucion, '') ~* '\m(stirrups?|levers?|sled|pulleys?|dumbbells?|barbells?|roller|attachment)\M' THEN 'equipamiento en ingles' END,
         CASE WHEN coalesce(preparacion, '') || ' ' || coalesce(ejecucion, '') ~* '\m(rodillo|almohadilla|polea|barra|mancuerna|estribo)s? (máquina|polea|barra|mancuerna|estribo)s?\M' THEN 'sustantivos pegados' END
       ) AS patrones
  FROM ejercicios
 WHERE origen = 'Dataset' AND traduccion_version IS NOT NULL
   AND (nombre ~ '^[a-záéíóúñ]'
        OR nombre ~* '\mnew!?$'
        OR (split_part(nombre, ':', 2) <> '' AND lower(trim(split_part(nombre, ':', 2))) LIKE lower(trim(split_part(nombre, ':', 1))) || '%')
        OR coalesce(preparacion, '') || ' ' || coalesce(ejecucion, '') ~ '(Baje|Flexione|Doble) la sentadilla'
        OR coalesce(preparacion, '') || ' ' || coalesce(ejecucion, '') ~* '\m(del|al|el) (polea|máquina|barra|mancuerna|banca|pelota|cuerda|plataforma|almohadilla)\M'
        OR coalesce(preparacion, '') || ' ' || coalesce(ejecucion, '') ~* '\m(stirrups?|levers?|sled|pulleys?|dumbbells?|barbells?|roller|attachment)\M'
        OR coalesce(preparacion, '') || ' ' || coalesce(ejecucion, '') ~* '\m(rodillo|almohadilla|polea|barra|mancuerna|estribo)s? (máquina|polea|barra|mancuerna|estribo)s?\M')
 ORDER BY traduccion_version, nombre;
