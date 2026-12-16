using GymBro.Application.DTOs.Acceso;
using GymBro.Application.Services;
using GymBro.Domain.Enums;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;

namespace GymBro.Api.Controllers
{
    /// <summary>
    /// Prescripciones de un socio. Generan y consultan: Dueño de Gimnasio, Personal Trainer asignado y el propio Socio.
    /// El Administrador de la Plataforma no tiene acceso (datos de salud).
    /// </summary>
    [ApiController]
    [Route("api/Socio/{socioId:guid}/prescripciones")]
    [Authorize(Roles = Roles.AdministradorGimnasio + "," + Roles.Entrenador + "," + Roles.Socio)]
    public class PrescripcionesController : ControllerBase
    {
        private readonly IPrescripcionBaselineService _baseline;
        private readonly IPrescripcionPiernasService _piernas;
        private readonly IRutinaManualService _manual;
        private readonly IExplicacionPrescripcionService _explicacion;

        public PrescripcionesController(IPrescripcionBaselineService baseline, IPrescripcionPiernasService piernas,
            IRutinaManualService manual, IExplicacionPrescripcionService explicacion)
        {
            _baseline = baseline;
            _piernas = piernas;
            _manual = manual;
            _explicacion = explicacion;
        }

        /// <summary>
        /// Historial de rutinas del socio, la más reciente primero. Etapa 7d: incluye los campos aditivos del protocolo
        /// de piernas por línea (rol, grupo, tempo y carga sugerida); el resto del contenido no cambia.
        /// </summary>
        [HttpGet]
        public async Task<IActionResult> Listar(Guid socioId) => Ok(await _piernas.ListarDeSocioAsync(socioId));

        /// <summary>Genera la rutina baseline determinista (4 a 6 ejercicios) a partir del perfil y la última medición.</summary>
        [HttpPost("baseline")]
        public async Task<IActionResult> GenerarBaseline(Guid socioId)
        {
            var rutina = await _baseline.GenerarAsync(socioId);
            return Created($"api/Socio/{socioId}/prescripciones", rutina);
        }

        /// <summary>
        /// Etapa 7d: genera la rutina de piernas determinista del protocolo (hasta 6 ejercicios de la lista curada), con
        /// la dosis según el perfil, el historial y las alertas vigentes. Parámetros provisionales, sin validación clínica.
        /// </summary>
        [HttpPost("piernas")]
        public async Task<IActionResult> GenerarPiernas(Guid socioId)
        {
            var rutina = await _piernas.GenerarAsync(socioId);
            return Created($"api/Socio/{socioId}/prescripciones", rutina);
        }

        /// <summary>
        /// Etapa 9b-4 (RF-16): explicación de la rutina. Describe decisiones que ya tomó el motor; no cambia ningún valor ni
        /// se guarda. La redacta el modelo local si está disponible y pasa las guardas; si no, es una plantilla determinista.
        /// El Administrador de la Plataforma no tiene acceso (datos de salud).
        /// </summary>
        [HttpGet("{prescripcionId:guid}/explicacion")]
        public async Task<IActionResult> Explicar(Guid socioId, Guid prescripcionId) =>
            Ok(await _explicacion.ObtenerAsync(socioId, prescripcionId));

        /// <summary>
        /// Etapa 7c: rutina armada a mano (también para editar una existente, que se toma como punto de partida). Queda
        /// aprobada por quien la arma (Personal Trainer asignado, Dueño o el propio Socio) y excluida del estudio.
        /// </summary>
        [HttpPost("manual")]
        public async Task<IActionResult> ArmarManual(Guid socioId, [FromBody] RutinaManualRequest request)
        {
            var rutina = await _manual.ArmarAsync(socioId, request);
            return Created($"api/Socio/{socioId}/prescripciones", rutina);
        }
    }
}
