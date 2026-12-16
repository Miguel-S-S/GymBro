using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using GymBro.Domain.Entities;
using GymBro.Domain.Enums;

namespace GymBro.Domain.Rules
{
    /// <summary>Etapa 9b-4 (RF-16): motivo de selección de una línea, resumido sin datos de salud.</summary>
    public sealed record MotivoLinea(
        int? Posicion,
        int? PosicionEnRotacion,
        int? CantidadCandidatos,
        bool HuboExclusionesPorLimitacion,
        bool HuboExclusionesPorEquipamiento);

    /// <summary>
    /// Hechos de una línea de la rutina. Son los únicos datos que ve el modelo de lenguaje. El descanso va siempre en
    /// segundos. No incluyen datos de salud (IMC, hipertensión, diabetes ni nivel de limitación articular).
    /// </summary>
    public sealed record HechosLinea(
        string LineaId,
        int Orden,
        string Ejercicio,
        string? Zona,
        string? MusculoPrincipal,
        string? Equipamiento,
        int Series,
        int Minimo,
        int Maximo,
        string Unidad,
        int? Rir,
        int DescansoSegundos,
        string? Rol,
        string? Grupo,
        int? TempoExcentricoSeg,
        decimal? CargaSugeridaKg,
        string OrigenDosis,
        MotivoLinea? Motivo);

    public sealed record HechosGenerales(
        string Origen,
        string Estado,
        string Objetivo,
        string Nivel,
        int CantidadEjercicios,
        int SeriesTotales,
        IReadOnlyList<string> ZonasOmitidas,
        bool FiltroEquipamiento,
        string? ProtocoloVersion,
        int? NumeroGeneracion);

    public sealed record HechosPrescripcion(HechosGenerales General, IReadOnlyList<HechosLinea> Lineas);

    public sealed record TextoLinea(string LineaId, string Texto);

    public sealed record TextoExplicacion(string General, IReadOnlyList<TextoLinea> Lineas);

    /// <summary>
    /// Etapa 9b-4 (RF-16): explicación de una rutina. Función pura en dos partes: <see cref="Construir"/> arma los hechos
    /// deterministas a partir de la prescripción ya generada (no decide ni cambia ningún valor) y <see cref="Plantilla"/>
    /// los redacta con frases fijas. La plantilla es siempre la respuesta de respaldo: sin modelo, con el modelo caído o
    /// con una salida que no pasa las guardas.
    /// </summary>
    public static class ExplicadorPrescripcion
    {
        // Valores de PrescripcionEntrenamiento.OrigenGeneracion (los define la capa de aplicación; se repiten aquí como
        // texto para que el dominio no dependa de ella).
        public const string OrigenBaseline = "BASELINE_DETERMINISTA";
        public const string OrigenManual = "MANUAL";

        public const string DosisTabla = "la tabla de dosificación del catálogo";
        public const string DosisPorDefecto = "la dosis por defecto (el catálogo no tenía dosificación para esa zona)";
        public const string DosisProtocolo = "la configuración del protocolo de piernas";
        public const string DosisManual = "la indicación de quien armó la rutina";

        private const string PrefijoSinDosificacion = "Sin dosificación en el catálogo";

        private static readonly Dictionary<string, string> Zonas = new(StringComparer.OrdinalIgnoreCase)
        {
            ["legs"] = "piernas", ["back"] = "espalda", ["chest"] = "pecho", ["shoulders"] = "hombros", ["shoulder"] = "hombros",
            ["arms"] = "brazos", ["upper arms"] = "brazos", ["forearms"] = "antebrazos", ["forearm"] = "antebrazos",
            ["abs"] = "abdominales", ["waist"] = "cintura", ["hips"] = "caderas", ["core"] = "core",
        };

        private static readonly Regex ZonasSinEjercicios = new(@"omitidas: (?<z>.+?) \(la rutina quedó", RegexOptions.Compiled);
        private static readonly Regex ZonasPorEquipamiento = new(@"Zonas omitidas por equipamiento \([^)]*\): (?<z>.+?) \(la rutina quedó", RegexOptions.Compiled);
        private static readonly Regex PosicionesOmitidas = new(@"(?<n>\d+) \((?<g>[^,)]+), (?<r>[^)]+)\)", RegexOptions.Compiled);

        /// <summary>
        /// Hechos de la prescripción. <paramref name="objetivo"/> y <paramref name="nivel"/> salen del perfil del socio
        /// (Socio.Objetivo y Socio.Nivel). Nunca se copian al resultado las Observaciones de la prescripción ni el
        /// snapshot de entradas, porque pueden contener datos de salud: solo se leen para detectar zonas omitidas y el
        /// uso del filtro de equipamiento. Las líneas con baja lógica se ignoran.
        /// </summary>
        public static HechosPrescripcion Construir(PrescripcionEntrenamiento prescripcion, ObjetivoEntrenamiento objetivo, NivelExperiencia nivel)
        {
            var lineas = prescripcion.EjerciciosPrescritos.Where(l => l.FechaBaja == null).OrderBy(l => l.Orden).ToList();
            var observaciones = prescripcion.Observaciones ?? string.Empty;
            var esProtocolo = prescripcion.ProtocoloCodigo is not null || prescripcion.OrigenGeneracion == ProtocoloPiernasConfig.OrigenGeneracion;
            var esManual = prescripcion.OrigenGeneracion == OrigenManual;

            var hechosLineas = lineas.Select(l => HechosDeLinea(l, esProtocolo, esManual)).ToList();
            var filtroEquipamiento = observaciones.Contains("equipamiento declarado por el gimnasio", StringComparison.OrdinalIgnoreCase)
                                     || ZonasPorEquipamiento.IsMatch(observaciones);

            var general = new HechosGenerales(
                Origen: TextoOrigen(prescripcion.OrigenGeneracion, esProtocolo),
                Estado: TextoEstado(prescripcion.Estado),
                Objetivo: TextoObjetivo(objetivo),
                Nivel: TextoNivel(nivel),
                CantidadEjercicios: hechosLineas.Count,
                SeriesTotales: hechosLineas.Sum(h => h.Series),
                ZonasOmitidas: ZonasOmitidasDe(observaciones, esProtocolo),
                FiltroEquipamiento: filtroEquipamiento,
                ProtocoloVersion: prescripcion.ProtocoloVersion,
                NumeroGeneracion: prescripcion.NumeroGeneracion);
            return new HechosPrescripcion(general, hechosLineas);
        }

        private static HechosLinea HechosDeLinea(PrescripcionEjercicio l, bool esProtocolo, bool esManual)
        {
            var ejercicio = l.Ejercicio;
            var segundos = (ejercicio?.TipoMedida ?? TipoMedida.Repeticiones) == TipoMedida.Segundos;
            var origenDosis = esManual ? DosisManual
                : esProtocolo ? DosisProtocolo
                : (l.Observaciones?.StartsWith(PrefijoSinDosificacion, StringComparison.Ordinal) == true ? DosisPorDefecto : DosisTabla);
            return new HechosLinea(
                LineaId: l.Id.ToString(),
                Orden: l.Orden,
                Ejercicio: ejercicio?.Nombre ?? string.Empty,
                Zona: TextoZona(ejercicio?.ZonaObjetivo),
                MusculoPrincipal: Vacio(ejercicio?.MusculoPrincipal),
                Equipamiento: Vacio(ejercicio?.Equipamiento),
                Series: l.SeriesObjetivo,
                Minimo: l.RepeticionesMinimas,
                Maximo: l.RepeticionesMaximas,
                Unidad: segundos ? "segundos" : "repeticiones",
                Rir: l.RIRObjetivo,
                DescansoSegundos: l.DescansoObjetivoSegundos,
                Rol: l.Rol switch { RolEjercicioProtocolo.Referencia => "referencia", RolEjercicioProtocolo.Variable => "variable", _ => null },
                Grupo: l.Grupo is GrupoMuscularPiernas g ? PlanificadorPiernas.NombreGrupo(g) : null,
                TempoExcentricoSeg: l.TempoExcentricoSeg is short t ? t : null,
                CargaSugeridaKg: l.CargaSugeridaKg,
                OrigenDosis: origenDosis,
                Motivo: LeerMotivo(l.MotivoSeleccion));
        }

        /// <summary>Lee el JSON de motivo_seleccion sin fallar: si no es interpretable, la línea queda sin motivo.</summary>
        private static MotivoLinea? LeerMotivo(string? json)
        {
            if (string.IsNullOrWhiteSpace(json)) return null;
            try
            {
                using var doc = JsonDocument.Parse(json);
                if (doc.RootElement.ValueKind != JsonValueKind.Object) return null;
                var raiz = doc.RootElement;
                int? posicion = Entero(raiz, "posicion");
                int? indice = Entero(raiz, "indiceRotacion");
                return new MotivoLinea(
                    Posicion: posicion,
                    PosicionEnRotacion: indice is int i ? i + 1 : null,
                    CantidadCandidatos: Entero(raiz, "cantidadCandidatos"),
                    HuboExclusionesPorLimitacion: ArregloNoVacio(raiz, "excluidosPorLimitacion"),
                    HuboExclusionesPorEquipamiento: ArregloNoVacio(raiz, "excluidosPorEquipamiento"));
            }
            catch (JsonException)
            {
                return null;
            }
        }

        private static JsonElement? Propiedad(JsonElement objeto, string nombre)
        {
            foreach (var p in objeto.EnumerateObject())
                if (string.Equals(p.Name, nombre, StringComparison.OrdinalIgnoreCase)) return p.Value;
            return null;
        }

        private static int? Entero(JsonElement objeto, string nombre) =>
            Propiedad(objeto, nombre) is { ValueKind: JsonValueKind.Number } v && v.TryGetInt32(out var n) ? n : null;

        private static bool ArregloNoVacio(JsonElement objeto, string nombre) =>
            Propiedad(objeto, nombre) is { ValueKind: JsonValueKind.Array } v && v.GetArrayLength() > 0;

        private static IReadOnlyList<string> ZonasOmitidasDe(string observaciones, bool esProtocolo)
        {
            var salida = new List<string>();
            if (esProtocolo)
            {
                var indice = observaciones.IndexOf("Posiciones omitidas:", StringComparison.Ordinal);
                if (indice >= 0)
                    foreach (Match m in PosicionesOmitidas.Matches(observaciones[indice..]))
                        salida.Add($"posición {m.Groups["n"].Value} ({m.Groups["g"].Value}, {m.Groups["r"].Value.ToLowerInvariant()})");
                return salida;
            }
            foreach (var regex in new[] { ZonasSinEjercicios, ZonasPorEquipamiento })
            {
                var m = regex.Match(observaciones);
                if (m.Success)
                    salida.AddRange(m.Groups["z"].Value.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries));
            }
            return salida;
        }

        private static string? Vacio(string? s) => string.IsNullOrWhiteSpace(s) ? null : s.Trim();

        private static string? TextoZona(string? zona) =>
            string.IsNullOrWhiteSpace(zona) ? null : Zonas.TryGetValue(zona.Trim(), out var es) ? es : zona.Trim();

        private static string TextoOrigen(string origen, bool esProtocolo) =>
            esProtocolo ? "rutina de piernas del protocolo determinista, con una lista curada de ejercicios"
            : origen == OrigenBaseline ? "rutina inicial determinista: un ejercicio por zona, elegido con reglas fijas"
            : origen == OrigenManual ? "rutina armada a mano"
            : "rutina de origen no identificado";

        private static string TextoEstado(EstadoPrescripcion e) => e switch
        {
            EstadoPrescripcion.Aprobada => "aprobada",
            EstadoPrescripcion.Editada => "aprobada con ajustes del revisor",
            EstadoPrescripcion.PendienteRevision => "pendiente de revisión",
            _ => e.ToString().ToLowerInvariant(),
        };

        private static string TextoObjetivo(ObjetivoEntrenamiento o) => o switch
        {
            ObjetivoEntrenamiento.PerdidaPeso => "pérdida de peso",
            ObjetivoEntrenamiento.GananciaMuscular => "ganancia muscular",
            ObjetivoEntrenamiento.Mantenimiento => "mantenimiento",
            _ => o.ToString(),
        };

        private static string TextoNivel(NivelExperiencia n) => n.ToString().ToLowerInvariant();

        // ---- Plantilla determinista ----

        /// <summary>Redacta los hechos con frases fijas. Siempre disponible; no usa ningún modelo.</summary>
        public static TextoExplicacion Plantilla(HechosPrescripcion hechos)
        {
            var g = hechos.General;
            var general = new StringBuilder();
            general.Append($"Es una {g.Origen}. Está {g.Estado}. ");
            general.Append($"El perfil registrado indica un objetivo de {g.Objetivo} y un nivel {g.Nivel}. ");
            general.Append($"Tiene {g.CantidadEjercicios} ejercicios y {g.SeriesTotales} series en total.");
            if (g.ZonasOmitidas.Count > 0) general.Append($" Quedaron sin ejercicio: {string.Join("; ", g.ZonasOmitidas)}.");
            if (g.FiltroEquipamiento) general.Append(" Se tuvo en cuenta el equipamiento declarado por el gimnasio.");
            if (g.ProtocoloVersion is not null)
                general.Append($" Sigue el protocolo {g.ProtocoloVersion}{(g.NumeroGeneracion is int n ? $", generación {n}" : string.Empty)}.");

            var lineas = hechos.Lineas.Select(l => new TextoLinea(l.LineaId, TextoDeLinea(l))).ToList();
            return new TextoExplicacion(general.ToString(), lineas);
        }

        private static string TextoDeLinea(HechosLinea l)
        {
            var sb = new StringBuilder();
            sb.Append(l.Ejercicio);
            if (l.Zona is not null) sb.Append($" ({l.Zona})");
            var rango = l.Minimo == l.Maximo ? Num(l.Minimo) : $"{Num(l.Minimo)} a {Num(l.Maximo)}";
            sb.Append($": {Num(l.Series)} series de {rango} {l.Unidad}");
            if (l.Rir is int rir) sb.Append($", con RIR {Num(rir)}");
            sb.Append($" y {Num(l.DescansoSegundos)} segundos de descanso.");
            if (l.TempoExcentricoSeg is int t) sb.Append($" La fase excéntrica dura {Num(t)} segundos.");
            if (l.CargaSugeridaKg is decimal kg) sb.Append($" Se sugiere una carga de {Num(kg)} kg a partir del historial.");
            sb.Append($" La dosis sale de {l.OrigenDosis}.");
            var m = l.Motivo;
            if (l.Rol == "referencia" && l.Grupo is not null) sb.Append($" Es el ejercicio de referencia del grupo {l.Grupo}.");
            else if (l.Rol == "variable" && l.Grupo is not null)
            {
                sb.Append($" Es el ejercicio variable del grupo {l.Grupo}");
                if (m?.PosicionEnRotacion is int p && m.CantidadCandidatos is int c)
                    sb.Append($": ocupa el lugar {Num(p)} de {Num(c)} en la rotación");
                sb.Append('.');
            }
            if (m is { HuboExclusionesPorLimitacion: true }) sb.Append(" Se excluyeron ejercicios por una limitación registrada.");
            if (m is { HuboExclusionesPorEquipamiento: true }) sb.Append(" Se excluyeron ejercicios por el equipamiento disponible.");            return sb.ToString();
        }

        private static string Num(int v) => v.ToString(CultureInfo.InvariantCulture);
        private static string Num(decimal v) => v.ToString("0.##", CultureInfo.InvariantCulture).Replace('.', ',');

        // ---- Números admitidos (para la guarda G2) ----

        private static readonly Regex NumeroRegex = new(@"\d+([.,]\d+)?", RegexOptions.Compiled);

        // Sin escapes \uXXXX: sus dígitos hexadecimales se contarían como números. El identificador de la línea (un GUID)
        // tampoco cuenta.
        private static readonly JsonSerializerOptions JsonNumeros = new()
        {
            Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
        };

        /// <summary>Todos los números que aparecen en el texto, normalizados (coma o punto decimal) para comparar.</summary>
        public static IReadOnlyList<decimal> Numeros(string? texto)
        {
            if (string.IsNullOrEmpty(texto)) return Array.Empty<decimal>();
            return NumeroRegex.Matches(texto)
                .Select(m => decimal.Parse(m.Value.Replace(',', '.'), CultureInfo.InvariantCulture)).ToList();
        }

        /// <summary>Números presentes en los hechos de una línea (valores y texto, incluido el nombre del ejercicio).</summary>
        public static IReadOnlySet<decimal> NumerosPermitidos(HechosLinea linea) =>
            Numeros(JsonSerializer.Serialize(linea with { LineaId = string.Empty }, JsonNumeros)).ToHashSet();

        /// <summary>Números presentes en los hechos generales.</summary>
        public static IReadOnlySet<decimal> NumerosPermitidos(HechosGenerales general) =>
            Numeros(JsonSerializer.Serialize(general, JsonNumeros)).ToHashSet();
    }
}
