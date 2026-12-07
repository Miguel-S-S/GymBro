using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using GymBro.Domain.Entities;

namespace GymBro.Domain.Repositories
{
    public interface IPrescripcionEntrenamientoRepository
    {
        Task<bool> ExistsAsync(Guid id);
        Task<PrescripcionEntrenamiento?> GetByIdAsync(Guid id);

        /// <summary>Rutinas en PendienteRevision (el filtro de tenant limita al gimnasio actual).</summary>
        Task<IEnumerable<PrescripcionEntrenamiento>> GetPendientesDeRevisionAsync();
        Task<PrescripcionEntrenamiento?> GetForRevisionAsync(Guid id);
        Task AddRevisionAsync(RevisionPrescripcion revision);

        /// <summary>
        /// Etapa 9b-3: cambia el ejercicio de una línea con seguimiento (rutina leída con GetForRevisionAsync) y deja su
        /// navegación apuntando al ejercicio nuevo, para validar y responder con los datos actualizados.
        /// </summary>
        Task CambiarEjercicioAsync(PrescripcionEjercicio linea, Guid ejercicioId);
        Task SaveChangesAsync();
    }
}