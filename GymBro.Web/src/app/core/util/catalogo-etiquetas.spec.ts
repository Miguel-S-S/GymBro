import { etiquetaZona } from './catalogo-etiquetas';

describe('etiquetaZona (Etapa 9a-3)', () => {
  it('traduce las zonas del dataset sin importar mayusculas ni espacios', () => {
    expect(etiquetaZona('Legs')).toBe('Piernas');
    expect(etiquetaZona(' shoulders ')).toBe('Hombros');
    expect(etiquetaZona('Forearms')).toBe('Antebrazos');
  });

  it('deja tal cual lo que ya esta en espanol o no esta en el diccionario', () => {
    expect(etiquetaZona('Movilidad')).toBe('Movilidad');
    expect(etiquetaZona('Core')).toBe('Core');
    expect(etiquetaZona(null)).toBe('');
  });
});
