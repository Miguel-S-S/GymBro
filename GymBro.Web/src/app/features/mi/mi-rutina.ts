import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import { PrescripcionesApi } from '../../core/api/prescripciones.api';
import { AuthService } from '../../core/auth/auth.service';
import { RutinaPendiente } from '../../core/models/acceso.models';
import { mensajeDeError } from '../../core/util/api-error';
import { etiquetaEstado } from '../../core/util/rutina-formato';
import { RutinaEditorDialog, RutinaEditorDatos } from '../rutinas/rutina-editor-dialog';
import { ExplicacionRutina } from '../rutinas/explicacion-rutina';
import { RutinaEjercicioCard } from '../rutinas/rutina-ejercicio-card';
import { rutinaVigente } from './entrenamiento';

/**
 * Mi rutina: la rutina vigente, una tarjeta de una línea por ejercicio. Etapa 7c: el Socio puede editarla o armar la
 * suya (queda aprobada al guardarla y fuera del estudio de progresión).
 */
@Component({
  selector: 'app-mi-rutina',
  imports: [DatePipe, RouterLink, MatButtonModule, MatIconModule, MatProgressBarModule, RutinaEjercicioCard, ExplicacionRutina],
  template: `
    <h1 class="titulo">Mi rutina</h1>
    @if (cargando()) {
      <mat-progress-bar mode="indeterminate" />
    } @else if (error()) {
      <div class="aviso">{{ error() }}</div>
    } @else if (vigente(); as r) {
      <p class="meta">{{ etiqueta(r.estado) }} · desde el {{ r.fechaAlta | date: 'dd/MM/yyyy' }}</p>
      @if (r.observaciones) { <p class="meta">{{ r.observaciones }}</p> }
      @for (e of r.ejercicios; track e.id) {
        <app-rutina-ejercicio-card [ejercicio]="e" />
      }
      <!-- Etapa 9b-4 (RF-16): explicación de solo lectura; no cambia la rutina. -->
      <app-explicacion-rutina [socioId]="r.socioId" [rutinaId]="r.id" />
      <a mat-flat-button class="principal" routerLink="/mi/entrenar"><mat-icon>play_arrow</mat-icon> Entrenar</a>
      <button mat-stroked-button type="button" class="secundario editar" (click)="abrirEditor(r)"><mat-icon>edit</mat-icon> Editar mi rutina</button>
    } @else {
      <div class="estado">
        <mat-icon>fitness_center</mat-icon>
        <span>No tenés una rutina vigente. Podés generarla desde <a routerLink="/mi">Hoy</a> o armarla vos.</span>
      </div>
      <button mat-stroked-button type="button" class="secundario armar" (click)="abrirEditor(null)"><mat-icon>edit_note</mat-icon> Armar mi rutina</button>
    }
  `,
  styles: `
    .titulo { font: var(--mat-sys-headline-small); margin: 4px 0 8px; }
    .meta { margin: 4px 0; color: var(--mat-sys-on-surface-variant); font: var(--mat-sys-body-medium); }
    .principal { width: 100%; height: 48px; margin-top: 12px; }
    .secundario { width: 100%; height: 44px; margin-top: 8px; }
  `,
})
export class MiRutina {
  private readonly api = inject(PrescripcionesApi);
  private readonly socioId = inject(AuthService).sesion()?.socioId ?? null;
  private readonly dialog = inject(MatDialog);

  readonly rutinas = signal<RutinaPendiente[]>([]);
  readonly cargando = signal(true);
  readonly error = signal<string | null>(null);
  readonly vigente = computed(() => rutinaVigente(this.rutinas()));
  readonly etiqueta = etiquetaEstado;

  constructor() {
    if (!this.socioId) {
      this.error.set('Tu cuenta no tiene una ficha de socio asociada.');
      this.cargando.set(false);
      return;
    }
    this.api.listar(this.socioId).subscribe({
      next: (r) => { this.rutinas.set(r); this.cargando.set(false); },
      error: (e) => { this.error.set(mensajeDeError(e)); this.cargando.set(false); },
    });
  }

  abrirEditor(base: RutinaPendiente | null): void {
    if (!this.socioId) return;
    const datos: RutinaEditorDatos = { socioId: this.socioId, base, esSocio: true };
    this.dialog.open(RutinaEditorDialog, { data: datos, width: '640px', maxWidth: '100vw' })
      .afterClosed().subscribe((nueva?: RutinaPendiente) => {
        if (nueva) this.rutinas.update((l) => [nueva, ...l]);
      });
  }
}
