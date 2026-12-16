import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { MiRutina } from './mi-rutina';

// Etapa 9b-4 (RF-16). Datos sinteticos de prueba.
const AVISO = 'Texto generado automáticamente a partir de las reglas del sistema. No reemplaza la indicación de un profesional.';

const rutina = (estado: string) => ({
  id: 'r1', socioId: 's1', nombreSocio: 'Ana', origenGeneracion: 'BASELINE_DETERMINISTA', observaciones: null, estado,
  fechaAlta: '2026-12-01T10:00:00Z',
  ejercicios: [{
    id: 'l1', ejercicioId: 'e1', orden: 1, ejercicio: 'Sentadilla con barra', seriesObjetivo: 3, repeticionesMinimas: 8,
    repeticionesMaximas: 12, rirObjetivo: 2, descansoObjetivoSegundos: 90, observaciones: null,
  }],
});

describe('MiRutina: ¿Por qué esta rutina? (Etapa 9b-4)', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem('gymbro.sesion', JSON.stringify({
      token: 't', rol: 'Socio', nombreCompleto: 'Ana', gimnasioId: null, socioId: 's1',
      expiraUtc: new Date(Date.now() + 3_600_000).toISOString(),
    }));
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])] });
    http = TestBed.inject(HttpTestingController);
  });
  afterEach(() => { http.verify(); localStorage.clear(); });

  function abrir(rutinas: object[]) {
    const f = TestBed.createComponent(MiRutina);
    http.expectOne('/api/Socio/s1/prescripciones').flush(rutinas);
    f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    return { f, el, texto: () => (el.textContent ?? '').replace(/\s+/g, ' '), boton: () => el.querySelector('app-explicacion-rutina button.abrir') as HTMLButtonElement | null };
  }

  it('con una rutina vigente ofrece el boton y, al abrirlo, muestra el aviso y la fuente', () => {
    const { f, texto, boton } = abrir([rutina('Aprobada')]);
    expect(boton()!.textContent).toContain('¿Por qué esta rutina?');
    boton()!.click();
    f.detectChanges();
    http.expectOne('/api/Socio/s1/prescripciones/r1/explicacion').flush({
      fuente: 'modelo', modelo: 'modelo-prueba', motivoPlantilla: null, general: 'Es una rutina de 1 ejercicio.',
      lineas: [{ lineaId: 'l1', ejercicio: 'Sentadilla con barra', texto: 'Sentadilla con barra: 3 series.' }], aviso: AVISO,
    });
    f.detectChanges();
    expect(texto()).toContain(AVISO);
    expect(texto()).toContain('Redactado por el modelo local');
    expect(texto()).toContain('Sentadilla con barra: 3 series.');
  });

  it('con la plantilla muestra "Explicación estándar"', () => {
    const { f, texto, boton } = abrir([rutina('Editada')]);
    boton()!.click();
    f.detectChanges();
    http.expectOne('/api/Socio/s1/prescripciones/r1/explicacion').flush({
      fuente: 'plantilla', modelo: null, motivoPlantilla: 'modelo_no_disponible', general: 'Es una rutina inicial.',
      lineas: [{ lineaId: 'l1', ejercicio: 'Sentadilla con barra', texto: 'Texto estándar.' }], aviso: AVISO,
    });
    f.detectChanges();
    expect(texto()).toContain('Explicación estándar');
    expect(texto()).toContain(AVISO);
  });

  it('sin rutina vigente no ofrece la explicacion', () => {
    const { boton } = abrir([rutina('PendienteRevision')]);
    expect(boton()).toBeNull();
  });
});
