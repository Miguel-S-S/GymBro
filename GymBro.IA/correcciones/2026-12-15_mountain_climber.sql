-- Aplicada en gymbro_db el 16/12/2026 (UPDATE 1): corrige el nombre del único ejercicio traducido a mano (traduccion_version glosario-1.0/manual).
-- "Mountain Climber" quedó como "Escalador de montaña en suspensión"; el original no menciona suspensión y el término
-- habitual en español es "Escaladores". Revisar antes de ejecutar.

-- 1. Verificar la fila (debe devolver exactamente una).
SELECT id, nombre, texto_original->>'nombre' AS nombre_original, traduccion_version
FROM ejercicios
WHERE texto_original->>'nombre' = 'Mountain Climber'
  AND nombre = 'Escalador de montaña en suspensión';

-- 2. Corregir solo el nombre; traduccion_version sigue siendo glosario-1.0/manual.
BEGIN;
UPDATE ejercicios
SET nombre = 'Escaladores', fecha_modificacion = now()
WHERE texto_original->>'nombre' = 'Mountain Climber'
  AND nombre = 'Escalador de montaña en suspensión';
-- Debe informar UPDATE 1. Si no, ROLLBACK.
COMMIT;
