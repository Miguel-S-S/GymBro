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
    /// Etapa 7c (aprobada el 19/11/2026): rutina armada a mano por el Personal Trainer asignado, el Dueño o el propio
    /// Socio. Queda aprobada por quien la arma, excluida del estudio, y editar es armar una nueva a partir de otra.
    /// Escenario SINTETICO contra PostgreSQL descartable: G1 con revisión humana obligatoria y solo mancuerna declarada.
    /// </summary>
    public class RutinaManualTests : IClassFixture<RutinaManualTests.Escenario>
    {
        private readonly Escenario _e;
        public RutinaManualTests(Escenario e) { _e = e; }

        public sealed record Advertencia(string Codigo, string Mensaje, int? Orden);
        public sealed record Linea(Guid Id, Guid EjercicioId, int Orden, string Ejercicio, string? Rol);
        public sealed record Rutina(Guid Id, string Estado, string OrigenGeneracion, List<Linea> Ejercicios, List<Advertencia> AdvertenciasLimites);

        private string Url(Guid? socio = null) => $"/api/Socio/{socio ?? _e.SocioId}/prescripciones/manual";

        private static object L(Guid ejercicio, int series = 3, int min = 8, int max = 12, int? rir = 2, int descanso = 90) =>
            new { ejercicioId = ejercicio, seriesObjetivo = series, repeticionesMinimas = min, repeticionesMaximas = max, rirObjetivo = rir, descansoObjetivoSegundos = descanso };

        private Task<HttpResponseMessage> ArmarAsync(Usuario quien, object cuerpo, Guid? socio = null) =>
            _e.Api.ClienteComo(quien).PostAsJsonAsync(Url(socio), cuerpo);

        private static async Task<Rutina> CreadaAsync(HttpResponseMessage r)
        {
            Assert.True(r.StatusCode == HttpStatusCode.Created, $"{(int)r.StatusCode}: {await r.Content.ReadAsStringAsync()}");
            return (await r.Content.ReadFromJsonAsync<Rutina>())!;
        }

        [Fact]
        public async Task El_dueno_arma_una_rutina_que_queda_aprobada_excluida_del_estudio_y_auditada()
        {
            var r = await CreadaAsync(await ArmarAsync(_e.Dueno, new { observaciones = "Rutina de prueba", ejercicios = new[] { L(_e.Sentadilla), L(_e.Press, rir: null) } }));
            Assert.Equal("Aprobada", r.Estado);
            Assert.Equal("MANUAL", r.OrigenGeneracion);
            Assert.Equal(new[] { _e.Sentadilla, _e.Press }, r.Ejercicios.OrderBy(l => l.Orden).Select(l => l.EjercicioId));
            Assert.Contains(r.Ejercicios, l => l.Ejercicio == "Press sintetico con mancuerna");
            Assert.Empty(r.AdvertenciasLimites);

            await _e.Api.ConDbAsync(async db =>
            {
                var p = await db.PrescripcionesEntrenamiento.IgnoreQueryFilters().Include(x => x.Revisiones).SingleAsync(x => x.Id == r.Id);
                Assert.True(p.ExcluidaEstudio);
                Assert.Equal(OrigenDatos.Sintetico, p.OrigenDatos);
                var revision = Assert.Single(p.Revisiones);
                Assert.Equal(EstadoPrescripcion.Aprobada, revision.Decision);
                Assert.Equal(_e.Dueno.Id, revision.RevisorUsuarioId);
                Assert.Contains("Dueño", revision.Comentario);

                var detalle = await db.AuditLogs.AsNoTracking().Where(a => a.Accion == "RUTINA_MANUAL" && a.EntidadId == r.Id.ToString())
                    .Select(a => a.Detalle).SingleAsync();
                Assert.Contains("ejercicios=2", detalle);
            });
        }

        [Fact]
        public async Task El_socio_edita_su_rutina_armando_una_nueva_sin_pasar_por_la_revision_del_gimnasio()
        {
            var original = await CreadaAsync(await ArmarAsync(_e.Dueno, new { ejercicios = new[] { L(_e.Sentadilla), L(_e.Zancada) } }));
            var editada = await CreadaAsync(await ArmarAsync(_e.CuentaSocio,
                new { basadaEnPrescripcionId = original.Id, ejercicios = new[] { L(_e.Sentadilla, series: 4), L(_e.Press) } }));
            Assert.Equal("Aprobada", editada.Estado);   // G1 exige revisión, pero la aprueba quien la arma
            Assert.NotEqual(original.Id, editada.Id);

            await _e.Api.ConDbAsync(async db =>
            {
                // La rutina de partida no cambia.
                var anterior = await db.PrescripcionesEntrenamiento.IgnoreQueryFilters().Include(x => x.EjerciciosPrescritos).SingleAsync(x => x.Id == original.Id);
                Assert.Equal(EstadoPrescripcion.Aprobada, anterior.Estado);
                Assert.Contains(anterior.EjerciciosPrescritos, l => l.EjercicioId == _e.Zancada && l.SeriesObjetivo == 3);
                var detalle = await db.AuditLogs.AsNoTracking().Where(a => a.Accion == "RUTINA_MANUAL" && a.EntidadId == editada.Id.ToString())
                    .Select(a => a.Detalle).SingleAsync();
                Assert.Contains($"basada_en={original.Id}", detalle);
                Assert.Contains("rol=Socio", detalle);
            });
        }

        [Fact]
        public async Task Autorizacion_trainer_asignado_si_no_asignado_y_otro_socio_404_plataforma_403()
        {
            var cuerpo = new { ejercicios = new[] { L(_e.Sentadilla) } };
            await CreadaAsync(await ArmarAsync(_e.TrainerAsignado, cuerpo));
            Assert.Equal(HttpStatusCode.NotFound, (await ArmarAsync(_e.TrainerNoAsignado, cuerpo)).StatusCode);
            Assert.Equal(HttpStatusCode.NotFound, (await ArmarAsync(_e.CuentaSocio, cuerpo, _e.OtroSocioId)).StatusCode);
            Assert.Equal(HttpStatusCode.Forbidden, (await ArmarAsync(_e.Plataforma, cuerpo)).StatusCode);
        }

        [Theory]
        [InlineData("vacia", "al menos un ejercicio")]
        [InlineData("repetido", "no puede repetirse")]
        [InlineData("otro-gimnasio", "no está disponible para el gimnasio del socio")]
        [InlineData("inactivo", "no está disponible para el gimnasio del socio")]
        [InlineData("sin-equipamiento", "no tiene declarado el equipamiento")]
        [InlineData("rir-imposible", "RIR debe estar entre 0 y 5")]
        [InlineData("rango-invalido", "Rango inválido")]
        [InlineData("partida-ajena", "no es de este socio")]
        public async Task Una_rutina_invalida_responde_400_y_no_se_guarda(string caso, string mensaje)
        {
            object cuerpo = caso switch
            {
                "vacia" => new { ejercicios = Array.Empty<object>() },
                "repetido" => new { ejercicios = new[] { L(_e.Sentadilla), L(_e.Sentadilla) } },
                "otro-gimnasio" => new { ejercicios = new[] { L(_e.DeOtroGimnasio) } },
                "inactivo" => new { ejercicios = new[] { L(_e.Inactivo) } },
                "sin-equipamiento" => new { ejercicios = new[] { L(_e.ConBarra) } },
                "rir-imposible" => new { ejercicios = new[] { L(_e.Sentadilla, rir: 6) } },
                "rango-invalido" => new { ejercicios = new[] { L(_e.Sentadilla, min: 12, max: 8) } },
                _ => new { basadaEnPrescripcionId = _e.RutinaOtroSocio, ejercicios = new[] { L(_e.Sentadilla) } },
            };
            var antes = await _e.Leer(db => db.PrescripcionesEntrenamiento.IgnoreQueryFilters().CountAsync(p => p.SocioId == _e.SocioId));
            var r = await ArmarAsync(_e.Dueno, cuerpo);
            Assert.Equal(HttpStatusCode.BadRequest, r.StatusCode);
            Assert.Contains(mensaje, await r.Content.ReadAsStringAsync());
            Assert.Equal(antes, await _e.Leer(db => db.PrescripcionesEntrenamiento.IgnoreQueryFilters().CountAsync(p => p.SocioId == _e.SocioId)));
        }

        [Fact]
        public async Task Los_limites_advierten_y_quedan_registrados_sin_bloquear()
        {
            // De 3 a 5 segundos en un ejercicio medido en segundos: debajo del mínimo de 5 s (LIM-SEGUNDOS).
            var r = await CreadaAsync(await ArmarAsync(_e.Dueno, new { ejercicios = new[] { L(_e.Isometrico, min: 3, max: 5) } }));
            Assert.Contains(r.AdvertenciasLimites, a => a.Codigo == ValidadorPrescripcion.Segundos);
            var registrado = await _e.Leer(db => db.RevisionesPrescripcion.AsNoTracking().Where(x => x.PrescripcionEntrenamientoId == r.Id)
                .Select(x => x.ViolacionesLimites).SingleAsync());
            Assert.Contains(ValidadorPrescripcion.Segundos, registrado);
        }

        [Fact]
        public async Task La_revision_muestra_rol_de_las_lineas_del_protocolo()
        {
            // Limitación L1 de la 7d: la pantalla de revisión no recibía rol, tempo ni carga sugerida.
            var r = await _e.Api.ClienteComo(_e.Dueno).GetAsync("/api/revisiones/pendientes");
            Assert.Equal(HttpStatusCode.OK, r.StatusCode);
            var pendientes = (await r.Content.ReadFromJsonAsync<List<Rutina>>())!;
            var protocolo = pendientes.Single(p => p.Id == _e.RutinaProtocolo);
            Assert.Equal("Referencia", Assert.Single(protocolo.Ejercicios).Rol);
            Assert.Contains("\"tempoExcentricoSeg\":3", await r.Content.ReadAsStringAsync());
        }

        public class Escenario : IAsyncLifetime
        {
            public GymBroApiFactory Api { get; } = new();
            public Gimnasio G1 { get; } = new() { Nombre = "Rutina manual 1", Codigo = "RMAN-1", RequiereAprobacionRutinas = true };
            public Gimnasio G2 { get; } = new() { Nombre = "Rutina manual 2", Codigo = "RMAN-2" };
            public Guid SocioId { get; } = Guid.NewGuid();
            public Guid OtroSocioId { get; } = Guid.NewGuid();
            public Guid RutinaOtroSocio { get; } = Guid.NewGuid();
            public Guid RutinaProtocolo { get; } = Guid.NewGuid();
            public Guid Sentadilla { get; } = Guid.NewGuid();
            public Guid Zancada { get; } = Guid.NewGuid();
            public Guid Press { get; } = Guid.NewGuid();
            public Guid Isometrico { get; } = Guid.NewGuid();
            public Guid DeOtroGimnasio { get; } = Guid.NewGuid();
            public Guid Inactivo { get; } = Guid.NewGuid();
            public Guid ConBarra { get; } = Guid.NewGuid();
            public Usuario Dueno { get; private set; } = null!;
            public Usuario TrainerAsignado { get; private set; } = null!;
            public Usuario TrainerNoAsignado { get; private set; } = null!;
            public Usuario CuentaSocio { get; private set; } = null!;
            public Usuario Plataforma { get; private set; } = null!;

            public async Task<T> Leer<T>(Func<GymBro.Infrastructure.Persistence.GymBroDbContext, Task<T>> consulta)
            {
                T v = default!;
                await Api.ConDbAsync(async db => v = await consulta(db));
                return v;
            }

            public async Task InitializeAsync()
            {
                await Api.InitializeAsync();
                Socio NuevoSocio(Guid id, string nombre) => new()
                {
                    Id = id, Nombre = nombre, Apellido = "Sintetica", Email = $"{nombre.ToLowerInvariant()}@rutinamanual.test", Genero = "F",
                    FechaNacimiento = new DateTime(1990, 1, 1, 0, 0, 0, DateTimeKind.Utc), GimnasioId = G1.Id,
                    Objetivo = ObjetivoEntrenamiento.Mantenimiento, Nivel = NivelExperiencia.Intermedio, OrigenDatos = OrigenDatos.Sintetico,
                };
                var socio = NuevoSocio(SocioId, "Rosa");
                var otro = NuevoSocio(OtroSocioId, "Elena");
                Dueno = new Usuario { Email = "dueno@rutinamanual.test", NombreCompleto = "Dueno", Rol = RolUsuario.AdministradorGimnasio, GimnasioId = G1.Id, PasswordHash = "-" };
                TrainerAsignado = new Usuario { Email = "t1@rutinamanual.test", NombreCompleto = "T1", Rol = RolUsuario.Entrenador, GimnasioId = G1.Id, PasswordHash = "-" };
                TrainerNoAsignado = new Usuario { Email = "t2@rutinamanual.test", NombreCompleto = "T2", Rol = RolUsuario.Entrenador, GimnasioId = G1.Id, PasswordHash = "-" };
                CuentaSocio = new Usuario { Email = socio.Email, NombreCompleto = "Rosa", Rol = RolUsuario.Socio, SocioId = socio.Id, PasswordHash = "-" };
                Plataforma = new Usuario { Email = "plataforma@rutinamanual.test", NombreCompleto = "Plataforma", Rol = RolUsuario.SuperAdministrador, PasswordHash = "-" };

                var mancuerna = CatalogoEquipamiento.IdDe(CatalogoEquipamiento.Mancuerna);
                Ejercicio Ej(Guid id, string nombre, Guid? gimnasio = null, TipoMedida medida = TipoMedida.Repeticiones, bool activo = true, Guid? equipamiento = null) => new()
                {
                    Id = id, Nombre = nombre, ZonaObjetivo = "Legs", MusculoPrincipal = "Cuadriceps", TipoEquipamientoId = equipamiento ?? mancuerna,
                    GimnasioId = gimnasio, Origen = gimnasio is null ? OrigenEjercicio.Proyecto : OrigenEjercicio.Gimnasio, TipoMedida = medida, Activo = activo,
                };

                await Api.ConDbAsync(db =>
                {
                    db.Gimnasios.AddRange(G1, G2);
                    db.Socios.AddRange(socio, otro);
                    db.Usuarios.AddRange(Dueno, TrainerAsignado, TrainerNoAsignado, CuentaSocio, Plataforma);
                    db.Asignaciones.Add(new AsignacionEntrenadorSocio { GimnasioId = G1.Id, EntrenadorUsuarioId = TrainerAsignado.Id, SocioId = socio.Id });
                    db.EquipamientosGimnasio.Add(new EquipamientoGimnasio { GimnasioId = G1.Id, TipoEquipamientoId = mancuerna });
                    db.Ejercicios.AddRange(
                        Ej(Sentadilla, "Sentadilla sintetica"),
                        Ej(Zancada, "Zancada sintetica"),
                        Ej(Press, "Press sintetico con mancuerna"),
                        Ej(Isometrico, "Sentadilla isometrica sintetica", medida: TipoMedida.Segundos),
                        Ej(DeOtroGimnasio, "Intruso de G2", gimnasio: G2.Id),
                        Ej(Inactivo, "Ejercicio inactivo sintetico", activo: false),
                        Ej(ConBarra, "Sentadilla sintetica con barra", equipamiento: CatalogoEquipamiento.IdDe(CatalogoEquipamiento.Barra)));
                    db.PrescripcionesEntrenamiento.Add(new PrescripcionEntrenamiento
                    {
                        Id = RutinaOtroSocio, SocioId = otro.Id, OrigenGeneracion = "PRUEBA", Estado = EstadoPrescripcion.Aprobada, OrigenDatos = OrigenDatos.Sintetico,
                        EjerciciosPrescritos = { new PrescripcionEjercicio { PrescripcionEntrenamientoId = RutinaOtroSocio, EjercicioId = Sentadilla, Orden = 1, SeriesObjetivo = 3, RepeticionesMinimas = 8, RepeticionesMaximas = 12, RIRObjetivo = 2, DescansoObjetivoSegundos = 90 } },
                    });
                    db.PrescripcionesEntrenamiento.Add(new PrescripcionEntrenamiento
                    {
                        Id = RutinaProtocolo, SocioId = otro.Id, OrigenGeneracion = "PROTOCOLO_PIERNAS_DETERMINISTA", Estado = EstadoPrescripcion.PendienteRevision,
                        ProtocoloCodigo = "PIERNAS", ProtocoloVersion = "piernas-1.0", NumeroGeneracion = 1, OrigenDatos = OrigenDatos.Sintetico,
                        EjerciciosPrescritos =
                        {
                            new PrescripcionEjercicio { PrescripcionEntrenamientoId = RutinaProtocolo, EjercicioId = Sentadilla, Orden = 1, SeriesObjetivo = 3, RepeticionesMinimas = 8, RepeticionesMaximas = 12, RIRObjetivo = 2, DescansoObjetivoSegundos = 150, Rol = RolEjercicioProtocolo.Referencia, Grupo = GrupoMuscularPiernas.Cuadriceps, TempoExcentricoSeg = 3 },
                        },
                    });
                    return Task.CompletedTask;
                });
            }

            public async Task DisposeAsync() => await Api.DisposeAsync();
        }
    }
}
