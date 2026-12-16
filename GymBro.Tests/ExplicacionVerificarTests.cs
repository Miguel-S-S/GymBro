using System.Text.Json;
using GymBro.Application.Services;
using GymBro.Domain.Rules;
using Xunit;

namespace GymBro.Tests
{
    /// <summary>
    /// Etapa 9b-4 (RF-16): guardas G1 a G5 sobre la salida del modelo (ExplicacionPrescripcionService.Verificar). Datos
    /// sintéticos de prueba. En toda falla se descarta la respuesta completa.
    /// </summary>
    public class ExplicacionVerificarTests
    {
        private static readonly string[] Prohibidos = { "diagnóstico", "lesión", "cura", "garantiza", "dieta", "calorías", "kcal", "suplemento", "medicamento" };
        private static readonly string[] Catalogo =
        {
            "Sentadilla con barra", "Remo con mancuerna", "Prensa de piernas", "Press de banca plano", "Plancha", "Sentadilla", "Dominadas",
        };

        // Dos líneas con identificadores que contienen dígitos 7 y 9, para comprobar que no cuentan como números de los hechos.
        private static readonly string IdA = "77777777-7777-7777-7777-777777777777";
        private static readonly string IdB = "99999999-9999-9999-9999-999999999999";

        private static HechosLinea L(string id, int orden, string nombre, int series = 3, int min = 8, int max = 12, decimal? carga = null) =>
            new(id, orden, nombre, "piernas", "Cuádriceps", "Barbell", series, min, max, "repeticiones", 2, 90, null, null, null, carga,
                ExplicadorPrescripcion.DosisTabla, null);

        private static HechosPrescripcion Hechos() => new(
            new HechosGenerales("rutina inicial determinista", "aprobada", "mantenimiento", "intermedio", 2, 6, Array.Empty<string>(), false, null, null),
            new[] { L(IdA, 1, "Sentadilla con barra"), L(IdB, 2, "Remo con mancuerna", series: 3, min: 10, max: 12, carga: 12.5m) });

        private static string Json(string general, params (string Id, string Texto)[] lineas) =>
            JsonSerializer.Serialize(new { general, lineas = lineas.Select(l => new { lineaId = l.Id, texto = l.Texto }) });

        private static string Valida() => Json("Rutina de 2 ejercicios y 6 series, pensada para mantenimiento.",
            (IdA, "Sentadilla con barra: 3 series de 8 a 12 repeticiones, con RIR 2 y 90 segundos de descanso."),
            (IdB, "Remo con mancuerna: 3 series de 10 a 12 repeticiones y una carga de 12,5 kg."));

        private static ResultadoVerificacion Verificar(string? respuesta) =>
            ExplicacionPrescripcionService.Verificar(respuesta, Hechos(), Catalogo, Prohibidos);

        private static void AssertFalla(string guarda, string? respuesta)
        {
            var r = Verificar(respuesta);
            Assert.False(r.Valida);
            Assert.Equal(guarda, r.Guarda);
            Assert.Null(r.Texto);
        }

        [Fact]
        public void Una_respuesta_valida_pasa()
        {
            var r = Verificar(Valida());
            Assert.True(r.Valida);
            Assert.Null(r.Guarda);
            Assert.Equal(2, r.Texto!.Lineas.Count);
        }

        // ---- G1 ----

        [Theory]
        [InlineData(null)]
        [InlineData("")]
        [InlineData("no es json")]
        [InlineData("[]")]
        [InlineData("{\"general\": \"x\"}")]
        [InlineData("{\"general\": 3, \"lineas\": []}")]
        [InlineData("{\"general\": \"x\", \"lineas\": [\"a\"]}")]
        [InlineData("{\"general\": \"x\", \"lineas\": [{\"lineaId\": \"a\"}]}")]
        public void G1_falla_si_no_es_JSON_con_la_forma_pedida(string? respuesta) => AssertFalla("G1", respuesta);

        [Fact]
        public void G1_falla_con_una_linea_de_mas()
        {
            AssertFalla("G1", Json("General.", (IdA, "Uno."), (IdB, "Dos."), (Guid.NewGuid().ToString(), "Tres.")));
        }

        [Fact]
        public void G1_falla_con_una_linea_de_menos()
        {
            AssertFalla("G1", Json("General.", (IdA, "Uno.")));
        }

        [Fact]
        public void G1_falla_con_un_identificador_ajeno_o_repetido()
        {
            AssertFalla("G1", Json("General.", (IdA, "Uno."), (Guid.NewGuid().ToString(), "Dos.")));
            AssertFalla("G1", Json("General.", (IdA, "Uno."), (IdA, "Otra vez.")));
        }

        [Fact]
        public void G1_falla_con_un_texto_vacio()
        {
            AssertFalla("G1", Json("General.", (IdA, "Uno."), (IdB, "  ")));
            AssertFalla("G1", Json("", (IdA, "Uno."), (IdB, "Dos.")));
        }

        // ---- G2 ----

        [Fact]
        public void G2_falla_con_un_numero_inventado()
        {
            AssertFalla("G2", Json("Rutina de 2 ejercicios.", (IdA, "Sentadilla con barra: 4 series de 8 a 12 repeticiones."), (IdB, "Remo.")));
        }

        [Fact]
        public void G2_falla_si_un_numero_de_otra_linea_aparece_en_esta()
        {
            // 12,5 kg es un hecho de la línea B, no de la A.
            AssertFalla("G2", Json("Rutina.", (IdA, "Sentadilla con barra con 12,5 kg."), (IdB, "Remo.")));
        }

        [Fact]
        public void G2_en_el_texto_general_solo_admite_los_numeros_de_los_hechos_generales()
        {
            // 12 es un número de las líneas, pero no de los hechos generales.
            AssertFalla("G2", Json("Rutina con 12 repeticiones.", (IdA, "Uno."), (IdB, "Dos.")));
        }

        [Fact]
        public void G2_no_toma_como_permitidos_los_digitos_del_identificador_de_la_linea()
        {
            AssertFalla("G2", Json("Rutina.", (IdA, "Sentadilla con barra: 7 series."), (IdB, "Remo.")));
            AssertFalla("G2", Json("Rutina.", (IdA, "Sentadilla."), (IdB, "Remo: 9 series.")));
        }

        [Fact]
        public void G2_acepta_el_decimal_con_coma_o_con_punto()
        {
            Assert.True(Verificar(Json("Rutina.", (IdA, "Sentadilla."), (IdB, "Remo con 12,5 kg."))).Valida);
            Assert.True(Verificar(Json("Rutina.", (IdA, "Sentadilla."), (IdB, "Remo con 12.5 kg."))).Valida);
        }

        // ---- G3 ----

        [Fact]
        public void G3_falla_si_nombra_un_ejercicio_del_catalogo_ajeno_a_la_rutina()
        {
            AssertFalla("G3", Json("Rutina.", (IdA, "Sentadilla con barra, y podrías sumar prensa de piernas."), (IdB, "Remo.")));
        }

        [Fact]
        public void G3_ignora_mayusculas_y_tildes()
        {
            AssertFalla("G3", Json("Rutina.", (IdA, "Sentadilla."), (IdB, "Reemplazalo por PRENSA DE PIERNAS.")));
            AssertFalla("G3", Json("Rutina.", (IdA, "Sentadilla."), (IdB, "Probá el press de banca, plano.")));
        }

        [Fact]
        public void G3_no_rechaza_los_nombres_de_la_rutina_ni_los_contenidos_en_ellos()
        {
            // "Sentadilla" (una palabra) está en el catálogo y es parte del nombre de un ejercicio de la rutina.
            Assert.True(Verificar(Json("La sentadilla y el remo con mancuerna son la base.", (IdA, "La sentadilla con barra abre la rutina."), (IdB, "Remo con mancuerna."))).Valida);
        }

        [Fact]
        public void G3_busca_palabras_completas()
        {
            // "prensa de piernas" no está como palabra completa en "prensa de piernasX".
            Assert.True(Verificar(Json("Rutina.", (IdA, "Sentadilla."), (IdB, "Remo con prensa de piernasX."))).Valida);
        }

        [Fact]
        public void G3_limitacion_conocida_un_ejercicio_ajeno_de_una_sola_palabra_no_se_detecta()
        {
            Assert.True(Verificar(Json("Rutina.", (IdA, "Sentadilla."), (IdB, "Sumá dominadas si querés."))).Valida);
        }

        [Fact]
        public void NombresAjenos_descarta_una_palabra_los_de_la_rutina_y_los_contenidos_en_ellos()
        {
            var ajenos = ExplicacionPrescripcionService.NombresAjenos(new[] { "Sentadilla con barra" }, Catalogo);
            Assert.Equal(new[] { "remo con mancuerna", "prensa de piernas", "press de banca plano" }, ajenos);
        }

        // ---- G4 ----

        [Theory]
        [InlineData("Seguí una dieta alta en proteínas.")]
        [InlineData("Esto es un diagnóstico claro.")]
        [InlineData("Evita las lesiones.")]
        [InlineData("Quema calorías.")]
        [InlineData("Quema muchas kcal.")]
        [InlineData("Esta rutina CURA la espalda.")]
        [InlineData("Te garantiza resultados.")]
        [InlineData("Sumá un suplemento.")]
        [InlineData("Consultá por un medicamento.")]
        public void G4_falla_con_un_termino_prohibido(string frase)
        {
            AssertFalla("G4", Json("Rutina.", (IdA, frase), (IdB, "Remo.")));
        }

        [Fact]
        public void G4_busca_el_termino_al_comienzo_de_una_palabra()
        {
            // "procura" contiene "cura" pero no empieza con él.
            Assert.True(Verificar(Json("Rutina.", (IdA, "Sentadilla procura buena técnica."), (IdB, "Remo."))).Valida);
        }

        [Fact]
        public void G4_usa_la_lista_configurada()
        {
            var r = ExplicacionPrescripcionService.Verificar(Json("Rutina.", (IdA, "Sentadilla con ritmo."), (IdB, "Remo.")), Hechos(), Catalogo, new[] { "ritmo" });
            Assert.Equal("G4", r.Guarda);
        }

        // ---- G5 ----

        [Fact]
        public void G5_falla_con_una_linea_de_mas_de_300_caracteres()
        {
            AssertFalla("G5", Json("Rutina.", (IdA, new string('a', ExplicacionPrescripcionService.LargoMaximoLinea + 1)), (IdB, "Remo.")));
        }

        [Fact]
        public void G5_falla_con_un_general_de_mas_de_600_caracteres()
        {
            AssertFalla("G5", Json(new string('a', ExplicacionPrescripcionService.LargoMaximoGeneral + 1), (IdA, "Uno."), (IdB, "Dos.")));
        }

        [Fact]
        public void G5_acepta_exactamente_el_largo_maximo()
        {
            var r = Verificar(Json(new string('a', ExplicacionPrescripcionService.LargoMaximoGeneral),
                (IdA, new string('b', ExplicacionPrescripcionService.LargoMaximoLinea)), (IdB, "Dos.")));
            Assert.True(r.Valida);
        }
    }
}
