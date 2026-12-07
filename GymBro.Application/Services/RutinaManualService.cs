using GymBro.Application.DTOs;
using GymBro.Application.DTOs.Acceso;
using GymBro.Domain.Entities;
using GymBro.Domain.Enums;
using GymBro.Domain.Exceptions;
using GymBro.Domain.Repositories;
using GymBro.Domain.Rules;
using GymBro.Domain.Security;
using System.Text.Json;

namespace GymBro.Application.Services
{
    public interface IRutinaManualService
    {
        /// <summary>Arma una rutina a mano para el socio; queda aprobada por quien la arma y excluida del estudio.</summary>
        Task<RutinaPendienteDto> ArmarAsync(Guid socioId, RutinaManualRequest request);
    }

    /// <summary>
    /// Etapa 7c (aprobada el 19/11/2026): armado y edición de rutinas por el Personal Trainer asignado, el Dueño del
    /// gimnasio y el propio Socio.
    ///
    /// Decisiones: (1) la rutina queda Aprobada por quien la arma, con su traza de revisión, sin pasar por la política de
    /// revisión del gimnasio; (2) se marca <c>ExcluidaEstudio</c>, así no entra en los indicadores del protocolo; (3) editar
    /// es armar una rutina nueva a partir de otra, para no alterar la rutina anterior ni las sesiones que la referencian;
    /// (4) los valores imposibles se rechazan y los límites R-LIM advierten y quedan registrados sin bloquear, como en la
    /// revisión humana (decisión D3 de la Etapa 10a).
    /// </summary>
    public class RutinaManualService : IRutinaManualService
    {
        public const string Origen = "MANUAL";
        public const int MaximoEjercicios = 15;
        private const int LongitudMaximaObservaciones = 500;

        private readonly IBaselineRepository _repo;
        private readonly IEjercicioRepository _ejercicios;
        private readonly ISocioAccessService _acceso;
        private readonly IUsuarioActual _actual;
        private readonly IAuditService _audit;
        private readonly IValidadorPrescripcionService _validador;

        public RutinaManualService(IBaselineRepository repo, IEjercicioRepository ejercicios, ISocioAccessService acceso,
            IUsuarioActual actual, IAuditService audit, IValidadorPrescripcionService validador)
        {
            _repo = repo;
            _ejercicios = ejercicios;
            _acceso = acceso;
            _actual = actual;
            _audit = audit;
            _validador = validador;
        }

        public async Task<RutinaPendienteDto> ArmarAsync(Guid socioId, RutinaManualRequest request)
        {
            var usuarioId = _actual.UsuarioId ?? throw new AccesoDenegadoException();
            var socio = await _repo.GetSocioAsync(socioId)
                ?? throw new RecursoNoEncontradoException("Socio no encontrado.");
            await _acceso.AsegurarAccesoAsync(socioId);

            var lineas = request.Ejercicios ?? new List<LineaRutinaManualDto>();
            if (lineas.Count == 0)
                throw new ReglaNegocioException("Agregá al menos un ejercicio a la rutina.");
            if (lineas.Count > MaximoEjercicios)
                throw new ReglaNegocioException($"Una rutina admite hasta {MaximoEjercicios} ejercicios.");
            if (lineas.Select(l => l.EjercicioId).Distinct().Count() != lineas.Count)
                throw new ReglaNegocioException("Un ejercicio no puede repetirse en la rutina.");
            if ((request.Observaciones?.Length ?? 0) > LongitudMaximaObservaciones
                || lineas.Any(l => (l.Observaciones?.Length ?? 0) > LongitudMaximaObservaciones))
                throw new ReglaNegocioException($"Las observaciones admiten hasta {LongitudMaximaObservaciones} caracteres.");

            PrescripcionEntrenamiento? basada = null;
            if (request.BasadaEnPrescripcionId is Guid basadaId)
            {
                basada = (await _repo.GetPrescripcionesDeSocioAsync(socioId)).FirstOrDefault(p => p.Id == basadaId)
                    ?? throw new ReglaNegocioException("La rutina de partida no es de este socio.");
            }

            var factibles = socio.GimnasioId is Guid gid ? await _repo.GetTiposEquipamientoFactiblesAsync(gid) : null;

            var rutina = new PrescripcionEntrenamiento
            {
                SocioId = socioId,
                OrigenGeneracion = Origen,
                OrigenDatos = socio.OrigenDatos,
                ExcluidaEstudio = true,
                Observaciones = string.IsNullOrWhiteSpace(request.Observaciones) ? null : request.Observaciones.Trim(),
            };
            var paraValidar = new List<LineaPrescripcion>();
            var orden = 0;
            foreach (var l in lineas)
            {
                // El filtro global ya excluye inactivos, dados de baja y propios de otro gimnasio para quien llama.
                var ejercicio = await _ejercicios.GetByIdAsync(l.EjercicioId);
                if (ejercicio is null || (ejercicio.GimnasioId is Guid g && g != socio.GimnasioId))
                    throw new ReglaNegocioException("Un ejercicio elegido no está disponible para el gimnasio del socio.");
                if (factibles is not null && (ejercicio.TipoEquipamientoId is not Guid tipo || !factibles.Contains(tipo)))
                    throw new ReglaNegocioException($"El gimnasio no tiene declarado el equipamiento que necesita \"{ejercicio.Nombre}\".");

                // Mismas reglas que los CHECK de la base de datos (valores imposibles).
                if (l.SeriesObjetivo <= 0) throw new ReglaNegocioException("Las series deben ser mayores a 0.");
                if (l.RepeticionesMinimas <= 0 || l.RepeticionesMaximas < l.RepeticionesMinimas)
                    throw new ReglaNegocioException($"Rango inválido en \"{ejercicio.Nombre}\".");
                if (l.RIRObjetivo is < 0 or > 5) throw new ReglaNegocioException("El RIR debe estar entre 0 y 5.");
                if (l.DescansoObjetivoSegundos <= 0) throw new ReglaNegocioException("El descanso debe ser mayor a 0.");

                orden++;
                rutina.EjerciciosPrescritos.Add(new PrescripcionEjercicio
                {
                    PrescripcionEntrenamientoId = rutina.Id,
                    EjercicioId = ejercicio.Id,
                    Orden = orden,
                    SeriesObjetivo = l.SeriesObjetivo,
                    RepeticionesMinimas = l.RepeticionesMinimas,
                    RepeticionesMaximas = l.RepeticionesMaximas,
                    RIRObjetivo = l.RIRObjetivo,
                    DescansoObjetivoSegundos = l.DescansoObjetivoSegundos,
                    Observaciones = string.IsNullOrWhiteSpace(l.Observaciones) ? null : l.Observaciones.Trim(),
                });
                paraValidar.Add(new LineaPrescripcion(ejercicio.Id, orden, ejercicio.Nombre, l.SeriesObjetivo,
                    l.RepeticionesMinimas, l.RepeticionesMaximas, ejercicio.TipoMedida, l.RIRObjetivo, l.DescansoObjetivoSegundos));
            }

            // Aprobada por quien la arma: se deja la misma traza que una revisión humana.
            rutina.Estado = EstadoPrescripcion.PendienteRevision;
            var revision = rutina.Revisar(EstadoPrescripcion.Aprobada, usuarioId,
                $"Rutina armada a mano por {QuienArma(_actual.Rol)}: la aprueba quien la arma (Etapa 7c).");
            var violaciones = _validador.Validar(paraValidar, socio.Nivel);
            if (violaciones.Count > 0)
                revision.ViolacionesLimites = JsonSerializer.Serialize(violaciones.Select(v => new { codigo = v.Codigo, mensaje = v.Mensaje, orden = v.Orden }));
            rutina.Revisiones.Add(revision);

            await _repo.AddPrescripcionAsync(rutina);
            await _repo.SaveChangesAsync();
            await _audit.RegistrarAsync("RUTINA_MANUAL", nameof(PrescripcionEntrenamiento), rutina.Id.ToString(),
                $"Aprobada; rol={_actual.Rol}; ejercicios={rutina.EjerciciosPrescritos.Count}" +
                (basada is null ? string.Empty : $"; basada_en={basada.Id}") +
                (violaciones.Count == 0 ? string.Empty : $"; limites={string.Join(",", violaciones.Select(v => v.Codigo).Distinct())}"));

            var guardada = (await _repo.GetPrescripcionesDeSocioAsync(socioId)).First(p => p.Id == rutina.Id);
            var dto = RutinaMapeo.Mapear(guardada);
            dto.AdvertenciasLimites = violaciones.Select(v => new ViolacionLimiteDto { Codigo = v.Codigo, Mensaje = v.Mensaje, Orden = v.Orden }).ToList();
            return dto;
        }

        private static string QuienArma(RolUsuario? rol) => rol switch
        {
            RolUsuario.Socio => "el socio",
            RolUsuario.Entrenador => "el Personal Trainer",
            RolUsuario.AdministradorGimnasio => "el Dueño del gimnasio",
            _ => "el usuario",
        };
    }
}
