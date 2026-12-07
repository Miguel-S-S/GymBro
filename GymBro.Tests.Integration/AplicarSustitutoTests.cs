using System.Net;
using System.Net.Http.Json;
using GymBro.Domain.Entities;
using GymBro.Domain.Enums;
using GymBro.Domain.Rules;
using Microsoft.EntityFrameworkCore;
using Xunit;

namespace GymBro.Tests.Integration
{
    /// <summary>
    /// Etapa 9b-3 (opción 1 aprobada el 28/11/2026): aplicar un sustituto es un ajuste más de la decisión Editada de la
    /// revisión humana. Escenario SINTETICO contra PostgreSQL descartable: G1 con revisión humana y solo mancuerna
    /// declarada; cada prueba crea su propia rutina pendiente para no depender del orden de ejecución.
    /// </summary>
    public class AplicarSustitutoTests : IClassFixture<AplicarSustitutoTests.Escenario>
    {
        private readonly Escenario _e;
        public AplicarSustitutoTests(Escenario e) { _e = e; }

        private static object Cuerpo(Guid linea, Guid ejercicio) =>
            new { decision = "Editada", comentario = "sustituto", ajustes = new[] { new { prescripcionEjercicioId = linea, ejercicioId = ejercicio } } };

        private Task<HttpResponseMessage> RevisarAsync(Guid rutina, object cuerpo, Usuario? quien = null) =>
            _e.Api.ClienteComo(quien ?? _e.Dueno).PostAsJsonAsync($"/api/revisiones/{rutina}", cuerpo);

        private async Task SinCambiosAsync(Guid rutina, Guid linea)
        {
            await _e.Api.ConDbAsync(async db =>
            {
                var p = await db.PrescripcionesEntrenamiento.IgnoreQueryFilters().Include(x => x.EjerciciosPrescritos).SingleAsync(x => x.Id == rutina);
                Assert.Equal(EstadoPrescripcion.PendienteRevision, p.Estado);
                Assert.False(p.EsModificada);
                Assert.Equal(_e.EjercicioActual, p.EjerciciosPrescritos.Single(l => l.Id == linea).EjercicioId);
            });
        }

        [Fact]
        public async Task El_dueno_aplica_un_sustituto_valido_y_la_rutina_queda_editada_y_auditada()
        {
            var (rutina, linea) = await _e.NuevaRutinaAsync();
            var r = await RevisarAsync(rutina, Cuerpo(linea, _e.SustitutoValido));
            Assert.True(r.StatusCode == HttpStatusCode.OK, $"{(int)r.StatusCode}: {await r.Content.ReadAsStringAsync()}");
            Assert.Contains("Press sintetico con mancuerna", await r.Content.ReadAsStringAsync());

            await _e.Api.ConDbAsync(async db =>
            {
                var p = await db.PrescripcionesEntrenamiento.IgnoreQueryFilters().Include(x => x.EjerciciosPrescritos).SingleAsync(x => x.Id == rutina);
                Assert.Equal(EstadoPrescripcion.Editada, p.Estado);
                Assert.True(p.EsModificada);
                var l = p.EjerciciosPrescritos.Single(x => x.Id == linea);
                Assert.Equal(_e.SustitutoValido, l.EjercicioId);
                Assert.NotNull(l.FechaModificacion);
                // La otra línea no se toca y no se agregan ni quitan líneas.
                Assert.Equal(2, p.EjerciciosPrescritos.Count);
                Assert.Contains(p.EjerciciosPrescritos, x => x.EjercicioId == _e.OtroDeLaRutina);

                var detalle = await db.AuditLogs.AsNoTracking()
                    .Where(a => a.Accion == "REVISION_RUTINA" && a.EntidadId == rutina.ToString()).Select(a => a.Detalle).SingleAsync();
                Assert.Contains("Editada; sustituciones: orden 1:", detalle);
                Assert.Contains($"{_e.EjercicioActual} -> {_e.SustitutoValido}", detalle);
            });
        }

        [Fact]
        public async Task Un_sustituto_junto_con_otros_ajustes_de_la_misma_linea_se_aplica_completo()
        {
            var (rutina, linea) = await _e.NuevaRutinaAsync();
            var cuerpo = new
            {
                decision = "Editada",
                ajustes = new[] { new { prescripcionEjercicioId = linea, ejercicioId = _e.SustitutoValido, seriesObjetivo = 4, repeticionesMinimas = 8, repeticionesMaximas = 10 } },
            };
            var r = await RevisarAsync(rutina, cuerpo);
            Assert.True(r.StatusCode == HttpStatusCode.OK, $"{(int)r.StatusCode}: {await r.Content.ReadAsStringAsync()}");
            var l = await _e.Leer(db => db.PrescripcionesEjercicios.IgnoreQueryFilters().AsNoTracking().SingleAsync(x => x.Id == linea));
            Assert.Equal(_e.SustitutoValido, l.EjercicioId);
            Assert.Equal(4, l.SeriesObjetivo);
            Assert.Equal(8, l.RepeticionesMinimas);
            Assert.Equal(10, l.RepeticionesMaximas);
        }

        [Fact]
        public async Task Sobre_el_protocolo_de_piernas_responde_400_sin_cambios()
        {
            var r = await RevisarAsync(_e.RutinaProtocolo, Cuerpo(_e.LineaProtocolo, _e.SustitutoValido));
            Assert.Equal(HttpStatusCode.BadRequest, r.StatusCode);
            Assert.Contains("protocolo de piernas", await r.Content.ReadAsStringAsync());
            var p = await _e.Leer(db => db.PrescripcionesEntrenamiento.IgnoreQueryFilters().Include(x => x.EjerciciosPrescritos).SingleAsync(x => x.Id == _e.RutinaProtocolo));
            Assert.Equal(EstadoPrescripcion.PendienteRevision, p.Estado);
            Assert.Equal(_e.EjercicioActual, p.EjerciciosPrescritos.Single().EjercicioId);
        }

        [Theory]
        [InlineData("otro-gimnasio", "no está disponible para el gimnasio del socio")]
        [InlineData("inactivo", "no está disponible para el gimnasio del socio")]
        [InlineData("inexistente", "no está disponible para el gimnasio del socio")]
        [InlineData("sin-equipamiento", "no tiene declarado el equipamiento")]
        [InlineData("ya-en-la-rutina", "ya está en la rutina")]
        public async Task Un_sustituto_no_admitido_responde_400_y_la_rutina_sigue_pendiente(string caso, string mensaje)
        {
            var ejercicio = caso switch
            {
                "otro-gimnasio" => _e.DeOtroGimnasio,
                "inactivo" => _e.Inactivo,
                "inexistente" => Guid.NewGuid(),
                "sin-equipamiento" => _e.ConBarra,
                _ => _e.OtroDeLaRutina,
            };
            var (rutina, linea) = await _e.NuevaRutinaAsync();
            var r = await RevisarAsync(rutina, Cuerpo(linea, ejercicio));
            Assert.Equal(HttpStatusCode.BadRequest, r.StatusCode);
            Assert.Contains(mensaje, await r.Content.ReadAsStringAsync());
            await SinCambiosAsync(rutina, linea);
        }

        [Fact]
        public async Task Un_sustituto_que_deja_la_rutina_fuera_de_los_limites_responde_400()
        {
            // La línea es de 3 a 5 repeticiones: con un ejercicio en segundos quedaría de 3 a 5 s (LIM-SEGUNDOS).
            var (rutina, linea) = await _e.NuevaRutinaAsync();
            var r = await RevisarAsync(rutina, Cuerpo(linea, _e.EnSegundos));
            Assert.Equal(HttpStatusCode.BadRequest, r.StatusCode);
            Assert.Contains("fuera de los límites", await r.Content.ReadAsStringAsync());
            await SinCambiosAsync(rutina, linea);
        }

        [Fact]
        public async Task Con_la_decision_aprobada_no_se_admite_un_sustituto()
        {
            var (rutina, linea) = await _e.NuevaRutinaAsync();
            var r = await RevisarAsync(rutina, new { decision = "Aprobada", ajustes = new[] { new { prescripcionEjercicioId = linea, ejercicioId = _e.SustitutoValido } } });
            Assert.Equal(HttpStatusCode.BadRequest, r.StatusCode);
            await SinCambiosAsync(rutina, linea);
        }

        [Fact]
        public async Task El_socio_no_puede_aplicar_un_sustituto_y_el_trainer_asignado_si()
        {
            var (rutina, linea) = await _e.NuevaRutinaAsync();
            Assert.Equal(HttpStatusCode.Forbidden, (await RevisarAsync(rutina, Cuerpo(linea, _e.SustitutoValido), _e.CuentaSocio)).StatusCode);
            await SinCambiosAsync(rutina, linea);

            var r = await RevisarAsync(rutina, Cuerpo(linea, _e.SustitutoValido), _e.TrainerAsignado);
            Assert.True(r.StatusCode == HttpStatusCode.OK, $"{(int)r.StatusCode}: {await r.Content.ReadAsStringAsync()}");
        }

        public class Escenario : IAsyncLifetime
        {
            public GymBroApiFactory Api { get; } = new();
            public Gimnasio G1 { get; } = new() { Nombre = "Aplicar sustituto 1", Codigo = "APSU-1", RequiereAprobacionRutinas = true };
            public Gimnasio G2 { get; } = new() { Nombre = "Aplicar sustituto 2", Codigo = "APSU-2" };
            public Guid SocioId { get; } = Guid.NewGuid();
            public Guid RutinaProtocolo { get; } = Guid.NewGuid();
            public Guid LineaProtocolo { get; } = Guid.NewGuid();
            public Guid EjercicioActual { get; } = Guid.NewGuid();
            public Guid OtroDeLaRutina { get; } = Guid.NewGuid();
            public Guid SustitutoValido { get; } = Guid.NewGuid();
            public Guid DeOtroGimnasio { get; } = Guid.NewGuid();
            public Guid Inactivo { get; } = Guid.NewGuid();
            public Guid ConBarra { get; } = Guid.NewGuid();
            public Guid EnSegundos { get; } = Guid.NewGuid();
            public Usuario Dueno { get; private set; } = null!;
            public Usuario TrainerAsignado { get; private set; } = null!;
            public Usuario CuentaSocio { get; private set; } = null!;

            public async Task<T> Leer<T>(Func<GymBro.Infrastructure.Persistence.GymBroDbContext, Task<T>> consulta)
            {
                T v = default!;
                await Api.ConDbAsync(async db => v = await consulta(db));
                return v;
            }

            /// <summary>Rutina pendiente nueva (no del protocolo) con dos líneas; devuelve la rutina y su primera línea.</summary>
            public async Task<(Guid Rutina, Guid Linea)> NuevaRutinaAsync()
            {
                var rutina = Guid.NewGuid();
                var linea = Guid.NewGuid();
                await Api.ConDbAsync(db =>
                {
                    db.PrescripcionesEntrenamiento.Add(new PrescripcionEntrenamiento
                    {
                        Id = rutina, SocioId = SocioId, OrigenGeneracion = "PRUEBA", Estado = EstadoPrescripcion.PendienteRevision, OrigenDatos = OrigenDatos.Sintetico,
                        EjerciciosPrescritos =
                        {
                            new PrescripcionEjercicio { Id = linea, PrescripcionEntrenamientoId = rutina, EjercicioId = EjercicioActual, Orden = 1, SeriesObjetivo = 3, RepeticionesMinimas = 3, RepeticionesMaximas = 5, RIRObjetivo = 2, DescansoObjetivoSegundos = 90 },
                            new PrescripcionEjercicio { PrescripcionEntrenamientoId = rutina, EjercicioId = OtroDeLaRutina, Orden = 2, SeriesObjetivo = 3, RepeticionesMinimas = 8, RepeticionesMaximas = 12, RIRObjetivo = 2, DescansoObjetivoSegundos = 90 },
                        },
                    });
                    return Task.CompletedTask;
                });
                return (rutina, linea);
            }

            public async Task InitializeAsync()
            {
                await Api.InitializeAsync();
                var socio = new Socio
                {
                    Id = SocioId, Nombre = "Marta", Apellido = "Sintetica", Email = "marta@aplicarsustituto.test", Genero = "F",
                    FechaNacimiento = new DateTime(1990, 1, 1, 0, 0, 0, DateTimeKind.Utc), GimnasioId = G1.Id,
                    Objetivo = ObjetivoEntrenamiento.Mantenimiento, Nivel = NivelExperiencia.Intermedio, OrigenDatos = OrigenDatos.Sintetico,
                    ConsentimientoDatosSaludFecha = DateTime.UtcNow,
                };
                Dueno = new Usuario { Email = "dueno@aplicarsustituto.test", NombreCompleto = "Dueno", Rol = RolUsuario.AdministradorGimnasio, GimnasioId = G1.Id, PasswordHash = "-" };
                TrainerAsignado = new Usuario { Email = "t1@aplicarsustituto.test", NombreCompleto = "T1", Rol = RolUsuario.Entrenador, GimnasioId = G1.Id, PasswordHash = "-" };
                CuentaSocio = new Usuario { Email = socio.Email, NombreCompleto = "Marta", Rol = RolUsuario.Socio, SocioId = socio.Id, PasswordHash = "-" };

                var mancuerna = CatalogoEquipamiento.IdDe(CatalogoEquipamiento.Mancuerna);
                Ejercicio Ej(Guid id, string nombre, Guid? gimnasio = null, TipoMedida medida = TipoMedida.Repeticiones, bool activo = true, Guid? equipamiento = null) => new()
                {
                    Id = id, Nombre = nombre, ZonaObjetivo = "Legs", MusculoPrincipal = "Cuadriceps", TipoEquipamientoId = equipamiento ?? mancuerna,
                    GimnasioId = gimnasio, Origen = gimnasio is null ? OrigenEjercicio.Proyecto : OrigenEjercicio.Gimnasio, TipoMedida = medida, Activo = activo,
                };

                await Api.ConDbAsync(db =>
                {
                    db.Gimnasios.AddRange(G1, G2);
                    db.Socios.Add(socio);
                    db.Usuarios.AddRange(Dueno, TrainerAsignado, CuentaSocio);
                    db.Asignaciones.Add(new AsignacionEntrenadorSocio { GimnasioId = G1.Id, EntrenadorUsuarioId = TrainerAsignado.Id, SocioId = socio.Id });
                    // G1 declara solo mancuerna: un ejercicio con barra no es factible en ese gimnasio.
                    db.EquipamientosGimnasio.Add(new EquipamientoGimnasio { GimnasioId = G1.Id, TipoEquipamientoId = mancuerna });
                    db.Ejercicios.AddRange(
                        Ej(EjercicioActual, "Sentadilla sintetica"),
                        Ej(OtroDeLaRutina, "Zancada sintetica"),
                        Ej(SustitutoValido, "Press sintetico con mancuerna"),
                        Ej(DeOtroGimnasio, "Intruso de G2", gimnasio: G2.Id),
                        Ej(Inactivo, "Ejercicio inactivo sintetico", activo: false),
                        Ej(ConBarra, "Sentadilla sintetica con barra", equipamiento: CatalogoEquipamiento.IdDe(CatalogoEquipamiento.Barra)),
                        Ej(EnSegundos, "Sentadilla isometrica sintetica", medida: TipoMedida.Segundos));
                    db.PrescripcionesEntrenamiento.Add(new PrescripcionEntrenamiento
                    {
                        Id = RutinaProtocolo, SocioId = socio.Id, OrigenGeneracion = "PROTOCOLO_PIERNAS_DETERMINISTA", Estado = EstadoPrescripcion.PendienteRevision,
                        ProtocoloCodigo = "PIERNAS", ProtocoloVersion = "piernas-1.0", NumeroGeneracion = 1, OrigenDatos = OrigenDatos.Sintetico,
                        EjerciciosPrescritos =
                        {
                            new PrescripcionEjercicio { Id = LineaProtocolo, PrescripcionEntrenamientoId = RutinaProtocolo, EjercicioId = EjercicioActual, Orden = 1, SeriesObjetivo = 3, RepeticionesMinimas = 8, RepeticionesMaximas = 12, RIRObjetivo = 2, DescansoObjetivoSegundos = 150, Rol = RolEjercicioProtocolo.Referencia, Grupo = GrupoMuscularPiernas.Cuadriceps },
                        },
                    });
                    return Task.CompletedTask;
                });
            }

            public async Task DisposeAsync() => await Api.DisposeAsync();
        }
    }
}
