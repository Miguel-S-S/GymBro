import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { AccesoApi } from '../../core/api/acceso.api';
import { RutinaPendiente } from '../../core/models/acceso.models';
import { RevisionesPendientes } from './revisiones-pendientes';

// Etapa 9b-3. Datos sinteticos de prueba: una rutina baseline pendiente con dos lineas.
function rutina(): RutinaPendiente {
  const linea = (id: string, ejercicioId: string, nombre: string, orden: number) => ({
    id, ejercicioId, orden, ejercicio: nombre, seriesObjetivo: 3, repeticionesMinimas: 8, repeticionesMaximas: 12,
    rirObjetivo: 2, descansoObjetivoSegundos: 90, observaciones: null,
  });
  return {
    id: 'r1', socioId: 's1', nombreSocio: 'Socio de prueba', origenGeneracion: 'BASELINE_DETERMINISTA', observaciones: null,
    estado: 'PendienteRevision', fechaAlta: '2026-12-07T12:00:00Z', advertenciasLimites: [],
    ejercicios: [linea('l1', 'e-sentadilla', 'Sentadilla', 1), linea('l2', 'e-remo', 'Remo', 2)],
  } as unknown as RutinaPendiente;
}

function montar() {
  const api = { rutinasPendientes: vi.fn(() => of([rutina()])), revisarRutina: vi.fn(() => of({})) };
  TestBed.configureTestingModule({ providers: [{ provide: AccesoApi, useValue: api }] });
  const f = TestBed.createComponent(RevisionesPendientes);
  f.detectChanges();
  return { f, c: f.componentInstance, api };
}

describe('RevisionesPendientes: aplicar un sustituto (Etapa 9b-3)', () => {
  it('usar un sustituto pone la rutina en edicion con el ejercicio cambiado, sin enviar nada', () => {
    const { c, api } = montar();
    const r = c.rutinas()[0];
    c.usarSustituto(r, r.ejercicios[0], { ejercicioId: 'e-prensa', nombre: 'Prensa' });

    expect(c.editando()).toBe('r1');
    expect(c.rutinas()[0].ejercicios[0]).toMatchObject({ ejercicioId: 'e-prensa', ejercicio: 'Prensa' });
    expect(api.revisarRutina).not.toHaveBeenCalled();
  });

  it('Guardar cambios envia la decision Editada con el ejercicio nuevo solo en la linea sustituida', () => {
    const { c, api } = montar();
    const r = c.rutinas()[0];
    c.usarSustituto(r, r.ejercicios[0], { ejercicioId: 'e-prensa', nombre: 'Prensa' });
    c.enviar(c.rutinas()[0], 'Editada');

    expect(api.revisarRutina).toHaveBeenCalledTimes(1);
    const [, pedido] = api.revisarRutina.mock.calls[0] as unknown as [string, { decision: string; ajustes: Record<string, unknown>[] }];
    expect(pedido.decision).toBe('Editada');
    expect(pedido.ajustes).toEqual([expect.objectContaining({ prescripcionEjercicioId: 'l1', ejercicioId: 'e-prensa' })]);
  });

  it('Cancelar restaura el ejercicio original', () => {
    const { c } = montar();
    const r = c.rutinas()[0];
    c.usarSustituto(r, r.ejercicios[0], { ejercicioId: 'e-prensa', nombre: 'Prensa' });
    c.cancelarEdicion();

    expect(c.editando()).toBeNull();
    expect(c.rutinas()[0].ejercicios[0]).toMatchObject({ ejercicioId: 'e-sentadilla', ejercicio: 'Sentadilla' });
  });
});
