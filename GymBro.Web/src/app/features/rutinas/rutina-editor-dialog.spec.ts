import { TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { of } from 'rxjs';
import { EjerciciosApi } from '../../core/api/ejercicios.api';
import { PrescripcionesApi } from '../../core/api/prescripciones.api';
import { RutinaPendiente } from '../../core/models/acceso.models';
import { EjercicioResumen } from '../../core/models/ejercicio.models';
import { lineaNueva, RutinaEditorDatos, RutinaEditorDialog } from './rutina-editor-dialog';

// Etapa 7c. Datos sinteticos de prueba.
const ej = (id: string, nombre: string, tipoMedida: 'Repeticiones' | 'Segundos' = 'Repeticiones'): EjercicioResumen =>
  ({ id, nombre, zonaObjetivo: 'Legs', musculoPrincipal: 'Cuadriceps', equipamiento: 'Mancuerna', dificultad: 1, tipoMedida });

function base(): RutinaPendiente {
  return {
    id: 'r-base', socioId: 's1', nombreSocio: 'Socio', origenGeneracion: 'PROTOCOLO_PIERNAS_DETERMINISTA', observaciones: 'Nota',
    estado: 'Aprobada', fechaAlta: '2026-12-01T12:00:00Z',
    ejercicios: [{
      id: 'l1', ejercicioId: 'e-prensa', orden: 1, ejercicio: 'Prensa', seriesObjetivo: 3, repeticionesMinimas: 8,
      repeticionesMaximas: 12, rirObjetivo: 2, descansoObjetivoSegundos: 150, observaciones: null, rol: 'Referencia', tempoExcentricoSeg: 3,
    }],
  };
}

function montar(datos: RutinaEditorDatos) {
  const api = { armarManual: vi.fn(() => of({ id: 'r-nueva' })) };
  const ref = { close: vi.fn() };
  TestBed.configureTestingModule({
    providers: [
      { provide: PrescripcionesApi, useValue: api },
      { provide: EjerciciosApi, useValue: { catalogo: vi.fn(() => of({ items: [], total: 0, pagina: 1, tamanioPagina: 15 })) } },
      { provide: MatDialogRef, useValue: ref },
      { provide: MAT_DIALOG_DATA, useValue: datos },
    ],
  });
  const f = TestBed.createComponent(RutinaEditorDialog);
  f.detectChanges();
  return { c: f.componentInstance, api, ref };
}

describe('RutinaEditorDialog (Etapa 7c)', () => {
  it('agrega ejercicios con una dosis inicial segun el tipo de medida y no admite repetidos', () => {
    const { c } = montar({ socioId: 's1' });
    c.agregar(ej('e1', 'Sentadilla'));
    c.agregar(ej('e2', 'Plancha', 'Segundos'));
    c.agregar(ej('e1', 'Sentadilla'));

    expect(c.lineas().map((l) => [l.ejercicioId, l.orden])).toEqual([['e1', 1], ['e2', 2]]);
    expect(c.lineas()[1]).toMatchObject({ repeticionesMinimas: 20, repeticionesMaximas: 40, tipoMedida: 'Segundos' });
    expect(c.error()).toContain('ya está en la rutina');
  });

  it('mueve y quita lineas renumerando el orden', () => {
    const { c } = montar({ socioId: 's1' });
    c.agregar(ej('e1', 'A'));
    c.agregar(ej('e2', 'B'));
    c.agregar(ej('e3', 'C'));
    c.mover(2, -1);
    expect(c.lineas().map((l) => l.ejercicioId)).toEqual(['e1', 'e3', 'e2']);
    c.quitar(0);
    expect(c.lineas().map((l) => [l.ejercicioId, l.orden])).toEqual([['e3', 1], ['e2', 2]]);
  });

  it('editar parte de la rutina elegida sin los datos del protocolo y envia la rutina de partida', () => {
    const { c, api, ref } = montar({ socioId: 's1', base: base() });
    expect(c.lineas()[0]).toMatchObject({ ejercicioId: 'e-prensa', rol: null, tempoExcentricoSeg: null });
    c.lineas()[0].seriesObjetivo = 4;   // como lo hace la tarjeta con el boton +
    c.agregar(ej('e-curl', 'Curl femoral'));
    c.guardar();

    expect(api.armarManual).toHaveBeenCalledTimes(1);
    const [socio, pedido] = api.armarManual.mock.calls[0] as unknown as [string, { basadaEnPrescripcionId: string; observaciones: string; ejercicios: { ejercicioId: string; seriesObjetivo: number }[] }];
    expect(socio).toBe('s1');
    expect(pedido.basadaEnPrescripcionId).toBe('r-base');
    expect(pedido.observaciones).toBe('Nota');
    expect(pedido.ejercicios.map((e) => [e.ejercicioId, e.seriesObjetivo])).toEqual([['e-prensa', 4], ['e-curl', 3]]);
    expect(ref.close).toHaveBeenCalledWith({ id: 'r-nueva' });
  });

  it('lineaNueva usa 3 x 8-12, RIR 2 y 90 s para ejercicios por repeticiones', () => {
    expect(lineaNueva(ej('e1', 'Sentadilla'), 1)).toMatchObject({
      seriesObjetivo: 3, repeticionesMinimas: 8, repeticionesMaximas: 12, rirObjetivo: 2, descansoObjetivoSegundos: 90,
    });
  });
});
