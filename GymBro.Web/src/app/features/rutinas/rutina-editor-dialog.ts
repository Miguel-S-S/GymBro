import { Component, DestroyRef, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormControl, FormsModule, ReactiveFormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { PrescripcionesApi } from '../../core/api/prescripciones.api';
import { RutinaEjercicio, RutinaPendiente } from '../../core/models/acceso.models';
import { EjercicioResumen } from '../../core/models/ejercicio.models';
import { mensajeDeError } from '../../core/util/api-error';
import { EjercicioSelector } from '../ejercicios/ejercicio-selector';
import { RutinaEjercicioCard } from './rutina-ejercicio-card';

export interface RutinaEditorDatos {
  socioId: string;
  /** Rutina de partida para editar; sin ella se arma desde cero. */
  base?: RutinaPendiente | null;
  /** Texto para el Socio ("tu rutina") o para el personal ("la rutina del socio"). */
  esSocio?: boolean;
}

/** Dosis inicial al agregar un ejercicio (se ajusta con los botones +/−). */
export function lineaNueva(e: EjercicioResumen, orden: number): RutinaEjercicio {
  const segundos = e.tipoMedida === 'Segundos';
  return {
    id: `nueva-${e.id}`,
    ejercicioId: e.id,
    orden,
    ejercicio: e.nombre,
    seriesObjetivo: 3,
    repeticionesMinimas: segundos ? 20 : 8,
    repeticionesMaximas: segundos ? 40 : 12,
    tipoMedida: e.tipoMedida ?? 'Repeticiones',
    rirObjetivo: 2,
    descansoObjetivoSegundos: 90,
    observaciones: null,
  };
}

/**
 * Etapa 7c: armado y edición de una rutina en una sola pantalla. Se busca un ejercicio y se agrega con una dosis
 * inicial; cada tarjeta se ajusta con +/−, se reordena o se quita. Editar arma una rutina nueva a partir de la
 * elegida: la anterior y sus sesiones no cambian. La rutina queda aprobada por quien la arma y fuera del estudio.
 */
@Component({
  selector: 'app-rutina-editor-dialog',
  imports: [FormsModule, ReactiveFormsModule, MatDialogModule, MatButtonModule, MatFormFieldModule, MatIconModule, MatInputModule,
    MatProgressBarModule, EjercicioSelector, RutinaEjercicioCard],
  template: `
    <h2 mat-dialog-title>{{ datos.base ? 'Editar rutina' : 'Armar rutina' }}</h2>
    <mat-dialog-content>
      <p class="meta">
        {{ datos.esSocio ? 'Tu rutina queda aprobada al guardarla' : 'La rutina queda aprobada por vos al guardarla' }} y no
        se usa en el estudio de progresión.@if (datos.base) { La rutina anterior y su historial no cambian. }
      </p>

      <app-ejercicio-selector [formControl]="buscar" />

      @if (lineas().length === 0) {
        <p class="vacio">Todavía no agregaste ejercicios.</p>
      }
      @for (l of lineas(); track l.id; let i = $index; let ultimo = $last) {
        <div class="linea">
          <app-rutina-ejercicio-card class="tarjeta" [ejercicio]="l" [editable]="true" />
          <div class="mover">
            <button mat-icon-button type="button" [disabled]="i === 0" (click)="mover(i, -1)" [attr.aria-label]="'Subir ' + l.ejercicio">
              <mat-icon>arrow_upward</mat-icon>
            </button>
            <button mat-icon-button type="button" [disabled]="ultimo" (click)="mover(i, 1)" [attr.aria-label]="'Bajar ' + l.ejercicio">
              <mat-icon>arrow_downward</mat-icon>
            </button>
            <button mat-icon-button type="button" class="quitar" (click)="quitar(i)" [attr.aria-label]="'Quitar ' + l.ejercicio">
              <mat-icon>delete</mat-icon>
            </button>
          </div>
        </div>
      }

      <mat-form-field class="observaciones">
        <mat-label>Observaciones (opcional)</mat-label>
        <textarea matInput rows="2" maxlength="500" [(ngModel)]="observaciones"></textarea>
      </mat-form-field>
      @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
    </mat-dialog-content>
    @if (guardando()) { <mat-progress-bar mode="indeterminate" /> }
    <mat-dialog-actions align="end">
      <button mat-button type="button" mat-dialog-close [disabled]="guardando()">Cancelar</button>
      <button mat-flat-button type="button" class="guardar" [disabled]="guardando() || lineas().length === 0" (click)="guardar()">
        Guardar rutina
      </button>
    </mat-dialog-actions>
  `,
  styles: `
    .meta { color: var(--mat-sys-on-surface-variant); font: var(--mat-sys-body-small); margin: 0 0 8px; }
    .vacio { color: var(--mat-sys-on-surface-variant); }
    .linea { display: flex; align-items: flex-start; gap: 4px; }
    .tarjeta { flex: 1; min-width: 0; }
    .mover { display: flex; flex-direction: column; padding-top: 8px; }
    .observaciones { width: 100%; margin-top: 8px; }
    .error { color: var(--mat-sys-error); }
  `,
})
export class RutinaEditorDialog {
  private readonly api = inject(PrescripcionesApi);
  private readonly ref = inject(MatDialogRef<RutinaEditorDialog, RutinaPendiente>);
  readonly datos = inject<RutinaEditorDatos>(MAT_DIALOG_DATA);

  readonly buscar = new FormControl<EjercicioResumen | null>(null);
  readonly lineas = signal<RutinaEjercicio[]>(
    (this.datos.base?.ejercicios ?? []).map((e) => ({
      // Copia de la dosis, sin los datos propios del protocolo (la rutina nueva no es del protocolo).
      ...e, rol: null, grupo: null, tempoExcentricoSeg: null, cargaSugeridaKg: null,
    })),
  );
  observaciones = this.datos.base?.observaciones ?? '';
  readonly guardando = signal(false);
  readonly error = signal<string | null>(null);

  constructor() {
    this.buscar.valueChanges.pipe(takeUntilDestroyed(inject(DestroyRef))).subscribe((e) => {
      if (!e) return;
      this.agregar(e);
      this.buscar.setValue(null, { emitEvent: false });
    });
  }

  agregar(e: EjercicioResumen): void {
    if (this.lineas().some((l) => l.ejercicioId === e.id)) {
      this.error.set(`"${e.nombre}" ya está en la rutina.`);
      return;
    }
    this.error.set(null);
    this.lineas.update((ls) => numerar([...ls, lineaNueva(e, ls.length + 1)]));
  }

  mover(i: number, sentido: -1 | 1): void {
    this.lineas.update((ls) => {
      const copia = [...ls];
      [copia[i], copia[i + sentido]] = [copia[i + sentido], copia[i]];
      return numerar(copia);
    });
  }

  quitar(i: number): void {
    this.lineas.update((ls) => numerar(ls.filter((_, j) => j !== i)));
  }

  guardar(): void {
    this.guardando.set(true);
    this.error.set(null);
    this.api.armarManual(this.datos.socioId, {
      basadaEnPrescripcionId: this.datos.base?.id ?? null,
      observaciones: this.observaciones.trim() || null,
      ejercicios: this.lineas().map((l) => ({
        ejercicioId: l.ejercicioId,
        seriesObjetivo: l.seriesObjetivo,
        repeticionesMinimas: l.repeticionesMinimas,
        repeticionesMaximas: l.repeticionesMaximas,
        rirObjetivo: l.rirObjetivo,
        descansoObjetivoSegundos: l.descansoObjetivoSegundos,
        observaciones: l.observaciones,
      })),
    }).subscribe({
      next: (r) => this.ref.close(r),
      error: (e) => { this.error.set(mensajeDeError(e)); this.guardando.set(false); },
    });
  }
}

/** El card muestra el orden: se renumera después de agregar, mover o quitar (objetos nuevos para que se redibujen). */
function numerar(ls: RutinaEjercicio[]): RutinaEjercicio[] {
  return ls.map((l, i) => (l.orden === i + 1 ? l : { ...l, orden: i + 1 }));
}
