using System.Text.Json;
using GymBro.Domain.Entities;
using GymBro.Domain.Enums;
using GymBro.Domain.Rules;
using Xunit;

namespace GymBro.Tests
{
    /// <summary>
    /// Etapa 9b-4 (RF-16): hechos deterministas y plantilla de la explicación de la rutina. Datos sintéticos de prueba.
    /// Los textos de Observaciones copian el formato real de PrescripcionBaselineService y PrescripcionPiernasService.
    /// </summary>
    public class ExplicadorPrescripcionTests
    {
        private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

        private static Ejercicio Ej(string nombre, string zona = "Legs", TipoMedida tipo = TipoMedida.Repeticiones) => new()
        {
            Id = Guid.NewGuid(), Nombre = nombre, ZonaObjetivo = zona, MusculoPrincipal = "Cuádriceps", Equipamiento = "Barbell", TipoMedida = tipo,
        };

        private static PrescripcionEjercicio Linea(int orden, Ejercicio e, int series = 3, int min = 8, int max = 12, string? observaciones = null) => new()
        {
            Id = Guid.NewGuid(), EjercicioId = e.Id, Ejercicio = e, Orden = orden, SeriesObjetivo = series, RepeticionesMinimas = min,
            RepeticionesMaximas = max, RIRObjetivo = 2, DescansoObjetivoSegundos = 90, Observaciones = observaciones,
        };

        private static PrescripcionEntrenamiento Baseline(string observaciones, params PrescripcionEjercicio[] lineas)
        {
            var p = new PrescripcionEntrenamiento
            {
                Id = Guid.NewGuid(), OrigenGeneracion = ExplicadorPrescripcion.OrigenBaseline, Estado = EstadoPrescripcion.Aprobada,
                Observaciones = observaciones,
            };
            foreach (var l in lineas) p.EjerciciosPrescritos.Add(l);
            return p;
        }

        // Observaciones reales del baseline: incluyen IMC, hipertensión y diabetes (datos de salud que NO deben salir).
        private const string ObsBaseline =
            "Rutina baseline determinista (sin IA). Perfil: 42 años, género F, IMC Sobrepeso, objetivo PerdidaPeso, hipertensión sí, diabetes sí. " +
            "Zonas sin ejercicios en el catálogo, omitidas: Hombros, Core (la rutina quedó con 3). " +
            "Se usó el equipamiento declarado por el gimnasio. Orientación general del perfil: hidratación adecuada.";

        private static PrescripcionEntrenamiento Piernas()
        {
            var cuad = Ej("Sentadilla trasera"); var isq = Ej("Peso muerto rumano"); var pant = Ej("Elevación de talones de pie");
            var motivoVariable = JsonSerializer.Serialize(new MotivoSeleccion("piernas-1.0", 2, "Isquiotibiales", "Variable",
                new[] { Guid.NewGuid(), Guid.NewGuid(), Guid.NewGuid() }, 3, 1, Array.Empty<Guid>(),
                new[] { new ExclusionLimitacion(Guid.NewGuid(), "Rodilla", "Moderada", "Leve") },
                new[] { "R-LIM" }, true, null, null, "SIN_HISTORIAL"), Json);
            var motivoRef = JsonSerializer.Serialize(new MotivoSeleccion("piernas-1.0", 1, "Cuadriceps", "Referencia",
                new[] { cuad.Id }, 1, null, Array.Empty<Guid>(), Array.Empty<ExclusionLimitacion>(), Array.Empty<string>(),
                false, null, null, "CARGA_ACTUAL"), Json);
            var p = new PrescripcionEntrenamiento
            {
                Id = Guid.NewGuid(), OrigenGeneracion = ProtocoloPiernasConfig.OrigenGeneracion, ProtocoloCodigo = "PIERNAS",
                ProtocoloVersion = "piernas-1.0", NumeroGeneracion = 2, Estado = EstadoPrescripcion.Editada,
                Observaciones = "Rutina de piernas determinista (protocolo piernas-1.0, generación 2; sin IA): 3 ejercicios, 9 series. " +
                                "Parámetros provisionales, sin validación clínica: los revisa la Personal Trainer. " +
                                "Posiciones omitidas: 5 (Pantorrillas, Variable). Volumen reducido por alerta de seguridad vigente.",
                // El snapshot trae limitaciones articulares: nunca debe copiarse a los hechos.
                EntradaSnapshot = "{\"nivel\":\"Intermedio\",\"limitacionRodilla\":\"Moderada\",\"limitacionLumbar\":\"Leve\",\"fcReposo\":61}",
            };
            var a = Linea(1, cuad, 4, 6, 8); a.Rol = RolEjercicioProtocolo.Referencia; a.Grupo = GrupoMuscularPiernas.Cuadriceps;
            a.TempoExcentricoSeg = 3; a.CargaSugeridaKg = 62.5m; a.MotivoSeleccion = motivoRef;
            var b = Linea(2, isq, 3, 8, 10); b.Rol = RolEjercicioProtocolo.Variable; b.Grupo = GrupoMuscularPiernas.Isquiotibiales; b.MotivoSeleccion = motivoVariable;
            var c = Linea(3, pant, 2, 12, 15);
            foreach (var l in new[] { a, b, c }) p.EjerciciosPrescritos.Add(l);
            return p;
        }

        private static PrescripcionEntrenamiento Manual() =>
            new()
            {
                Id = Guid.NewGuid(), OrigenGeneracion = ExplicadorPrescripcion.OrigenManual, Estado = EstadoPrescripcion.Aprobada,
                EjerciciosPrescritos = { Linea(1, Ej("Prensa de piernas"), 3, 10, 12), Linea(2, Ej("Plancha", "Core", TipoMedida.Segundos), 2, 20, 40) },
            };

        // ---- Hechos deterministas ----

        [Fact]
        public void Los_hechos_del_baseline_son_deterministas_y_dan_el_origen_de_la_dosis()
        {
            var p = Baseline(ObsBaseline,
                Linea(1, Ej("Sentadilla con barra")),
                Linea(2, Ej("Remo con mancuerna", "Back"), observaciones: "Sin dosificación en el catálogo para la zona Espalda (Repeticiones): se usó 3 x 8-12 repeticiones."));

            var h1 = ExplicadorPrescripcion.Construir(p, ObjetivoEntrenamiento.PerdidaPeso, NivelExperiencia.Principiante);
            var h2 = ExplicadorPrescripcion.Construir(p, ObjetivoEntrenamiento.PerdidaPeso, NivelExperiencia.Principiante);

            Assert.Equal(JsonSerializer.Serialize(h1, Json), JsonSerializer.Serialize(h2, Json));
            Assert.Equal(ExplicadorPrescripcion.DosisTabla, h1.Lineas[0].OrigenDosis);
            Assert.Equal(ExplicadorPrescripcion.DosisPorDefecto, h1.Lineas[1].OrigenDosis);
            Assert.Equal(new[] { "Hombros", "Core" }, h1.General.ZonasOmitidas);
            Assert.True(h1.General.FiltroEquipamiento);
            Assert.Equal("pérdida de peso", h1.General.Objetivo);
            Assert.Equal("principiante", h1.General.Nivel);
            Assert.Equal("aprobada", h1.General.Estado);
            Assert.Equal(2, h1.General.CantidadEjercicios);
            Assert.Equal(6, h1.General.SeriesTotales);
            Assert.Equal("piernas", h1.Lineas[0].Zona);
            Assert.Equal("repeticiones", h1.Lineas[0].Unidad);
            Assert.Equal(90, h1.Lineas[0].DescansoSegundos);
        }

        [Fact]
        public void Los_hechos_del_protocolo_de_piernas_traen_rol_grupo_tempo_carga_y_motivo()
        {
            var h = ExplicadorPrescripcion.Construir(Piernas(), ObjetivoEntrenamiento.GananciaMuscular, NivelExperiencia.Intermedio);

            Assert.Equal("aprobada con ajustes del revisor", h.General.Estado);
            Assert.Equal("piernas-1.0", h.General.ProtocoloVersion);
            Assert.Equal(2, h.General.NumeroGeneracion);
            Assert.Equal(new[] { "posición 5 (Pantorrillas, variable)" }, h.General.ZonasOmitidas);
            var a = h.Lineas[0];
            Assert.Equal(ExplicadorPrescripcion.DosisProtocolo, a.OrigenDosis);
            Assert.Equal("referencia", a.Rol);
            Assert.Equal("Cuádriceps", a.Grupo);
            Assert.Equal(3, a.TempoExcentricoSeg);
            Assert.Equal(62.5m, a.CargaSugeridaKg);
            var b = h.Lineas[1];
            Assert.Equal("variable", b.Rol);
            Assert.Equal(2, b.Motivo!.PosicionEnRotacion);
            Assert.Equal(3, b.Motivo.CantidadCandidatos);
            Assert.True(b.Motivo.HuboExclusionesPorLimitacion);
            Assert.False(b.Motivo.HuboExclusionesPorEquipamiento);
            Assert.Null(h.Lineas[2].Motivo);
        }

        [Fact]
        public void Los_hechos_de_la_rutina_manual_indican_que_la_dosis_la_dio_quien_la_armo()
        {
            var h = ExplicadorPrescripcion.Construir(Manual(), ObjetivoEntrenamiento.Mantenimiento, NivelExperiencia.Avanzado);
            Assert.All(h.Lineas, l => Assert.Equal(ExplicadorPrescripcion.DosisManual, l.OrigenDosis));
            Assert.Equal("segundos", h.Lineas[1].Unidad);
            Assert.Empty(h.General.ZonasOmitidas);
            Assert.False(h.General.FiltroEquipamiento);
        }

        [Fact]
        public void Las_lineas_dadas_de_baja_no_entran_en_los_hechos()
        {
            var baja = Linea(2, Ej("Curl de bíceps", "Arms"));
            baja.FechaBaja = DateTime.UtcNow;
            var p = Baseline(string.Empty, Linea(1, Ej("Sentadilla")), baja);
            Assert.Single(ExplicadorPrescripcion.Construir(p, ObjetivoEntrenamiento.Mantenimiento, NivelExperiencia.Intermedio).Lineas);
        }

        [Fact]
        public void Los_hechos_y_la_plantilla_no_contienen_datos_de_salud()
        {
            string[] prohibidos =
            {
                "IMC", "hipertens", "diabet", "sobrepeso", "rodilla", "lumbar", "Moderada", "fcReposo", "limitacionRodilla", "orientación general", "hidrataci", "alerta",
            };
            foreach (var p in new[] { Baseline(ObsBaseline, Linea(1, Ej("Sentadilla con barra"))), Piernas(), Manual() })
            {
                var hechos = ExplicadorPrescripcion.Construir(p, ObjetivoEntrenamiento.PerdidaPeso, NivelExperiencia.Intermedio);
                var json = JsonSerializer.Serialize(hechos, Json);
                var plantilla = ExplicadorPrescripcion.Plantilla(hechos);
                var texto = plantilla.General + " " + string.Join(" ", plantilla.Lineas.Select(l => l.Texto));
                foreach (var t in prohibidos)
                {
                    Assert.DoesNotContain(t, json, StringComparison.OrdinalIgnoreCase);
                    Assert.DoesNotContain(t, texto, StringComparison.OrdinalIgnoreCase);
                }
            }
        }

        [Fact]
        public void La_exclusion_por_limitacion_se_menciona_solo_de_forma_generica()
        {
            var h = ExplicadorPrescripcion.Construir(Piernas(), ObjetivoEntrenamiento.Mantenimiento, NivelExperiencia.Intermedio);
            var texto = ExplicadorPrescripcion.Plantilla(h).Lineas[1].Texto;
            Assert.Contains("Se excluyeron ejercicios por una limitación registrada.", texto);
            Assert.DoesNotContain("Rodilla", texto, StringComparison.OrdinalIgnoreCase);
        }

        // ---- Plantilla ----

        [Fact]
        public void La_plantilla_se_produce_para_baseline_piernas_y_manual_con_un_texto_por_linea()
        {
            foreach (var p in new[] { Baseline(ObsBaseline, Linea(1, Ej("Sentadilla con barra")), Linea(2, Ej("Remo", "Back"))), Piernas(), Manual() })
            {
                var hechos = ExplicadorPrescripcion.Construir(p, ObjetivoEntrenamiento.Mantenimiento, NivelExperiencia.Intermedio);
                var t = ExplicadorPrescripcion.Plantilla(hechos);
                Assert.False(string.IsNullOrWhiteSpace(t.General));
                Assert.Equal(hechos.Lineas.Select(l => l.LineaId), t.Lineas.Select(l => l.LineaId));
                Assert.All(t.Lineas, l => Assert.False(string.IsNullOrWhiteSpace(l.Texto)));
                Assert.Contains($"{hechos.General.CantidadEjercicios} ejercicios", t.General);
            }
        }

        [Fact]
        public void La_plantilla_redacta_la_dosis_tal_como_esta_en_la_prescripcion()
        {
            var p = Baseline(string.Empty, Linea(1, Ej("Sentadilla con barra"), series: 3, min: 8, max: 12));
            var texto = ExplicadorPrescripcion.Plantilla(ExplicadorPrescripcion.Construir(p, ObjetivoEntrenamiento.Mantenimiento, NivelExperiencia.Intermedio)).Lineas[0].Texto;
            Assert.Contains("3 series de 8 a 12 repeticiones", texto);
            Assert.Contains("RIR 2", texto);
            Assert.Contains("90 segundos de descanso", texto);
        }

        // ---- Números permitidos (G2) ----

        [Fact]
        public void Los_numeros_permitidos_de_una_linea_son_los_de_sus_hechos_y_no_los_del_identificador()
        {
            var linea = Linea(1, Ej("Sentadilla"), series: 3, min: 8, max: 12);
            linea.Id = Guid.Parse("77777777-7777-7777-7777-777777777777");
            var h = ExplicadorPrescripcion.Construir(Baseline(string.Empty, linea), ObjetivoEntrenamiento.Mantenimiento, NivelExperiencia.Intermedio);

            var permitidos = ExplicadorPrescripcion.NumerosPermitidos(h.Lineas[0]);
            Assert.Contains(3m, permitidos);
            Assert.Contains(12m, permitidos);
            Assert.Contains(90m, permitidos);
            Assert.DoesNotContain(7m, permitidos);
            Assert.DoesNotContain(4m, permitidos);
        }

        [Fact]
        public void Numeros_lee_enteros_y_decimales_con_coma_o_punto()
        {
            Assert.Equal(new[] { 3m, 8m, 12m }, ExplicadorPrescripcion.Numeros("3 series de 8 a 12"));
            Assert.Equal(new[] { 62.5m, 12.5m }, ExplicadorPrescripcion.Numeros("62,5 kg y 12.5 kg"));
            Assert.Empty(ExplicadorPrescripcion.Numeros("sin números"));
        }
    }
}
