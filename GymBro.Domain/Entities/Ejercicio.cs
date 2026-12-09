using GymBro.Domain.Enums;
using Pgvector;

namespace GymBro.Domain.Entities
{
    public class Ejercicio : EntidadAuditable
    {
        public Guid Id { get; set; }
        public string Nombre { get; set; } = string.Empty;
        public string Equipamiento { get; set; } = string.Empty;

        // Anatomía y Biomecánica
        public string ZonaObjetivo { get; set; } = string.Empty; 
        public string MusculoPrincipal { get; set; } = string.Empty;
        public string Sinergistas { get; set; } = string.Empty;
        public string Estabilizadores { get; set; } = string.Empty;

        // Ejecución
        public string Preparacion { get; set; } = string.Empty;
        public string Ejecucion { get; set; } = string.Empty;
        public int Dificultad { get; set; }

        /// <summary>Repeticiones o Segundos (Etapa 9a-1). Las filas del dataset quedan en Repeticiones.</summary>
        public TipoMedida TipoMedida { get; set; } = TipoMedida.Repeticiones;

        /// <summary>Dataset (Kaggle), Proyecto (CatalogoProyectoSeeder) o Gimnasio (ejercicio propio, Etapa 9a-2).</summary>
        public OrigenEjercicio Origen { get; set; } = OrigenEjercicio.Dataset;

        /// <summary>Nulo: ejercicio global. Con valor: ejercicio propio de ese gimnasio (Origen = Gimnasio). Etapa 9a-2.</summary>
        public Guid? GimnasioId { get; set; }

        /// <summary>Tipo normalizado de equipamiento (Etapa 9a-2). El texto Equipamiento se conserva sin cambios.</summary>
        public Guid? TipoEquipamientoId { get; set; }
        public TipoEquipamiento? TipoEquipamiento { get; set; }

        /// <summary>
        /// Etapa 9a-2b: los ejercicios no se dan de baja, se desactivan. Uno inactivo no aparece en el catálogo, la búsqueda
        /// ni el baseline (filtro global), pero se conserva en el historial y se puede reactivar.
        /// </summary>
        public bool Activo { get; set; } = true;

        /// <summary>Usuario que creó el ejercicio propio (Etapa 9a-2b). Nulo en los globales y en los anteriores a la etapa.</summary>
        public Guid? CreadoPorUsuarioId { get; set; }
        public Usuario? CreadoPor { get; set; }

        /// <summary>
        /// Etapa 9a-3: JSON (jsonb) con el texto original en inglés de los campos que tradujo el lote
        /// (GymBro.IA/traducir_catalogo.py): nombre, preparación, ejecución y músculos. Nulo si el ejercicio no se tradujo
        /// (los del proyecto y los propios del gimnasio ya se escriben en español). Conserva el original sin pérdida.
        /// </summary>
        public string? TextoOriginal { get; set; }

        /// <summary>Etapa 9a-3: versión del glosario y modelo con que se tradujo (por ejemplo, "glosario-1.0/qwen2.5:7b").</summary>
        public string? TraduccionVersion { get; set; }

        // Motor IA
        public Vector? Embedding { get; set; }
    }
}