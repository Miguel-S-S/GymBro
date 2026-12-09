using GymBro.Domain.Entities;
using Microsoft.EntityFrameworkCore;
using Xunit;

namespace GymBro.Tests.Integration
{
    /// <summary>
    /// Etapa 9a-3: la migración agrega texto_original (jsonb) y traduccion_version (varchar 80) a ejercicios, sin tocar datos.
    /// El lote que las completa (GymBro.IA/traducir_catalogo.py) se prueba en Python con dobles.
    /// </summary>
    public class MigracionTraduccionCatalogoTests : IAsyncLifetime
    {
        private readonly GymBroApiFactory _api = new();
        public Task InitializeAsync() => _api.InitializeAsync();
        public async Task DisposeAsync() => await _api.DisposeAsync();

        public sealed record Columna(string Nombre, string Tipo, int? Largo);

        [Fact]
        public async Task Las_columnas_existen_con_su_tipo_y_un_ejercicio_traducido_conserva_el_original()
        {
            var columnas = new List<Columna>();
            await _api.ConDbAsync(async db => columnas = await db.Database.SqlQueryRaw<Columna>(
                "SELECT column_name AS \"Nombre\", data_type AS \"Tipo\", character_maximum_length AS \"Largo\" FROM information_schema.columns " +
                "WHERE table_name = 'ejercicios' AND column_name IN ('texto_original', 'traduccion_version') ORDER BY column_name").ToListAsync());
            Assert.Equal(new[] { new Columna("texto_original", "jsonb", null), new Columna("traduccion_version", "character varying", 80) }, columnas);

            var id = Guid.NewGuid();
            await _api.ConDbAsync(db =>
            {
                db.Ejercicios.Add(new Ejercicio
                {
                    Id = id, Nombre = "Elevación frontal con barra", ZonaObjetivo = "Shoulders", MusculoPrincipal = "Hombros",
                    TextoOriginal = "{\"nombre\": \"Barbell Front Raise\"}", TraduccionVersion = "glosario-1.0/modelo-de-prueba",
                });
                return db.SaveChangesAsync();
            });
            await _api.ConDbAsync(async db =>
            {
                var e = await db.Ejercicios.IgnoreQueryFilters().AsNoTracking().SingleAsync(x => x.Id == id);
                Assert.Contains("Barbell Front Raise", e.TextoOriginal);
                Assert.Equal("glosario-1.0/modelo-de-prueba", e.TraduccionVersion);
            });
        }
    }
}
