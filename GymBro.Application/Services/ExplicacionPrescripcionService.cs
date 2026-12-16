using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.Json;
using GymBro.Application.Abstractions;
using GymBro.Application.DTOs;
using GymBro.Domain.Entities;
using GymBro.Domain.Exceptions;
using GymBro.Domain.Repositories;
using GymBro.Domain.Rules;

namespace GymBro.Application.Services
{
    /// <summary>Etapa 9b-4: pedido al modelo de lenguaje local (GymBro.IA /explicar-prescripcion). Solo lleva hechos.</summary>
    public sealed record PedidoExplicacion(HechosPrescripcion Hechos);

    /// <summary>Etapa 9b-4: cliente del redactor (en producción, HTTP a GymBro.IA; en pruebas, un doble).</summary>
    public interface IGeneradorExplicaciones
    {
        /// <summary>Lanza ServicioExternoNoDisponibleException si la IA, Ollama o el modelo no están disponibles.</summary>
        Task<RespuestaGenerador> GenerarAsync(PedidoExplicacion pedido);
    }

    public interface IExplicacionPrescripcionService
    {
        Task<ExplicacionPrescripcionDto> ObtenerAsync(Guid socioId, Guid prescripcionId);
    }

    /// <summary>Resultado de verificar la salida del modelo: válida (con el texto interpretado) o la guarda que falló.</summary>
    public sealed record ResultadoVerificacion(bool Valida, string? Guarda, TextoExplicacion? Texto);

    /// <summary>
    /// Etapa 9b-4 (RF-16): explicación de la rutina. La IA no decide nada: redacta a partir de hechos deterministas
    /// (<see cref="ExplicadorPrescripcion"/>). La salida del modelo se verifica en código con las guardas G1 a G5; si
    /// alguna falla, o el modelo no está disponible, se responde (200) con la plantilla determinista, nunca con una mezcla.
    /// El texto no se persiste: se audita EXPLICACION_RUTINA sin texto. Al modelo no se envían datos de salud.
    /// </summary>
    public class ExplicacionPrescripcionService : IExplicacionPrescripcionService
    {
        public const int LargoMaximoLinea = 300;
        public const int LargoMaximoGeneral = 600;
        public const string MotivoModeloNoDisponible = "modelo_no_disponible";
        public const string Aviso = "Texto generado automáticamente a partir de las reglas del sistema. No reemplaza la indicación de un profesional.";

        private readonly IPrescripcionEntrenamientoRepository _prescripciones;
        private readonly ISocioAccessService _acceso;
        private readonly IGeneradorExplicaciones _generador;
        private readonly IEjercicioRepository _ejercicios;
        private readonly IAuditService _audit;
        private readonly IRegistroEventos _eventos;
        private readonly ExplicacionConfig _config;

        public ExplicacionPrescripcionService(IPrescripcionEntrenamientoRepository prescripciones, ISocioAccessService acceso,
            IGeneradorExplicaciones generador, IEjercicioRepository ejercicios, IAuditService audit, IRegistroEventos eventos,
            ExplicacionConfig config)
        {
            _prescripciones = prescripciones;
            _acceso = acceso;
            _generador = generador;
            _ejercicios = ejercicios;
            _audit = audit;
            _eventos = eventos;
            _config = config;
        }

        public async Task<ExplicacionPrescripcionDto> ObtenerAsync(Guid socioId, Guid prescripcionId)
        {
            // 403 para el Administrador de la Plataforma (RNF-01) y 404 si el socio no es visible para quien llama.
            await _acceso.AsegurarAccesoAsync(socioId);
            var rutina = await _prescripciones.GetForRevisionAsync(prescripcionId);
            if (rutina is null || rutina.SocioId != socioId)
                throw new RecursoNoEncontradoException("Rutina no encontrada.");

            var hechos = ExplicadorPrescripcion.Construir(rutina, rutina.Socio.Objetivo, rutina.Socio.Nivel);
            var plantilla = ExplicadorPrescripcion.Plantilla(hechos);

            string fuente = "plantilla";
            string? modelo = null;
            string? motivo;
            double? latenciaMs = null;
            var texto = plantilla;

            try
            {
                var reloj = Stopwatch.StartNew();
                var respuesta = await _generador.GenerarAsync(new PedidoExplicacion(hechos));
                reloj.Stop();
                latenciaMs = Math.Round(reloj.Elapsed.TotalMilliseconds, 1);
                modelo = respuesta.Modelo;

                var zonas = rutina.EjerciciosPrescritos.Where(l => l.FechaBaja == null)
                    .Select(l => l.Ejercicio?.ZonaObjetivo).Where(z => !string.IsNullOrWhiteSpace(z)).Select(z => z!).Distinct().ToList();
                var nombresCatalogo = await _ejercicios.GetNombresPorZonasAsync(zonas);

                var verificacion = Verificar(respuesta.Respuesta, hechos, nombresCatalogo, _config.TerminosProhibidos);
                if (verificacion.Valida)
                {
                    fuente = "modelo";
                    motivo = null;
                    texto = verificacion.Texto!;
                }
                else
                {
                    motivo = verificacion.Guarda;
                    _eventos.Advertencia($"Explicación de rutina descartada por la guarda {verificacion.Guarda}; se usa la plantilla.");
                }
            }
            catch (ServicioExternoNoDisponibleException)
            {
                motivo = MotivoModeloNoDisponible;
            }

            var dto = Armar(hechos, texto, fuente, fuente == "modelo" ? modelo : null, motivo);
            await _audit.RegistrarAsync("EXPLICACION_RUTINA", nameof(PrescripcionEntrenamiento), rutina.Id.ToString(),
                // Sin el texto de la explicación ni datos de salud.
                $"fuente={fuente}; motivo_plantilla={motivo ?? "-"}; modelo={modelo ?? "-"}; lineas={dto.Lineas.Count}; " +
                $"latencia_ms={latenciaMs?.ToString(CultureInfo.InvariantCulture) ?? "-"}");
            return dto;
        }

        private static ExplicacionPrescripcionDto Armar(HechosPrescripcion hechos, TextoExplicacion texto, string fuente, string? modelo, string? motivo)
        {
            var porId = texto.Lineas.ToDictionary(l => l.LineaId, l => l.Texto, StringComparer.OrdinalIgnoreCase);
            return new ExplicacionPrescripcionDto
            {
                Fuente = fuente,
                Modelo = modelo,
                MotivoPlantilla = motivo,
                General = texto.General,
                Aviso = Aviso,
                Lineas = hechos.Lineas.Select(l => new ExplicacionLineaDto
                {
                    LineaId = Guid.Parse(l.LineaId),
                    Ejercicio = l.Ejercicio,
                    Texto = porId.TryGetValue(l.LineaId, out var t) ? t : string.Empty,
                }).ToList(),
            };
        }

        // ---- Verificación en código (G1 a G5) ----

        /// <summary>
        /// Verifica la salida del modelo. G1: JSON con la forma pedida y el conjunto de lineaId exactamente igual al de la
        /// rutina (sin repetidos). G2: cada número de un texto está entre los números de los hechos correspondientes.
        /// G3: ningún nombre de ejercicio del catálogo ajeno a la rutina. G4: ningún término prohibido. G5: largo máximo.
        /// Si una falla se descarta toda la respuesta (no se mezclan textos del modelo con los de la plantilla).
        /// </summary>
        public static ResultadoVerificacion Verificar(string? respuesta, HechosPrescripcion hechos,
            IReadOnlyCollection<string> nombresCatalogo, IReadOnlyCollection<string> terminosProhibidos)
        {
            static ResultadoVerificacion Falla(string g) => new(false, g, null);

            // G1
            var interpretado = Interpretar(respuesta);
            if (interpretado is null) return Falla("G1");
            var esperados = hechos.Lineas.Select(l => l.LineaId.ToLowerInvariant()).ToHashSet();
            var recibidos = interpretado.Lineas.Select(l => l.LineaId.Trim().ToLowerInvariant()).ToList();
            if (recibidos.Count != esperados.Count || !esperados.SetEquals(recibidos)) return Falla("G1");

            var porId = hechos.Lineas.ToDictionary(l => l.LineaId.ToLowerInvariant());
            var textos = new List<(string Texto, IReadOnlySet<decimal> Numeros)>
            {
                (interpretado.General, ExplicadorPrescripcion.NumerosPermitidos(hechos.General)),
            };
            foreach (var l in interpretado.Lineas)
                textos.Add((l.Texto, ExplicadorPrescripcion.NumerosPermitidos(porId[l.LineaId.Trim().ToLowerInvariant()])));

            // G2
            foreach (var (texto, permitidos) in textos)
                if (ExplicadorPrescripcion.Numeros(texto).Any(n => !permitidos.Contains(n))) return Falla("G2");

            // G3
            var ajenos = NombresAjenos(hechos.Lineas.Select(l => l.Ejercicio), nombresCatalogo);
            foreach (var (texto, _) in textos)
                if (MencionaAlguno(Normalizar(texto), ajenos)) return Falla("G3");

            // G4
            var prohibidos = terminosProhibidos.Select(Normalizar).Where(t => t.Length > 0).ToList();
            foreach (var (texto, _) in textos)
            {
                var n = " " + Normalizar(texto);
                if (prohibidos.Any(t => n.Contains(" " + t, StringComparison.Ordinal))) return Falla("G4");
            }

            // G5
            if (interpretado.General.Length > LargoMaximoGeneral || interpretado.Lineas.Any(l => l.Texto.Length > LargoMaximoLinea))
                return Falla("G5");

            var lineas = interpretado.Lineas.Select(l => new TextoLinea(l.LineaId.Trim(), l.Texto.Trim())).ToList();
            return new ResultadoVerificacion(true, null, new TextoExplicacion(interpretado.General.Trim(), lineas));
        }

        /// <summary>
        /// Interpreta {"general": "...", "lineas": [{"lineaId": "...", "texto": "..."}]}. Devuelve null si no tiene esa
        /// forma o si algún texto está vacío.
        /// </summary>
        public static TextoExplicacion? Interpretar(string? texto)
        {
            if (string.IsNullOrWhiteSpace(texto)) return null;
            try
            {
                using var doc = JsonDocument.Parse(texto);
                var raiz = doc.RootElement;
                if (raiz.ValueKind != JsonValueKind.Object
                    || !raiz.TryGetProperty("general", out var general) || general.ValueKind != JsonValueKind.String
                    || !raiz.TryGetProperty("lineas", out var lista) || lista.ValueKind != JsonValueKind.Array)
                    return null;
                var g = general.GetString()!;
                if (string.IsNullOrWhiteSpace(g)) return null;

                var lineas = new List<TextoLinea>();
                foreach (var e in lista.EnumerateArray())
                {
                    if (e.ValueKind != JsonValueKind.Object
                        || !e.TryGetProperty("lineaId", out var id) || id.ValueKind != JsonValueKind.String
                        || !e.TryGetProperty("texto", out var t) || t.ValueKind != JsonValueKind.String
                        || string.IsNullOrWhiteSpace(t.GetString()))
                        return null;
                    lineas.Add(new TextoLinea(id.GetString()!, t.GetString()!));
                }
                return new TextoExplicacion(g, lineas);
            }
            catch (JsonException)
            {
                return null;
            }
        }

        // ---- Apoyo de G3 y G4 ----

        /// <summary>
        /// Nombres del catálogo (ya normalizados) que no pertenecen a la rutina. Se descartan los de una sola palabra
        /// (demasiado genéricos: dispararían falsos rechazos) y los contenidos en el nombre de un ejercicio de la rutina
        /// (el texto los nombra al hablar de ese ejercicio). Limitación: un ejercicio ajeno de una sola palabra no se detecta.
        /// </summary>
        public static IReadOnlyList<string> NombresAjenos(IEnumerable<string> nombresRutina, IEnumerable<string> nombresCatalogo)
        {
            var rutina = nombresRutina.Select(Normalizar).Where(n => n.Length > 0).ToList();
            var rutinaSet = rutina.ToHashSet();
            return nombresCatalogo.Select(Normalizar)
                .Where(n => n.Contains(' ') && !rutinaSet.Contains(n) && !rutina.Any(r => ContienePalabras(r, n)))
                .Distinct().ToList();
        }

        private static bool ContienePalabras(string texto, string palabras) =>
            (" " + texto + " ").Contains(" " + palabras + " ", StringComparison.Ordinal);

        private static bool MencionaAlguno(string textoNormalizado, IReadOnlyList<string> nombres)
        {
            var t = " " + textoNormalizado + " ";
            return nombres.Any(n => t.Contains(" " + n + " ", StringComparison.Ordinal));
        }

        /// <summary>Minúsculas, sin tildes, con todo lo que no es letra o dígito reemplazado por un espacio.</summary>
        public static string Normalizar(string? texto)
        {
            if (string.IsNullOrWhiteSpace(texto)) return string.Empty;
            var sb = new StringBuilder(texto.Length);
            foreach (var c in texto.Normalize(NormalizationForm.FormD))
            {
                var cat = CharUnicodeInfo.GetUnicodeCategory(c);
                if (cat == UnicodeCategory.NonSpacingMark) continue;
                sb.Append(char.IsLetterOrDigit(c) ? char.ToLowerInvariant(c) : ' ');
            }
            return string.Join(' ', sb.ToString().Split(' ', StringSplitOptions.RemoveEmptyEntries));
        }
    }
}
