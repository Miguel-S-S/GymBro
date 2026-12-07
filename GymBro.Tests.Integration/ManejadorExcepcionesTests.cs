using System.Text.Json;
using GymBro.Api.Infrastructure;
using Microsoft.AspNetCore.Http;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Logging.Abstractions;
using Npgsql;
using Xunit;

namespace GymBro.Tests.Integration
{
    /// <summary>
    /// Limitación L2 (Etapa 7d): una violación de índice único (dos generaciones simultáneas) responde 409 con un mensaje
    /// propio, sin el detalle de la base; cualquier otro error de base sigue siendo 500.
    /// </summary>
    public class ManejadorExcepcionesTests
    {
        private static async Task<(int Status, JsonElement Cuerpo)> ManejarAsync(Exception ex)
        {
            var contexto = new DefaultHttpContext();
            contexto.Response.Body = new MemoryStream();
            var manejado = await new ManejadorExcepciones(NullLogger<ManejadorExcepciones>.Instance)
                .TryHandleAsync(contexto, ex, CancellationToken.None);
            Assert.True(manejado);
            contexto.Response.Body.Position = 0;
            var cuerpo = await JsonSerializer.DeserializeAsync<JsonElement>(contexto.Response.Body);
            return (contexto.Response.StatusCode, cuerpo);
        }

        [Fact]
        public async Task Una_violacion_de_indice_unico_responde_409_sin_detalle_de_la_base()
        {
            var pg = new PostgresException("duplicate key value violates unique constraint \"ux_prescripciones_generacion\"",
                "ERROR", "ERROR", PostgresErrorCodes.UniqueViolation);

            var (status, cuerpo) = await ManejarAsync(new DbUpdateException("error al guardar", pg));

            Assert.Equal(StatusCodes.Status409Conflict, status);
            Assert.Equal("Conflicto", cuerpo.GetProperty("title").GetString());
            Assert.Equal(ManejadorExcepciones.MensajeConflicto, cuerpo.GetProperty("detail").GetString());
            Assert.DoesNotContain("ux_", cuerpo.GetProperty("detail").GetString());
        }

        [Fact]
        public async Task Otro_error_de_base_sigue_siendo_500()
        {
            var pg = new PostgresException("violates foreign key", "ERROR", "ERROR", PostgresErrorCodes.ForeignKeyViolation);

            var (status, cuerpo) = await ManejarAsync(new DbUpdateException("error al guardar", pg));

            Assert.Equal(StatusCodes.Status500InternalServerError, status);
            Assert.Equal("Ocurrió un error inesperado.", cuerpo.GetProperty("detail").GetString());
        }
    }
}
