namespace GymBro.Application.DTOs
{
    /// <summary>Etapa 9b-4 (RF-16): texto explicativo de una línea de la rutina.</summary>
    public class ExplicacionLineaDto
    {
        public Guid LineaId { get; set; }
        public string Ejercicio { get; set; } = string.Empty;
        public string Texto { get; set; } = string.Empty;
    }

    /// <summary>
    /// Etapa 9b-4 (RF-16): explicación de una rutina. Describe decisiones que ya tomó el motor; no cambia ningún valor.
    /// No se persiste: se genera en cada consulta.
    /// </summary>
    public class ExplicacionPrescripcionDto
    {
        /// <summary>"modelo" si el texto lo redactó el modelo local y pasó las guardas; "plantilla" en cualquier otro caso.</summary>
        public string Fuente { get; set; } = "plantilla";
        public string? Modelo { get; set; }

        /// <summary>
        /// Solo con fuente "plantilla": G1 a G5 (guarda que descartó la salida del modelo) o "modelo_no_disponible".
        /// </summary>
        public string? MotivoPlantilla { get; set; }

        public string General { get; set; } = string.Empty;
        public List<ExplicacionLineaDto> Lineas { get; set; } = new();
        public string Aviso { get; set; } = string.Empty;
    }

    /// <summary>
    /// Etapa 9b-4 (RF-16): configuración de la explicación. Los términos prohibidos se leen de
    /// "Explicacion:TerminosProhibidos" (sin secretos); sin configuración se usa la lista por defecto.
    /// </summary>
    public class ExplicacionConfig
    {
        public const string Seccion = "Explicacion";

        public static readonly string[] TerminosProhibidosPorDefecto =
        {
            "diagnóstico", "lesión", "cura", "garantiza", "dieta", "calorías", "kcal", "suplemento", "medicamento",
        };

        public string[] TerminosProhibidos { get; set; } = TerminosProhibidosPorDefecto;
    }
}
