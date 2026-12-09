/**
 * Etapa 9a-3: diccionario determinista, revisado a mano, para los valores categóricos del catálogo que se guardan con el
 * código del dataset (en inglés) porque los usa la lógica (alias de zona del baseline, mapeo de equipamiento). Solo
 * cambia lo que se muestra; los filtros siguen enviando el valor guardado. Un valor sin entrada se muestra tal cual.
 */
const ZONAS: Record<string, string> = {
  legs: 'Piernas',
  back: 'Espalda',
  chest: 'Pecho',
  shoulders: 'Hombros',
  shoulder: 'Hombros',
  arms: 'Brazos',
  'upper arms': 'Brazos',
  forearms: 'Antebrazos',
  forearm: 'Antebrazos',
  abs: 'Abdominales',
  waist: 'Cintura',
  hips: 'Caderas',
  core: 'Core',
};

/** Zona objetivo en español (`Legs` → `Piernas`). */
export function etiquetaZona(zona: string | null | undefined): string {
  if (!zona) return '';
  return ZONAS[zona.trim().toLowerCase()] ?? zona;
}
