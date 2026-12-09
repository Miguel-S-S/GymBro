using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace GymBro.Infrastructure.Migrations
{
    /// <summary>
    /// Etapa 9a-3: traducción persistida del catálogo. Dos columnas nulas en ejercicios: el texto original de los campos
    /// que traduce el lote (jsonb) y la versión del glosario y del modelo. No modifica datos: los completa el lote
    /// GymBro.IA/traducir_catalogo.py, que es reejecutable y solo procesa lo que no tiene traducción.
    /// </summary>
    public partial class Etapa9a3_TraduccionCatalogo : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "texto_original",
                table: "ejercicios",
                type: "jsonb",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "traduccion_version",
                table: "ejercicios",
                type: "character varying(80)",
                maxLength: 80,
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(name: "texto_original", table: "ejercicios");
            migrationBuilder.DropColumn(name: "traduccion_version", table: "ejercicios");
        }
    }
}
