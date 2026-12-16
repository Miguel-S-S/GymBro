using System.Net.Http.Json;
using System.Text.Encodings.Web;
using System.Text.Json;
using GymBro.Application.Services;
using GymBro.Domain.Exceptions;

namespace GymBro.Infrastructure.ExternalServices
{
    /// <summary>
    /// Etapa 9b-4 (RF-16): cliente de GymBro.IA /explicar-prescripcion. Envía solo los hechos deterministas de la rutina
    /// (sin datos de salud) y devuelve el texto del modelo sin interpretarlo: las guardas G1 a G5 las aplica
    /// ExplicacionPrescripcionService. Mismo patrón y mismo tiempo máximo que GeneradorSustitutosIa.
    /// </summary>
    public class GeneradorExplicacionesIa : IGeneradorExplicaciones
    {
        private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
        {
            Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
        };

        private readonly HttpClient _http;
        public GeneradorExplicacionesIa(HttpClient http) { _http = http; }

        public async Task<RespuestaGenerador> GenerarAsync(PedidoExplicacion pedido)
        {
            try
            {
                var r = await _http.PostAsJsonAsync("/explicar-prescripcion", new { hechos = pedido.Hechos }, Json);
                r.EnsureSuccessStatusCode();
                var cuerpo = await r.Content.ReadFromJsonAsync<CuerpoRespuesta>()
                    ?? throw new ServicioExternoNoDisponibleException("El servicio de IA devolvió una respuesta vacía.");
                return new RespuestaGenerador(cuerpo.Modelo ?? string.Empty, cuerpo.Respuesta ?? string.Empty);
            }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or JsonException)
            {
                throw new ServicioExternoNoDisponibleException(
                    "El modelo de lenguaje local no está disponible en este momento. Intente más tarde.", ex);
            }
        }

        private sealed class CuerpoRespuesta
        {
            public string? Modelo { get; set; }
            public string? Respuesta { get; set; }
        }
    }
}
