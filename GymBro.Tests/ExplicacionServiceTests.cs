using System.Text.Json;
using GymBro.Application.DTOs;
using GymBro.Application.DTOs.Acceso;
using GymBro.Application.Services;
using GymBro.Domain.Entities;
using GymBro.Domain.Enums;
using GymBro.Domain.Exceptions;
using GymBro.Domain.Repositories;
using GymBro.Domain.Rules;
using Xunit;

namespace GymBro.Tests
{
    /// <summary>
    /// Etapa 9b-4 (RF-16): ExplicacionPrescripcionService con dobles en memoria. Datos sintéticos de prueba.
    /// </summary>
    public class ExplicacionServiceTests
    {
        private static readonly Guid SocioId = Guid.Parse("11111111-1111-1111-1111-111111111111");
        private static readonly Guid OtroSocioId = Guid.Parse("22222222-2222-2222-2222-222222222222");

        private static PrescripcionEntrenamiento Rutina(Guid? socioId = null)
        {
            var sentadilla = new Ejercicio { Id = Guid.NewGuid(), Nombre = "Sentadilla con barra", ZonaObjetivo = "Legs", MusculoPrincipal = "Cuádriceps", Equipamiento = "Barbell" };
            var remo = new Ejercicio { Id = Guid.NewGuid(), Nombre = "Remo con mancuerna", ZonaObjetivo = "Back", MusculoPrincipal = "Dorsal", Equipamiento = "Dumbbell" };
            var p = new PrescripcionEntrenamiento
            {
                Id = Guid.NewGuid(), SocioId = socioId ?? SocioId, OrigenGeneracion = ExplicadorPrescripcion.OrigenBaseline, Estado = EstadoPrescripcion.Aprobada,
                // Observaciones con datos de salud: no deben llegar al modelo.
                Observaciones = "Rutina baseline determinista (sin IA). Perfil: 42 años, género F, IMC Sobrepeso, objetivo PerdidaPeso, hipertensión sí, diabetes sí.",
                Socio = new Socio { Id = socioId ?? SocioId, Objetivo = ObjetivoEntrenamiento.PerdidaPeso, Nivel = NivelExperiencia.Intermedio },
            };
            p.EjerciciosPrescritos.Add(new PrescripcionEjercicio { Id = Guid.NewGuid(), EjercicioId = sentadilla.Id, Ejercicio = sentadilla, Orden = 1, SeriesObjetivo = 3, RepeticionesMinimas = 8, RepeticionesMaximas = 12, RIRObjetivo = 2, DescansoObjetivoSegundos = 90 });
            p.EjerciciosPrescritos.Add(new PrescripcionEjercicio { Id = Guid.NewGuid(), EjercicioId = remo.Id, Ejercicio = remo, Orden = 2, SeriesObjetivo = 3, RepeticionesMinimas = 10, RepeticionesMaximas = 12, RIRObjetivo = 2, DescansoObjetivoSegundos = 90 });
            return p;
        }

        private sealed class Escenario
        {
            public PrescripcionEntrenamiento Rutina { get; } = ExplicacionServiceTests.Rutina();
            public GeneradorDoble Generador { get; } = new();
            public AuditoriaDoble Audit { get; } = new();
            public RegistroEventosDoble Eventos { get; } = new();
            public AccesoDoble Acceso { get; } = new();
            public EjerciciosDoble Ejercicios { get; } = new();

            public ExplicacionPrescripcionService Servicio() =>
                new(new PrescripcionesDoble(Rutina), Acceso, Generador, Ejercicios, Audit, Eventos, new ExplicacionConfig());

            /// <summary>Respuesta válida del modelo, construida con los identificadores reales de la rutina.</summary>
            public string RespuestaValida(string? textoLinea1 = null) => JsonSerializer.Serialize(new
            {
                general = "Es una rutina inicial de 2 ejercicios y 6 series.",
                lineas = Rutina.EjerciciosPrescritos.OrderBy(l => l.Orden).Select(l => new
                {
                    lineaId = l.Id.ToString(),
                    texto = l.Orden == 1 && textoLinea1 is not null ? textoLinea1 : $"{l.Ejercicio.Nombre}: {l.SeriesObjetivo} series.",
                }),
            });
        }

        [Fact]
        public async Task Con_una_respuesta_valida_la_fuente_es_el_modelo()
        {
            var e = new Escenario();
            e.Generador.Respuesta = e.RespuestaValida();

            var r = await e.Servicio().ObtenerAsync(SocioId, e.Rutina.Id);

            Assert.Equal("modelo", r.Fuente);
            Assert.Equal("modelo-falso", r.Modelo);
            Assert.Null(r.MotivoPlantilla);
            Assert.Equal("Es una rutina inicial de 2 ejercicios y 6 series.", r.General);
            Assert.Equal(2, r.Lineas.Count);
            Assert.Equal("Sentadilla con barra: 3 series.", r.Lineas[0].Texto);
            Assert.Equal(ExplicacionPrescripcionService.Aviso, r.Aviso);
        }

        [Fact]
        public async Task Sin_modelo_se_responde_con_la_plantilla()
        {
            var e = new Escenario();
            e.Generador.Caido = true;

            var r = await e.Servicio().ObtenerAsync(SocioId, e.Rutina.Id);

            Assert.Equal("plantilla", r.Fuente);
            Assert.Equal(ExplicacionPrescripcionService.MotivoModeloNoDisponible, r.MotivoPlantilla);
            Assert.Null(r.Modelo);
            Assert.Equal(2, r.Lineas.Count);
            Assert.All(r.Lineas, l => Assert.False(string.IsNullOrWhiteSpace(l.Texto)));
            Assert.Contains("3 series de 8 a 12 repeticiones", r.Lineas[0].Texto);
        }

        [Fact]
        public async Task Si_falla_una_guarda_se_devuelve_toda_la_plantilla_sin_mezclar_textos_del_modelo()
        {
            var e = new Escenario();
            e.Generador.Respuesta = e.RespuestaValida("Sentadilla con barra: 4 series."); // 4 series: número inventado (G2)

            var r = await e.Servicio().ObtenerAsync(SocioId, e.Rutina.Id);
            var plantilla = ExplicadorPrescripcion.Plantilla(ExplicadorPrescripcion.Construir(e.Rutina, ObjetivoEntrenamiento.PerdidaPeso, NivelExperiencia.Intermedio));

            Assert.Equal("plantilla", r.Fuente);
            Assert.Equal("G2", r.MotivoPlantilla);
            Assert.Equal(plantilla.General, r.General);
            Assert.Equal(plantilla.Lineas.Select(l => l.Texto), r.Lineas.Select(l => l.Texto));
            Assert.DoesNotContain("modelo", string.Join(" ", r.Lineas.Select(l => l.Texto)));
            Assert.Single(e.Eventos.Mensajes);
            Assert.Contains("G2", e.Eventos.Mensajes[0]);
        }

        [Fact]
        public async Task Un_ejercicio_ajeno_del_catalogo_descarta_la_respuesta_por_G3()
        {
            var e = new Escenario();
            e.Ejercicios.Nombres = new[] { "Sentadilla con barra", "Prensa de piernas" };
            e.Generador.Respuesta = e.RespuestaValida("Sentadilla con barra; también prensa de piernas.");

            var r = await e.Servicio().ObtenerAsync(SocioId, e.Rutina.Id);

            Assert.Equal("plantilla", r.Fuente);
            Assert.Equal("G3", r.MotivoPlantilla);
            // Las zonas consultadas son las de las líneas de la rutina.
            Assert.Equal(new[] { "Back", "Legs" }, e.Ejercicios.ZonasPedidas.OrderBy(z => z));
        }

        [Fact]
        public async Task La_auditoria_registra_EXPLICACION_RUTINA_sin_el_texto()
        {
            var e = new Escenario();
            e.Generador.Respuesta = e.RespuestaValida();

            var r = await e.Servicio().ObtenerAsync(SocioId, e.Rutina.Id);

            var (accion, entidad, id, detalle) = Assert.Single(e.Audit.Acciones);
            Assert.Equal("EXPLICACION_RUTINA", accion);
            Assert.Equal(nameof(PrescripcionEntrenamiento), entidad);
            Assert.Equal(e.Rutina.Id.ToString(), id);
            Assert.Contains("fuente=modelo", detalle);
            Assert.Contains("motivo_plantilla=-", detalle);
            Assert.DoesNotContain(r.General, detalle);
            Assert.All(r.Lineas, l => Assert.DoesNotContain(l.Texto, detalle));
        }

        [Fact]
        public async Task La_auditoria_de_una_plantilla_indica_el_motivo()
        {
            var e = new Escenario();
            e.Generador.Respuesta = "no es json";

            await e.Servicio().ObtenerAsync(SocioId, e.Rutina.Id);

            Assert.Contains("fuente=plantilla; motivo_plantilla=G1", Assert.Single(e.Audit.Acciones).Detalle);
        }

        [Fact]
        public async Task El_pedido_al_modelo_lleva_solo_hechos_y_ningun_dato_de_salud()
        {
            var e = new Escenario();
            e.Generador.Respuesta = e.RespuestaValida();

            await e.Servicio().ObtenerAsync(SocioId, e.Rutina.Id);

            var json = JsonSerializer.Serialize(e.Generador.Ultimo!.Hechos);
            foreach (var t in new[] { "IMC", "hipertens", "diabet", "sobrepeso", "rodilla", "lumbar", "años" })
                Assert.DoesNotContain(t, json, StringComparison.OrdinalIgnoreCase);
            Assert.Contains("pérdida de peso", json.Replace("\\u00E9", "é"), StringComparison.OrdinalIgnoreCase);
        }

        [Fact]
        public async Task La_prescripcion_de_otro_socio_da_404_y_no_se_llama_al_modelo()
        {
            var e = new Escenario();
            await Assert.ThrowsAsync<RecursoNoEncontradoException>(() => e.Servicio().ObtenerAsync(OtroSocioId, e.Rutina.Id));
            Assert.Null(e.Generador.Ultimo);
            Assert.Empty(e.Audit.Acciones);
        }

        [Fact]
        public async Task Una_prescripcion_inexistente_da_404()
        {
            var e = new Escenario();
            await Assert.ThrowsAsync<RecursoNoEncontradoException>(() => e.Servicio().ObtenerAsync(SocioId, Guid.NewGuid()));
        }

        [Fact]
        public async Task Sin_acceso_al_socio_no_se_lee_la_rutina_ni_se_llama_al_modelo()
        {
            var e = new Escenario();
            e.Acceso.Excepcion = new AccesoDenegadoException();
            await Assert.ThrowsAsync<AccesoDenegadoException>(() => e.Servicio().ObtenerAsync(SocioId, e.Rutina.Id));
            Assert.Null(e.Generador.Ultimo);
            Assert.Empty(e.Audit.Acciones);

            e.Acceso.Excepcion = new RecursoNoEncontradoException("Socio no encontrado.");
            await Assert.ThrowsAsync<RecursoNoEncontradoException>(() => e.Servicio().ObtenerAsync(SocioId, e.Rutina.Id));
        }

        // ---- Dobles ----

        private sealed class GeneradorDoble : IGeneradorExplicaciones
        {
            public string Respuesta { get; set; } = "{}";
            public bool Caido { get; set; }
            public PedidoExplicacion? Ultimo { get; private set; }
            public Task<RespuestaGenerador> GenerarAsync(PedidoExplicacion pedido)
            {
                Ultimo = pedido;
                if (Caido) throw new ServicioExternoNoDisponibleException("El modelo de lenguaje local no está disponible en este momento.");
                return Task.FromResult(new RespuestaGenerador("modelo-falso", Respuesta));
            }
        }

        private sealed class AccesoDoble : ISocioAccessService
        {
            public Exception? Excepcion { get; set; }
            public Task AsegurarAccesoAsync(Guid socioId) => Excepcion is null ? Task.CompletedTask : Task.FromException(Excepcion);
        }

        private sealed class AuditoriaDoble : IAuditService
        {
            public List<(string Accion, string Entidad, string? Id, string? Detalle)> Acciones { get; } = new();
            public Task RegistrarAsync(string accion, string entidad, string? entidadId = null, string? detalle = null)
            {
                Acciones.Add((accion, entidad, entidadId, detalle));
                return Task.CompletedTask;
            }
            public Task RegistrarEnGimnasioAsync(string accion, string entidad, string? entidadId, Guid? gimnasioId, string? detalle = null) => Task.CompletedTask;
            public Task<IEnumerable<AuditLogDto>> ConsultarAsync(int cantidad, Guid? gimnasioId, DateTime? desdeUtc = null,
                DateTime? hastaUtc = null, string? accion = null, string? entidad = null) => throw new NotSupportedException();
        }

        private sealed class PrescripcionesDoble : IPrescripcionEntrenamientoRepository
        {
            private readonly PrescripcionEntrenamiento _rutina;
            public PrescripcionesDoble(PrescripcionEntrenamiento rutina) { _rutina = rutina; }
            public Task<bool> ExistsAsync(Guid id) => throw new NotSupportedException();
            public Task<PrescripcionEntrenamiento?> GetByIdAsync(Guid id) => throw new NotSupportedException();
            public Task<IEnumerable<PrescripcionEntrenamiento>> GetPendientesDeRevisionAsync() => throw new NotSupportedException();
            public Task<PrescripcionEntrenamiento?> GetForRevisionAsync(Guid id) => Task.FromResult(id == _rutina.Id ? _rutina : null);
            public Task AddRevisionAsync(RevisionPrescripcion revision) => throw new NotSupportedException();
            public Task CambiarEjercicioAsync(PrescripcionEjercicio linea, Guid ejercicioId) => throw new NotSupportedException();
            public Task SaveChangesAsync() => throw new NotSupportedException();
        }

        private sealed class EjerciciosDoble : IEjercicioRepository
        {
            public IReadOnlyList<string> Nombres { get; set; } = Array.Empty<string>();
            public List<string> ZonasPedidas { get; } = new();
            public Task<IReadOnlyList<string>> GetNombresPorZonasAsync(IReadOnlyCollection<string> zonas)
            {
                ZonasPedidas.AddRange(zonas);
                return Task.FromResult(Nombres);
            }
            public Task<bool> ExistenTodosAsync(IEnumerable<Guid> ids) => throw new NotSupportedException();
            public Task<(IReadOnlyList<Ejercicio> Items, int Total)> GetPaginadoAsync(string? texto, string? zonaObjetivo, int omitir, int tomar,
                OrigenEjercicio? origen = null, AlcanceInactivos? inactivos = null) => throw new NotSupportedException();
            public Task<Ejercicio?> GetByIdAsync(Guid id, AlcanceInactivos? inactivos = null) => throw new NotSupportedException();
            public Task<IReadOnlyList<string>> GetZonasObjetivoAsync() => throw new NotSupportedException();
            public Task<Ejercicio?> GetParaGestionAsync(Guid id) => throw new NotSupportedException();
            public Task<IReadOnlyList<(Guid Id, string Nombre)>> GetNombresVisiblesAsync(Guid gimnasioId) => throw new NotSupportedException();
            public Task<bool> EnUsoPorPrescripcionVigenteAsync(Guid ejercicioId) => throw new NotSupportedException();
            public Task<IReadOnlyList<string>> GetPropiosActivosPorTiposAsync(Guid gimnasioId, IReadOnlyCollection<Guid> tipos) => throw new NotSupportedException();
            public Task<int> ContarPorTipoAsync(Guid tipoEquipamientoId) => throw new NotSupportedException();
            public Task ActualizarTextoEquipamientoAsync(Guid tipoEquipamientoId, string nombre) => throw new NotSupportedException();
            public Task AddAsync(Ejercicio ejercicio) => throw new NotSupportedException();
            public Task SaveChangesAsync() => throw new NotSupportedException();
        }
    }
}
