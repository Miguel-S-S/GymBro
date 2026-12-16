import { Component, inject, input, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { PrescripcionesApi } from '../../core/api/prescripciones.api';
import { ExplicacionPrescripcion } from '../../core/models/acceso.models';
import { mensajeDeError } from '../../core/util/api-error';

/**
 * Etapa 9b-4 (RF-16): "¿Por qué esta rutina?". Panel de solo lectura con un texto general y uno por ejercicio. Describe
 * decisiones que ya tomó el motor; no modifica la rutina. Lo redacta el modelo local cuando está disponible y su salida
 * pasa las verificaciones; si no, es una explicación estándar. Se usa en Mi rutina y en la pantalla de revisión.
 */
@Component({
  selector: 'app-explicacion-rutina',
  imports: [MatButtonModule, MatIconModule, MatProgressBarModule],
  template: `
    <button mat-button type="button" class="abrir" (click)="alternar()">
      <mat-icon>help_outline</mat-icon> {{ abierto() ? 'Ocultar explicación' : '¿Por qué esta rutina?' }}
    </button>
    @if (abierto()) {
      <div class="panel">
        @if (cargando()) { <mat-progress-bar mode="indeterminate" /> }
        @if (error()) { <p class="error">{{ error() }}</p> }
        @if (explicacion(); as x) {
          <p class="fuente">{{ x.fuente === 'modelo' ? 'Redactado por el modelo local' : 'Explicación estándar' }}</p>
          <p class="general">{{ x.general }}</p>
          @for (l of x.lineas; track l.lineaId) {
            <p class="linea"><strong>{{ l.ejercicio }}</strong><span>{{ l.texto }}</span></p>
          }
          <p class="aviso">{{ x.aviso }}</p>
        }
      </div>
    }
  `,
  styles: `
    .panel { border-left: 3px solid var(--mat-sys-primary); padding: 4px 12px; margin: 4px 0 12px; }
    .fuente, .aviso { color: var(--mat-sys-on-surface-variant); font: var(--mat-sys-body-small); margin: 4px 0; }
    .general { margin: 8px 0; }
    .linea { display: grid; gap: 2px; margin: 8px 0; }
    .linea span { font: var(--mat-sys-body-medium); }
    .error { color: var(--mat-sys-error); font: var(--mat-sys-body-small); }
  `,
})
export class ExplicacionRutina {
  private readonly api = inject(PrescripcionesApi);

  readonly socioId = input.required<string>();
  readonly rutinaId = input.required<string>();

  readonly abierto = signal(false);
  readonly cargando = signal(false);
  readonly error = signal<string | null>(null);
  readonly explicacion = signal<ExplicacionPrescripcion | null>(null);

  alternar(): void {
    const abrir = !this.abierto();
    this.abierto.set(abrir);
    if (abrir && !this.explicacion() && !this.cargando()) this.cargar();
  }

  private cargar(): void {
    this.cargando.set(true);
    this.error.set(null);
    this.api.explicacion(this.socioId(), this.rutinaId()).subscribe({
      next: (x) => { this.explicacion.set(x); this.cargando.set(false); },
      error: (e) => { this.error.set(mensajeDeError(e, 'No se pudo obtener la explicación.')); this.cargando.set(false); },
    });
  }
}
