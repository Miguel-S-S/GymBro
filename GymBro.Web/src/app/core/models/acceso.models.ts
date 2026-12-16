import { ViolacionLimite } from './alertas.models';
import { TipoMedida } from './ejercicio.models';

/** GymBro.Application.DTOs.Acceso.* */
export interface Gimnasio {
  id: string;
  nombre: string;
  codigo: string;
  requiereAprobacionRutinas: boolean;
  activo: boolean;
  fechaAlta: string;
}

export interface GimnasioCreate {
  nombre: string;
  duenoNombreCompleto: string;
  duenoEmail: string;
  duenoPassword: string;
  requiereAprobacionRutinas: boolean;
}

export interface Entrenador {
  id: string;
  nombreCompleto: string;
  email: string;
  activo: boolean;
}

export interface EntrenadorCreate {
  nombreCompleto: string;
  email: string;
  password: string;
}

export type EstadoSolicitud = 'Pendiente' | 'Aprobada' | 'Rechazada';

export interface SolicitudVinculacion {
  id: string;
  socioId: string;
  nombreSocio: string;
  dni: string;
  gimnasioId: string;
  estado: EstadoSolicitud;
  fechaAlta: string;
  motivo: string | null;
}

export interface RutinaEjercicio {
  /** Línea de la prescripción (PrescripcionEjercicio). */
  id: string;
  /** Ejercicio del catálogo: se usa para registrar la sesión vinculada. */
  ejercicioId: string;
  orden: number;
  ejercicio: string;
  seriesObjetivo: number;
  /** Con tipoMedida 'Segundos', repeticionesMinimas/Maximas son segundos (Etapa 9a-1). */
  repeticionesMinimas: number;
  repeticionesMaximas: number;
  /** Etapa 9a-1. Si falta, se asume 'Repeticiones'. */
  tipoMedida?: TipoMedida;
  rirObjetivo: number | null;
  descansoObjetivoSegundos: number;
  observaciones: string | null;
  /** Etapa 7d (opcionales): datos de la línea generada por el protocolo de piernas; null en las demás rutinas. */
  rol?: 'Referencia' | 'Variable' | null;
  grupo?: 'Cuadriceps' | 'Isquiotibiales' | 'Pantorrillas' | null;
  tempoExcentricoSeg?: number | null;
  /** Solo informativa: sale del historial del socio. */
  cargaSugeridaKg?: number | null;
}

/** Etapa 7d: limitación articular declarada (dato de salud). */
export type NivelLimitacion = 'SinLimitacion' | 'Moderada' | 'Alta';

export interface LimitacionesArticulares {
  rodilla: NivelLimitacion;
  lumbar: NivelLimitacion;
}

export interface RutinaPendiente {
  id: string;
  socioId: string;
  nombreSocio: string;
  origenGeneracion: string;
  observaciones: string | null;
  estado: string;
  fechaAlta: string;
  ejercicios: RutinaEjercicio[];
  /** Etapa 10a (R-LIM): violaciones de los límites duros; vacía si cumple. Opcional para respuestas anteriores. */
  advertenciasLimites?: ViolacionLimite[];
  /** Etapa 7d (opcionales): versión del protocolo y número de generación; null en las rutinas sin protocolo. */
  protocoloVersion?: string | null;
  numeroGeneracion?: number | null;
}

/** Etapa 9b-4 (RF-16): un texto explicativo por línea de la rutina. */
export interface ExplicacionLinea {
  lineaId: string;
  ejercicio: string;
  texto: string;
}

/**
 * Etapa 9b-4 (RF-16): contrato de GET /api/Socio/{socioId}/prescripciones/{prescripcionId}/explicacion. Describe decisiones
 * que ya tomó el motor; no cambia la rutina. `fuente` es "modelo" (redactado por el modelo local y verificado) o "plantilla"
 * (texto estándar determinista); en ese caso `motivoPlantilla` indica la guarda (G1 a G5) o "modelo_no_disponible".
 */
export interface ExplicacionPrescripcion {
  fuente: 'modelo' | 'plantilla';
  modelo?: string | null;
  motivoPlantilla?: string | null;
  general: string;
  lineas: ExplicacionLinea[];
  aviso: string;
}

/** Etapa 7c: una línea de una rutina armada a mano, en el orden en que se hace. */
export interface LineaRutinaManual {
  ejercicioId: string;
  seriesObjetivo: number;
  /** Segundos si el ejercicio se mide en segundos. */
  repeticionesMinimas: number;
  repeticionesMaximas: number;
  rirObjetivo: number | null;
  descansoObjetivoSegundos: number;
  observaciones?: string | null;
}

/** Etapa 7c: rutina armada a mano. Editar una rutina es armar una nueva a partir de ella (basadaEnPrescripcionId). */
export interface RutinaManualRequest {
  basadaEnPrescripcionId?: string | null;
  observaciones?: string | null;
  ejercicios: LineaRutinaManual[];
}

export type DecisionRevision = 'Aprobada' | 'Editada' | 'Rechazada';

export interface AjusteEjercicio {
  prescripcionEjercicioId: string;
  seriesObjetivo?: number;
  repeticionesMinimas?: number;
  repeticionesMaximas?: number;
  rirObjetivo?: number;
  descansoObjetivoSegundos?: number;
  observaciones?: string;
  /** Etapa 9b-3: ejercicio que reemplaza al de la línea (solo con la decisión Editada). */
  ejercicioId?: string;
}

export interface RevisarRutina {
  decision: DecisionRevision;
  comentario?: string;
  ajustes: AjusteEjercicio[];
}

export interface AuditLog {
  id: string;
  fecha: string;
  usuarioId: string | null;
  rol: string | null;
  gimnasioId: string | null;
  accion: string;
  entidad: string;
  entidadId: string | null;
  detalle: string | null;
}

/** Filtros opcionales de GET /api/auditoria. `desde` y `hasta` son fechas (yyyy-MM-dd); `hasta` es inclusiva. */
export interface FiltrosAuditoria {
  cantidad?: number;
  gimnasioId?: string;
  desde?: string;
  hasta?: string;
  accion?: string;
  entidad?: string;
}

/** Arma los parámetros de consulta omitiendo los vacíos; `hasta` se envía como el día siguiente (límite exclusivo en la API). */
export function paramsAuditoria(f: FiltrosAuditoria): Record<string, string | number> {
  const p: Record<string, string | number> = { cantidad: f.cantidad ?? 200 };
  if (f.gimnasioId) p['gimnasioId'] = f.gimnasioId;
  if (f.desde) p['desde'] = f.desde;
  if (f.hasta) {
    const d = new Date(`${f.hasta}T00:00:00`);
    d.setDate(d.getDate() + 1);
    const mm = String(d.getMonth() + 1).padStart(2, '0');
    const dd = String(d.getDate()).padStart(2, '0');
    p['hasta'] = `${d.getFullYear()}-${mm}-${dd}`;
  }
  if (f.accion?.trim()) p['accion'] = f.accion.trim();
  if (f.entidad?.trim()) p['entidad'] = f.entidad.trim();
  return p;
}