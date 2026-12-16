import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { PrescripcionesApi } from '../../core/api/prescripciones.api';
import { ExplicacionPrescripcion } from '../../core/models/acceso.models';
import { ExplicacionRutina } from './explicacion-rutina';

// Etapa 9b-4 (RF-16). Datos sinteticos de prueba.
const AVISO = 'Texto generado automáticamente a partir de las reglas del sistema. No reemplaza la indicación de un profesional.';

function explicacion(p: Partial<ExplicacionPrescripcion> = {}): ExplicacionPrescripcion {
  return {
    fuente: 'modelo', modelo: 'modelo-prueba', motivoPlantilla: null,
    general: 'Es una rutina de 2 ejercicios.',
    lineas: [
      { lineaId: 'l1', ejercicio: 'Sentadilla con barra', texto: 'Sentadilla con barra: 3 series de 8 a 12 repeticiones.' },
      { lineaId: 'l2', ejercicio: 'Remo con mancuerna', texto: 'Remo con mancuerna: 3 series de 10 a 12 repeticiones.' },
    ],
    aviso: AVISO, ...p,
  };
}

function montar(api: { explicacion: ReturnType<typeof vi.fn> }) {
  TestBed.configureTestingModule({ providers: [{ provide: PrescripcionesApi, useValue: api }] });
  const f = TestBed.createComponent(ExplicacionRutina);
  f.componentRef.setInput('socioId', 's1');
  f.componentRef.setInput('rutinaId', 'r1');
  f.detectChanges();
  const el = f.nativeElement as HTMLElement;
  const texto = () => (el.textContent ?? '').replace(/\s+/g, ' ');
  const boton = () => el.querySelector('button.abrir') as HTMLButtonElement;
  return { f, el, texto, boton };
}

describe('ExplicacionRutina (Etapa 9b-4)', () => {
  it('cerrado solo muestra el boton "¿Por qué esta rutina?" y no consulta nada', () => {
    const api = { explicacion: vi.fn(() => of(explicacion())) };
    const { texto, boton } = montar(api);
    expect(boton().textContent).toContain('¿Por qué esta rutina?');
    expect(texto()).not.toContain(AVISO);
    expect(api.explicacion).not.toHaveBeenCalled();
  });

  it('al abrirlo consulta la explicacion y muestra el texto general, uno por ejercicio, el aviso y la fuente del modelo', () => {
    const api = { explicacion: vi.fn(() => of(explicacion())) };
    const { f, texto, boton } = montar(api);
    boton().click();
    f.detectChanges();
    expect(api.explicacion).toHaveBeenCalledWith('s1', 'r1');
    expect(texto()).toContain('Es una rutina de 2 ejercicios.');
    expect(texto()).toContain('Sentadilla con barra: 3 series de 8 a 12 repeticiones.');
    expect(texto()).toContain('Remo con mancuerna: 3 series de 10 a 12 repeticiones.');
    expect(texto()).toContain(AVISO);
    expect(texto()).toContain('Redactado por el modelo local');
    expect(texto()).not.toContain('Explicación estándar');
    expect(boton().textContent).toContain('Ocultar explicación');
  });

  it('con la plantilla indica que es una explicacion estandar', () => {
    const api = { explicacion: vi.fn(() => of(explicacion({ fuente: 'plantilla', modelo: null, motivoPlantilla: 'G2' }))) };
    const { f, texto, boton } = montar(api);
    boton().click();
    f.detectChanges();
    expect(texto()).toContain('Explicación estándar');
    expect(texto()).not.toContain('Redactado por el modelo local');
    expect(texto()).toContain(AVISO);
  });

  it('cerrar y volver a abrir no vuelve a consultar', () => {
    const api = { explicacion: vi.fn(() => of(explicacion())) };
    const { f, texto, boton } = montar(api);
    boton().click(); f.detectChanges();
    boton().click(); f.detectChanges();
    expect(texto()).not.toContain(AVISO);
    boton().click(); f.detectChanges();
    expect(api.explicacion).toHaveBeenCalledTimes(1);
    expect(texto()).toContain(AVISO);
  });

  it('si la consulta falla muestra el error y permite reintentar al cerrar y abrir', () => {
    const api = { explicacion: vi.fn() };
    api.explicacion.mockReturnValueOnce(throwError(() => new HttpErrorResponse({ status: 500 })));
    api.explicacion.mockReturnValueOnce(of(explicacion()));
    const { f, texto, boton } = montar(api);
    boton().click(); f.detectChanges();
    expect(texto()).toContain('Error interno de GymBro.Api.');
    boton().click(); f.detectChanges();
    boton().click(); f.detectChanges();
    expect(api.explicacion).toHaveBeenCalledTimes(2);
    expect(texto()).toContain(AVISO);
  });
});
