using System.Text;
using System.Threading.RateLimiting;
using GymBro.Api.Infrastructure;
using GymBro.Api.Security;
using GymBro.Application.Abstractions;
using GymBro.Application.Services;
using GymBro.Domain.Repositories;
using GymBro.Domain.Rules;
using GymBro.Domain.Security;
using GymBro.Infrastructure.ExternalServices;
using GymBro.Infrastructure.Persistence;
using GymBro.Infrastructure.Persistence.Seeders;
using GymBro.Infrastructure.Repositories;
using GymBro.Infrastructure.Security;
using Microsoft.AspNetCore.Authentication.JwtBearer;
using Microsoft.AspNetCore.Authorization;
using Microsoft.EntityFrameworkCore;
using Microsoft.IdentityModel.Tokens;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddHttpClient<IIaService, IaService>(client =>
{
    client.BaseAddress = new Uri(builder.Configuration["Ia:UrlBase"] ?? "http://127.0.0.1:8000");
});

// Etapa 9b-2: sustitutos con el modelo de lenguaje local (GymBro.IA /sugerir-sustitutos/). La generación puede tardar
// más que un embedding: tiempo máximo configurable (Ia:TiempoMaximoGeneracionSegundos, 60 por defecto).
builder.Services.AddHttpClient<IGeneradorSustitutos, GeneradorSustitutosIa>(client =>
{
    client.BaseAddress = new Uri(builder.Configuration["Ia:UrlBase"] ?? "http://127.0.0.1:8000");
    client.Timeout = TimeSpan.FromSeconds(builder.Configuration.GetValue<int?>("Ia:TiempoMaximoGeneracionSegundos") ?? 60);
});

// Etapa 9b-4 (RF-16): explicación de la rutina con el modelo local (GymBro.IA /explicar-prescripcion). Mismo tiempo máximo
// que los sustitutos (Ia:TiempoMaximoGeneracionSegundos).
builder.Services.AddHttpClient<IGeneradorExplicaciones, GeneradorExplicacionesIa>(client =>
{
    client.BaseAddress = new Uri(builder.Configuration["Ia:UrlBase"] ?? "http://127.0.0.1:8000");
    client.Timeout = TimeSpan.FromSeconds(builder.Configuration.GetValue<int?>("Ia:TiempoMaximoGeneracionSegundos") ?? 60);
});

// Add services to the container.
builder.Services.AddDbContext<GymBroDbContext>(options =>
    options.UseNpgsql(builder.Configuration.GetConnectionString("DefaultConnection"),
    o => o.UseVector())
    .UseSnakeCaseNamingConvention());

// inyeccion de dependencias
builder.Services.AddScoped<ISocioRepository, SocioRepository>();
builder.Services.AddScoped<ISocioService, SocioService>();
builder.Services.AddScoped<IMedicionRepository, MedicionRepository>();
builder.Services.AddScoped<IMedicionService, MedicionService>();
builder.Services.AddScoped<IEjercicioRepository, EjercicioRepository>();
builder.Services.AddScoped<IEjercicioCatalogoService, EjercicioCatalogoService>();
builder.Services.AddScoped<IPrescripcionEntrenamientoRepository, PrescripcionEntrenamientoRepository>();
builder.Services.AddScoped<ISesionEntrenamientoRepository, SesionEntrenamientoRepository>();
builder.Services.AddScoped<ISesionEntrenamientoService, SesionEntrenamientoService>();
builder.Services.AddScoped<IBuscadorSemanticoService, GymBro.Infrastructure.Services.BuscadorSemanticoService>();

// --- Identidad, multi-tenant y acceso ---
builder.Services.AddHttpContextAccessor();
builder.Services.AddScoped<IUsuarioActual, HttpUsuarioActual>();
builder.Services.AddSingleton<IHasheadorContrasena, HasheadorContrasena>();
builder.Services.AddScoped<IGeneradorToken, GeneradorTokenJwt>();
builder.Services.AddScoped<IUsuarioRepository, UsuarioRepository>();
builder.Services.AddScoped<IGimnasioRepository, GimnasioRepository>();
builder.Services.AddScoped<IVinculacionRepository, VinculacionRepository>();
builder.Services.AddScoped<IAsignacionRepository, AsignacionRepository>();
builder.Services.AddScoped<IAuditLogRepository, AuditLogRepository>();
builder.Services.AddScoped<IAuditService, AuditService>();
builder.Services.AddScoped<ISocioAccessService, SocioAccessService>();
builder.Services.AddScoped<IAuthService, AuthService>();
builder.Services.AddScoped<IInvitacionRepository, InvitacionRepository>();
builder.Services.AddScoped<IInvitacionService, InvitacionService>();
builder.Services.AddScoped<IGimnasioService, GimnasioService>();
builder.Services.AddScoped<IPersonalService, PersonalService>();
builder.Services.AddScoped<IVinculacionService, VinculacionService>();
builder.Services.AddScoped<IRevisionPrescripcionService, RevisionPrescripcionService>();
builder.Services.AddScoped<ISugerenciaSustitutosService, SugerenciaSustitutosService>();
// Etapa 9b-4 (RF-16): explicación de la rutina. Términos prohibidos en "Explicacion:TerminosProhibidos" (por defecto en código).
builder.Services.AddSingleton(builder.Configuration.GetSection(GymBro.Application.DTOs.ExplicacionConfig.Seccion).Get<GymBro.Application.DTOs.ExplicacionConfig>() ?? new GymBro.Application.DTOs.ExplicacionConfig());
builder.Services.AddScoped<IExplicacionPrescripcionService, ExplicacionPrescripcionService>();
builder.Services.AddSingleton(builder.Configuration.GetSection("Baseline").Get<BaselineConfig>() ?? new BaselineConfig());
builder.Services.AddScoped<IBaselineRepository, BaselineRepository>();
builder.Services.AddScoped<IPrescripcionBaselineService, PrescripcionBaselineService>();
builder.Services.AddScoped<IRutinaManualService, RutinaManualService>();

// Etapa 8b: bienestar diario. Reloj inyectable (TimeProvider) para calcular el día local y poder probarlo.
builder.Services.AddSingleton(TimeProvider.System);
builder.Services.AddScoped<IRegistroBienestarRepository, RegistroBienestarRepository>();
builder.Services.AddScoped<IBienestarService, BienestarService>();

// Etapa 9a-2: equipamiento y ejercicios propios del gimnasio.
builder.Services.AddSingleton(builder.Configuration.GetSection("Embeddings").Get<EmbeddingConfig>() ?? new EmbeddingConfig());
builder.Services.AddScoped<IEquipamientoRepository, EquipamientoRepository>();
builder.Services.AddScoped<IEquipamientoService, EquipamientoService>();
builder.Services.AddScoped<IEjercicioGimnasioService, EjercicioGimnasioService>();

// Etapa 10a: reglas deterministas de seguridad. Umbrales en "ReglasSeguridad" (valores por defecto en código).
builder.Services.AddSingleton(builder.Configuration.GetSection("ReglasSeguridad").Get<ReglasSeguridadConfig>() ?? new ReglasSeguridadConfig());
builder.Services.AddSingleton<IRegistroEventos, RegistroEventos>();
builder.Services.AddScoped<IAlertaSeguridadRepository, AlertaSeguridadRepository>();
builder.Services.AddScoped<IValidadorPrescripcionService, ValidadorPrescripcionService>();
builder.Services.AddScoped<IReglasSeguridadService, ReglasSeguridadService>();
builder.Services.AddScoped<IAlertasService, AlertasService>();

// Etapa 7d: protocolo de piernas (generación determinista), limitaciones articulares y KPIs. Parámetros en
// "ProtocoloPiernas" (valores por defecto en código; provisionales, sin validación clínica).
builder.Services.AddSingleton(builder.Configuration.GetSection("ProtocoloPiernas").Get<ProtocoloPiernasConfig>() ?? new ProtocoloPiernasConfig());
builder.Services.AddScoped<IProtocoloPiernasRepository, ProtocoloPiernasRepository>();
builder.Services.AddScoped<IPrescripcionPiernasService, PrescripcionPiernasService>();
builder.Services.AddScoped<ILimitacionesArticularesService, LimitacionesArticularesService>();
builder.Services.AddScoped<IKpiProgresionRepository, KpiProgresionRepository>();
builder.Services.AddScoped<IKpiProgresionService, KpiProgresionService>();

// Etapa 11: asistencia (QR firmado de corta duración) y cuotas. La clave del QR es un secreto (user-secrets o
// Asistencia__ClaveQr); sin clave el QR queda deshabilitado y el registro manual sigue disponible.
builder.Services.AddSingleton(builder.Configuration.GetSection(AsistenciaConfig.Seccion).Get<AsistenciaConfig>() ?? new AsistenciaConfig());
builder.Services.AddScoped<IAsistenciaRepository, AsistenciaRepository>();
builder.Services.AddScoped<ICuotaRepository, CuotaRepository>();
builder.Services.AddScoped<IAsistenciaService, AsistenciaService>();
builder.Services.AddScoped<ICuotaService, CuotaService>();

// Etapa 7e: modo generador sintético (herramienta de desarrollo). Solo con la opción explícita y en Development; en ese
// modo la API no atiende pedidos HTTP: reemplaza la identidad y el reloj por los simulados, genera o elimina y termina.
var modoSintetico = GymBro.Infrastructure.Sintetico.ModoSintetico.Solicitado(args);
if (modoSintetico)
{
    if (!builder.Environment.IsDevelopment())
    {
        Console.Error.WriteLine("El generador sintético solo se ejecuta en el entorno Development.");
        Environment.ExitCode = 2;
        return;
    }
    GymBro.Infrastructure.Sintetico.ModoSintetico.AgregarModoSintetico(builder.Services);
}

builder.Services.Configure<JwtOptions>(builder.Configuration.GetSection(JwtOptions.Seccion));
var jwt = builder.Configuration.GetSection(JwtOptions.Seccion).Get<JwtOptions>() ?? new JwtOptions();
if (string.IsNullOrWhiteSpace(jwt.Key) || Encoding.UTF8.GetByteCount(jwt.Key) < 32)
    throw new InvalidOperationException("Configure Jwt:Key con al menos 32 caracteres (user-secrets o variable de entorno Jwt__Key).");

builder.Services
    .AddAuthentication(JwtBearerDefaults.AuthenticationScheme)
    .AddJwtBearer(o =>
    {
        o.MapInboundClaims = false; // se usan los nombres cortos: sub, role, gimnasio_id, socio_id
        o.TokenValidationParameters = new TokenValidationParameters
        {
            ValidateIssuer = true,
            ValidIssuer = jwt.Issuer,
            ValidateAudience = true,
            ValidAudience = jwt.Audience,
            ValidateIssuerSigningKey = true,
            IssuerSigningKey = new SymmetricSecurityKey(Encoding.UTF8.GetBytes(jwt.Key)),
            ValidateLifetime = true,
            ClockSkew = TimeSpan.FromMinutes(1),
            NameClaimType = ClaimNames.Name,
            RoleClaimType = ClaimNames.Role
        };
    });

// Seguro por defecto: todo endpoint exige sesion salvo los marcados con [AllowAnonymous].
builder.Services.AddAuthorization(o =>
    o.FallbackPolicy = new AuthorizationPolicyBuilder().RequireAuthenticatedUser().Build());

// Freno a fuerza bruta sobre login/registro.
builder.Services.AddRateLimiter(o =>
{
    o.RejectionStatusCode = StatusCodes.Status429TooManyRequests;
    o.AddPolicy("auth", ctx => RateLimitPartition.GetFixedWindowLimiter(
        ctx.Connection.RemoteIpAddress?.ToString() ?? "desconocido",
        _ => new FixedWindowRateLimiterOptions { PermitLimit = 10, Window = TimeSpan.FromMinutes(1) }));
});

builder.Services.AddExceptionHandler<ManejadorExcepciones>();
builder.Services.AddProblemDetails();

// Etapa 13: comprobacion de salud anonima para los contenedores (GET /salud; sin datos).
builder.Services.AddHealthChecks();

builder.Services.AddControllers();
builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen();

var app = builder.Build();

// Bloque de Sembrado de Datos
using (var scope = app.Services.CreateScope())
{
    var services = scope.ServiceProvider;
    var context = services.GetRequiredService<GymBroDbContext>();

    // Las migraciones se aplican siempre.
    await context.Database.MigrateAsync();

    // Datasets CSV: solo si Datasets:SembrarAlIniciar es verdadero (por defecto, solo en Development).
    if (ArranqueDatos.DebeSembrarDatasets(app.Configuration, app.Environment))
    {
        // Ruta a los datasets: configurable con "Datasets:Ruta"; por defecto, GymBro.IA/gymbro_datasets relativo a la solución.
        string datasetPath = app.Configuration["Datasets:Ruta"]
            ?? Path.GetFullPath(Path.Combine(app.Environment.ContentRootPath, "..", "GymBro.IA", "gymbro_datasets"));

        // --- NUEVOS LOGS DE DEPURACION ---
        Console.WriteLine("========================================");
        Console.WriteLine($"[DEBUG] Buscando datasets en: {datasetPath}");
        Console.WriteLine($"[DEBUG] ¿La carpeta existe?: {Directory.Exists(datasetPath)}");
        Console.WriteLine("========================================");

        await DataSeeder.SeedAsync(context, datasetPath);
    }
    else
    {
        Console.WriteLine($"[INFO] Siembra de datasets omitida ({ArranqueDatos.ClaveSembrarAlIniciar} = false o entorno distinto de Development).");
    }

    // Catálogo propio del proyecto (Etapa 9a-1, Core): en todos los entornos, después de DataSeeder (decisión A).
    await CatalogoProyectoSeeder.SeedAsync(context);

    // Etapa 9a-2: tipos globales de equipamiento y su asignación a los ejercicios globales (todos los entornos).
    await EquipamientoSeeder.SeedAsync(context);

    // Etapa 7d: el catálogo del protocolo de piernas lo siembra la migración solo donde existen los 10 ejercicios
    // curados. Si falta algún grupo o fila, se advierte (el generador falla con un mensaje que indica el grupo).
    var faltantesPiernas = await VerificacionProtocoloPiernas.DescribirFaltantesAsync(context,
        services.GetRequiredService<GymBro.Domain.Rules.ProtocoloPiernasConfig>());
    if (faltantesPiernas is not null)
        app.Logger.LogWarning("Protocolo de piernas incompleto: {Detalle}", faltantesPiernas);

    await AccesoSeeder.SeedSuperAdministradorAsync(context, services.GetRequiredService<IHasheadorContrasena>(),
        app.Configuration["SuperAdmin:Email"], app.Configuration["SuperAdmin:Password"]);

    // Datos de demostración (gimnasio, trainer, socios, solicitud, rutina pendiente e invitación): solo en desarrollo y si se habilita.
    if (app.Environment.IsDevelopment() && app.Configuration.GetValue<bool>("DemoData:Habilitado"))
    {
        await DemoSeeder.SeedAsync(context, services.GetRequiredService<IHasheadorContrasena>(),
            app.Configuration["DemoData:UrlFront"] ?? "http://localhost:4200",
            app.Configuration[DemoSeeder.ClavePassword]); // secreto: user-secrets (Etapa 8c, T9)
    }
}

if (modoSintetico)
{
    Environment.ExitCode = await GymBro.Infrastructure.Sintetico.ModoSintetico.EjecutarAsync(app.Services, args, Console.WriteLine);
    return;
}

// Configure the HTTP request pipeline.
if (app.Environment.IsDevelopment())
{
    app.UseSwagger();
    app.UseSwaggerUI();
}

app.UseExceptionHandler();
app.UseHttpsRedirection();

app.UseRateLimiter();
app.UseAuthentication();
app.UseAuthorization();

app.MapControllers();
app.MapHealthChecks("/salud").AllowAnonymous();

app.Run();

/// <summary>Expuesta para WebApplicationFactory (GymBro.Tests.Integration). No cambia el comportamiento.</summary>
public partial class Program;