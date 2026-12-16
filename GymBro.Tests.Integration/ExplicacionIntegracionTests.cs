using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using GymBro.Application.Services;
using GymBro.Domain.Entities;
using GymBro.Domain.Enums;
using GymBro.Domain.Exceptions;
using GymBro.Domain.Rules;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.TestHost;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;
using Xunit;

namespace GymBro.Tests.Integration
{
    /// <summary>Redactor falso de la 9b-4: devuelve el texto que la prueba le indica (o simula el modelo caído).</summary>
    public class GeneradorExplicacionesFalso : IGeneradorExplicaciones
    {
        public Func<PedidoExplicacion, string> Responder { get; set; } = _ => "{}";
        public bool Caido { get; set; }
        public PedidoExplicacion? Ultimo { get; private set; }

        public Task<RespuestaGenerador> GenerarAsync(PedidoExplicacion pedido)
        {
            Ultimo = pedido;
            if (Caido) throw new ServicioExternoNoDisponibleException("El modelo de lenguaje local no está disponible en este momento. Intente más tarde.");
            return Task.FromResult(new RespuestaGenerador("modelo-falso", Responder(pedido)));
        }
    }

    public class ApiConExplicacionesFalsas : GymBroApiFactory
    {
        public GeneradorExplicacionesFalso Generador { get; } = new();

        protected override void ConfigurarExtra(IWebHostBuilder builder) =>
            builder.ConfigureTestServices(s =>
            {
                s.RemoveAll<IGeneradorExplicaciones>();
                s.AddSingleton<IGeneradorExplicaciones>(Generador);
            });
    }

    /// <summary>
    /// Etapa 9b-4 (RF-16): GET /api/Socio/{socioId}/prescripciones/{prescripcionId}/explicacion contra PostgreSQL descartable
    /// (Testcontainers; requiere Docker) y con el redactor falso. Escenario SINTÉTICO: un gimnasio con Dueño, dos Personal
    /// Trainers (uno asignado), dos socios con una rutina cada uno, y un Dueño de otro gimnasio.
    /// </summary>
    public class ExplicacionIntegracionTests : IClassFixture<ExplicacionIntegracionTests.Escenario>
    {
        private readonly Escenario _e;
        public ExplicacionIntegracionTests(Escenario e) { _e = e; }

        public sealed record Linea(Guid LineaId, string Ejercicio, string Texto);
        public sealed record Explicacion(string Fuente, string? Modelo, string? MotivoPlantilla, string General, List<Linea> Lineas, string Aviso);

        private static string Url(Guid socio, Guid rutina) => $"/api/Socio/{socio}/prescripciones/{rutina}/explicacion";

        private static string Json(string general, IEnumerable<(string Id, string Texto)> lineas) =>
            JsonSerializer.Serialize(new { general, lineas = lineas.Select(l => new { lineaId = l.Id, texto = l.Texto }) });

        /// <summary>Respuesta válida del modelo: un texto por línea que solo usa números de los hechos.</summary>
        private static string Valida(PedidoExplicacion p) =>
            Json("Es una rutina de 2 ejercicios.", p.Hechos.Lineas.Select(l => (l.LineaId, $"{l.Ejercicio}: {l.Series} series.")));

        private async Task<Explicacion> PedirAsync(Usuario quien, Guid socio, Guid rutina)
        {
            var r = await _e.Api.ClienteComo(quien).GetAsync(Url(socio, rutina));
            Assert.True(r.StatusCode == HttpStatusCode.OK, $"{(int)r.StatusCode}: {await r.Content.ReadAsStringAsync()}");
            return (await r.Content.ReadFromJsonAsync<Explicacion>(new JsonSerializerOptions(JsonSerializerDefaults.Web)))!;
        }

        private async Task<HttpStatusCode> CodigoAsync(Usuario quien, Guid socio, Guid rutina) =>
            (await _e.Api.ClienteComo(quien).GetAsync(Url(socio, rutina))).StatusCode;

        [Fact]
        public async Task Con_el_modelo_disponible_y_una_respuesta_valida_la_fuente_es_el_modelo()
        {
            _e.Api.Generador.Caido = false;
            _e.Api.Generador.Responder = Valida;

            var x = await PedirAsync(_e.Dueno, _e.Socio.Id, _e.Rutina);

            Assert.Equal("modelo", x.Fuente);
            Assert.Equal("modelo-falso", x.Modelo);
            Assert.Null(x.MotivoPlantilla);
            Assert.Equal(2, x.Lineas.Count);
            Assert.Contains("Texto generado automáticamente", x.Aviso);
            // El modelo recibió solo hechos, sin datos de salud.
            var enviado = JsonSerializer.Serialize(_e.Api.Generador.Ultimo!.Hechos);
            foreach (var t in new[] { "IMC", "hipertens", "diabet", "rodilla", "lumbar" })
                Assert.DoesNotContain(t, enviado, StringComparison.OrdinalIgnoreCase);
        }

        [Fact]
        public async Task Sin_modelo_el_servicio_de_IA_da_503_y_se_responde_200_con_la_plantilla()
        {
            _e.Api.Generador.Caido = true;
            try
            {
                var x = await PedirAsync(_e.Dueno, _e.Socio.Id, _e.Rutina);
                Assert.Equal("plantilla", x.Fuente);
                Assert.Equal("modelo_no_disponible", x.MotivoPlantilla);
                Assert.Null(x.Modelo);
                Assert.Equal(2, x.Lineas.Count);
                Assert.All(x.Lineas, l => Assert.False(string.IsNullOrWhiteSpace(l.Texto)));
            }
            finally
            {
                _e.Api.Generador.Caido = false;
            }
        }

        [Fact]
        public async Task Un_ejercicio_ajeno_del_catalogo_descarta_la_respuesta_y_devuelve_la_plantilla()
        {
            _e.Api.Generador.Caido = false;
            _e.Api.Generador.Responder = p => Json("Rutina de 2 ejercicios.",
                p.Hechos.Lineas.Select(l => (l.LineaId, $"{l.Ejercicio}; podés sumar prensa sintetica de piernas.")));

            var x = await PedirAsync(_e.Dueno, _e.Socio.Id, _e.Rutina);

            Assert.Equal("plantilla", x.Fuente);
            Assert.Equal("G3", x.MotivoPlantilla);
        }

        [Fact]
        public async Task Un_numero_inventado_descarta_la_respuesta_por_G2()
        {
            _e.Api.Generador.Caido = false;
            _e.Api.Generador.Responder = p => Json("Rutina.", p.Hechos.Lineas.Select(l => (l.LineaId, $"{l.Ejercicio}: 9 series.")));

            var x = await PedirAsync(_e.Dueno, _e.Socio.Id, _e.Rutina);

            Assert.Equal("plantilla", x.Fuente);
            Assert.Equal("G2", x.MotivoPlantilla);
        }

        [Fact]
        public async Task La_explicacion_no_modifica_la_rutina_y_se_audita_sin_texto()
        {
            _e.Api.Generador.Caido = false;
            _e.Api.Generador.Responder = Valida;
            var x = await PedirAsync(_e.TrainerAsignado, _e.Socio.Id, _e.Rutina);

            await _e.Api.ConDbAsync(async db =>
            {
                var p = await db.PrescripcionesEntrenamiento.IgnoreQueryFilters().Include(r => r.EjerciciosPrescritos).SingleAsync(r => r.Id == _e.Rutina);
                Assert.Equal(EstadoPrescripcion.Aprobada, p.Estado);
                Assert.Equal(new[] { 3, 3 }, p.EjerciciosPrescritos.OrderBy(l => l.Orden).Select(l => l.SeriesObjetivo));
                Assert.Equal(new[] { 8, 10 }, p.EjerciciosPrescritos.OrderBy(l => l.Orden).Select(l => l.RepeticionesMinimas));

                var detalle = await db.AuditLogs.AsNoTracking()
                    .Where(a => a.Accion == "EXPLICACION_RUTINA" && a.EntidadId == _e.Rutina.ToString())
                    .OrderByDescending(a => a.Fecha).Select(a => a.Detalle).FirstAsync();
                Assert.Contains("fuente=modelo", detalle);
                Assert.DoesNotContain(x.General, detalle);
                Assert.All(x.Lineas, l => Assert.DoesNotContain(l.Texto, detalle));
            });
        }

        [Fact]
        public async Task El_Administrador_de_la_Plataforma_recibe_403()
        {
            Assert.Equal(HttpStatusCode.Forbidden, await CodigoAsync(_e.Plataforma, _e.Socio.Id, _e.Rutina));
        }

        [Fact]
        public async Task El_Dueno_de_otro_gimnasio_recibe_404()
        {
            Assert.Equal(HttpStatusCode.NotFound, await CodigoAsync(_e.DuenoOtroGimnasio, _e.Socio.Id, _e.Rutina));
        }

        [Fact]
        public async Task El_Socio_solo_ve_las_suyas()
        {
            _e.Api.Generador.Caido = false;
            _e.Api.Generador.Responder = Valida;
            Assert.Equal(HttpStatusCode.OK, await CodigoAsync(_e.CuentaSocio, _e.Socio.Id, _e.Rutina));
            Assert.Equal(HttpStatusCode.NotFound, await CodigoAsync(_e.CuentaSocio, _e.OtroSocio.Id, _e.RutinaOtroSocio));
            // Su propio socioId con la rutina de otro: no es de ese socio.
            Assert.Equal(HttpStatusCode.NotFound, await CodigoAsync(_e.CuentaSocio, _e.Socio.Id, _e.RutinaOtroSocio));
        }

        [Fact]
        public async Task El_Trainer_no_asignado_recibe_404_y_el_asignado_200()
        {
            _e.Api.Generador.Caido = false;
            _e.Api.Generador.Responder = Valida;
            Assert.Equal(HttpStatusCode.NotFound, await CodigoAsync(_e.TrainerNoAsignado, _e.Socio.Id, _e.Rutina));
            Assert.Equal(HttpStatusCode.OK, await CodigoAsync(_e.TrainerAsignado, _e.Socio.Id, _e.Rutina));
        }

        [Fact]
        public async Task Una_prescripcion_que_no_es_de_ese_socio_o_no_existe_da_404()
        {
            Assert.Equal(HttpStatusCode.NotFound, await CodigoAsync(_e.Dueno, _e.Socio.Id, _e.RutinaOtroSocio));
            Assert.Equal(HttpStatusCode.NotFound, await CodigoAsync(_e.Dueno, _e.Socio.Id, Guid.NewGuid()));
        }

        public class Escenario : IAsyncLifetime
        {
            public ApiConExplicacionesFalsas Api { get; } = new();
            public Gimnasio G1 { get; } = new() { Nombre = "Explicacion 1", Codigo = "EXPL-1" };
            public Gimnasio G2 { get; } = new() { Nombre = "Explicacion 2", Codigo = "EXPL-2" };
            public Socio Socio { get; private set; } = null!;
            public Socio OtroSocio { get; private set; } = null!;
            public Guid Rutina { get; } = Guid.NewGuid();
            public Guid RutinaOtroSocio { get; } = Guid.NewGuid();
            public Usuario Dueno { get; private set; } = null!;
            public Usuario DuenoOtroGimnasio { get; private set; } = null!;
            public Usuario TrainerAsignado { get; private set; } = null!;
            public Usuario TrainerNoAsignado { get; private set; } = null!;
            public Usuario CuentaSocio { get; private set; } = null!;
            public Usuario Plataforma { get; private set; } = null!;

            private static Socio NuevoSocio(string nombre, Guid gimnasio) => new()
            {
                Id = Guid.NewGuid(), Nombre = nombre, Apellido = "Sintetico", Email = $"{nombre.ToLowerInvariant()}@explicacion.test", Genero = "F",
                FechaNacimiento = new DateTime(1990, 1, 1, 0, 0, 0, DateTimeKind.Utc), GimnasioId = gimnasio,
                Objetivo = ObjetivoEntrenamiento.Mantenimiento, Nivel = NivelExperiencia.Intermedio, OrigenDatos = OrigenDatos.Sintetico,
                ConsentimientoDatosSaludFecha = DateTime.UtcNow,
            };

            public async Task InitializeAsync()
            {
                await Api.InitializeAsync();
                Socio = NuevoSocio("Lucia", G1.Id);
                OtroSocio = NuevoSocio("Marta", G1.Id);
                Dueno = new Usuario { Email = "dueno@explicacion.test", NombreCompleto = "Dueno", Rol = RolUsuario.AdministradorGimnasio, GimnasioId = G1.Id, PasswordHash = "-" };
                DuenoOtroGimnasio = new Usuario { Email = "dueno2@explicacion.test", NombreCompleto = "Dueno 2", Rol = RolUsuario.AdministradorGimnasio, GimnasioId = G2.Id, PasswordHash = "-" };
                TrainerAsignado = new Usuario { Email = "t1@explicacion.test", NombreCompleto = "T1", Rol = RolUsuario.Entrenador, GimnasioId = G1.Id, PasswordHash = "-" };
                TrainerNoAsignado = new Usuario { Email = "t2@explicacion.test", NombreCompleto = "T2", Rol = RolUsuario.Entrenador, GimnasioId = G1.Id, PasswordHash = "-" };
                CuentaSocio = new Usuario { Email = Socio.Email, NombreCompleto = "Lucia", Rol = RolUsuario.Socio, SocioId = Socio.Id, PasswordHash = "-" };
                Plataforma = new Usuario { Email = "plataforma@explicacion.test", NombreCompleto = "Plataforma", Rol = RolUsuario.SuperAdministrador, PasswordHash = "-" };

                var mancuerna = CatalogoEquipamiento.IdDe(CatalogoEquipamiento.Mancuerna);
                var sentadilla = Guid.NewGuid();
                var zancada = Guid.NewGuid();
                Ejercicio Ej(Guid id, string nombre) => new()
                {
                    Id = id, Nombre = nombre, ZonaObjetivo = "Legs", MusculoPrincipal = "Cuadriceps", TipoEquipamientoId = mancuerna,
                    Origen = OrigenEjercicio.Proyecto, TipoMedida = TipoMedida.Repeticiones,
                };

                PrescripcionEntrenamiento Rut(Guid id, Guid socioId) => new()
                {
                    Id = id, SocioId = socioId, OrigenGeneracion = "BASELINE_DETERMINISTA", Estado = EstadoPrescripcion.Aprobada, OrigenDatos = OrigenDatos.Sintetico,
                    // Observaciones con datos de salud: no deben salir hacia el modelo.
                    Observaciones = "Rutina baseline determinista (sin IA). Perfil: 34 años, género F, IMC Sobrepeso, objetivo Mantenimiento, hipertensión sí, diabetes no.",
                    EjerciciosPrescritos =
                    {
                        new PrescripcionEjercicio { PrescripcionEntrenamientoId = id, EjercicioId = sentadilla, Orden = 1, SeriesObjetivo = 3, RepeticionesMinimas = 8, RepeticionesMaximas = 12, RIRObjetivo = 2, DescansoObjetivoSegundos = 90 },
                        new PrescripcionEjercicio { PrescripcionEntrenamientoId = id, EjercicioId = zancada, Orden = 2, SeriesObjetivo = 3, RepeticionesMinimas = 10, RepeticionesMaximas = 12, RIRObjetivo = 2, DescansoObjetivoSegundos = 90 },
                    },
                };

                await Api.ConDbAsync(db =>
                {
                    db.Gimnasios.AddRange(G1, G2);
                    db.Socios.AddRange(Socio, OtroSocio);
                    db.Usuarios.AddRange(Dueno, DuenoOtroGimnasio, TrainerAsignado, TrainerNoAsignado, CuentaSocio, Plataforma);
                    db.Asignaciones.Add(new AsignacionEntrenadorSocio { GimnasioId = G1.Id, EntrenadorUsuarioId = TrainerAsignado.Id, SocioId = Socio.Id });
                    db.Ejercicios.AddRange(
                        Ej(sentadilla, "Sentadilla sintetica"),
                        Ej(zancada, "Zancada sintetica"),
                        Ej(Guid.NewGuid(), "Prensa sintetica de piernas"));
                    db.PrescripcionesEntrenamiento.Add(Rut(Rutina, Socio.Id));
                    db.PrescripcionesEntrenamiento.Add(Rut(RutinaOtroSocio, OtroSocio.Id));
                    return Task.CompletedTask;
                });
            }

            public async Task DisposeAsync() => await Api.DisposeAsync();
        }
    }
}
