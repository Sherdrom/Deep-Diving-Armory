using Barotrauma.Particles;
using DeepDivingArmory;

namespace DynamicalParticleEmitter;

/// <summary>
/// Pre-resolved prefab sets for Deep-Diving-Armory firearm casing ejection, muzzle flash, and spark particles.
/// Uses direct <see cref="ParticlePrefab"/> reference sets so the CreateParticle hot path performs
/// zero string comparisons and zero heap allocations.
/// </summary>
internal static class DynamicalParticleEmitterRules
{
    private const string CasingPrefix = "deep_casingfirearm_";
    private const string MuzzleFlashPrefix = "deep_muzzleflash";
    private static readonly Identifier PlasmaSparkId = new("deep_plasmaspark");
    private static readonly Identifier SparkId = new("deep_spark");

    internal static readonly HashSet<ParticlePrefab> CasingPrefabs = new();
    internal static readonly HashSet<ParticlePrefab> MuzzlePrefabs = new();
    internal static readonly HashSet<ParticlePrefab> SparkPrefabs = new();

    private static string _lastLogSignature = string.Empty;

    internal static bool HasTargets => CasingPrefabs.Count > 0 || MuzzlePrefabs.Count > 0 || SparkPrefabs.Count > 0;

    internal static void Warm()
    {
        CasingPrefabs.Clear();
        MuzzlePrefabs.Clear();
        SparkPrefabs.Clear();

        foreach (ParticlePrefab prefab in ParticlePrefab.Prefabs)
        {
            if (prefab is null || prefab.Identifier.IsEmpty) { continue; }
            if (prefab.Identifier == PlasmaSparkId || prefab.Identifier == SparkId)
            {
                SparkPrefabs.Add(prefab);
                continue;
            }
            string id = prefab.Identifier.Value;
            if (id.StartsWith(CasingPrefix, StringComparison.OrdinalIgnoreCase))
            {
                CasingPrefabs.Add(prefab);
            }
            else if (id.StartsWith(MuzzleFlashPrefix, StringComparison.OrdinalIgnoreCase))
            {
                MuzzlePrefabs.Add(prefab);
            }
        }

        string sig = $"{CasingPrefabs.Count}:{MuzzlePrefabs.Count}:{SparkPrefabs.Count}";
        if (!string.Equals(sig, _lastLogSignature, StringComparison.Ordinal))
        {
            _lastLogSignature = sig;
            DebugConsole.NewMessage(
                $"[DynamicalParticleEmitter] Tracking {CasingPrefabs.Count} casing, {MuzzlePrefabs.Count} muzzle flash, and {SparkPrefabs.Count} spark prefab(s).");
        }
    }

    internal static void Clear()
    {
        CasingPrefabs.Clear();
        MuzzlePrefabs.Clear();
        SparkPrefabs.Clear();
        _lastLogSignature = string.Empty;
    }
}

/// <summary>
/// Dynamically throttles Deep-Diving-Armory firearm casing ejection and muzzle flash particles
/// based on smoothed FPS and global particle-pool occupancy, using dual-threshold hysteresis to
/// prevent flickering. When active counts exceed the current budget:
///   - new spawns are blocked directly in ParticleManager.CreateParticle (zero allocation,
///     zero physics/collision update, zero rendering);
///   - excess long-lived casing particles have lifeTime expired so vanilla Update retires them
///     safely before collision checks or sub-emitters execute.
/// </summary>
internal static class DynamicalParticleEmitterPatch
{
    private const string SettingName = "DynamicalParticleEmitter";

    // Base thresholds under normal load (FPS >= 50 and pool usage < 65%).
    private const int BaseCasingStop = 60;
    private const int BaseCasingResume = 28;
    private const int BaseMuzzleStop = 18;
    private const int BaseMuzzleResume = 6;
    private const int BaseSparkStop = 40;
    private const int BaseSparkResume = 16;

    // Pressure-tier hysteresis thresholds.
    private const float HighPressureFpsEnter = 35f;
    private const float HighPressureFpsExit = 40f;
    private const float MidPressureFpsEnter = 50f;
    private const float MidPressureFpsExit = 55f;

    private const float HighPressurePoolEnter = 0.85f;
    private const float HighPressurePoolExit = 0.78f;
    private const float MidPressurePoolEnter = 0.65f;
    private const float MidPressurePoolExit = 0.55f;

    private const float NormalScale = 1.0f;
    private const float MidScale = 0.55f;
    private const float HighScale = 0.25f;

    private const double SettingsPollInterval = 0.25;

    private enum PressureLevel : byte
    {
        Normal,
        Medium,
        High,
    }

    private static AccessTools.FieldRef<ParticleManager, Particle[]>? _particlesRef;
    private static AccessTools.FieldRef<ParticleManager, int>? _particleCountRef;
    private static AccessTools.FieldRef<Particle, float>? _particleLifeTimeRef;
    private static DebugConsole.Command? _command;

    // Runtime configuration state.
    private static bool _settingsEnabled = true;
    private static bool? _manualOverride;
    private static double _lastSettingsPollTime;
    private static bool _installed;

    // Live budget and counters (updated on the client main thread only).
    private static PressureLevel _pressureLevel = PressureLevel.Normal;
    private static float _emaDt = 1f / 60f;
    private static int _casingStop = BaseCasingStop;
    private static int _casingResume = BaseCasingResume;
    private static int _muzzleStop = BaseMuzzleStop;
    private static int _muzzleResume = BaseMuzzleResume;
    private static int _sparkStop = BaseSparkStop;
    private static int _sparkResume = BaseSparkResume;

    private static int _activeCasings;
    private static int _pendingCasings;
    private static int _activeMuzzles;
    private static int _pendingMuzzles;
    private static int _activeSparks;
    private static int _pendingSparks;
    private static int _lastTotalParticles;
    private static int _lastMaxParticles;

    private static bool _suppressCasings;
    private static bool _suppressMuzzles;
    private static bool _suppressSparks;
    private static bool _needsResync;

    // Diagnostic counters.
    private static long _blockedCasingsTotal;
    private static long _blockedMuzzlesTotal;
    private static long _blockedSparksTotal;
    private static long _retiredCasingsTotal;

    private static bool IsActive => _manualOverride ?? _settingsEnabled;

    internal static void Install(Harmony harmony)
    {
        if (_installed) { return; }

        MethodInfo? createMethod = AccessTools.DeclaredMethod(
            typeof(ParticleManager),
            nameof(ParticleManager.CreateParticle),
            [
                typeof(ParticlePrefab),
                typeof(Vector2),
                typeof(Vector2),
                typeof(float),
                typeof(Hull),
                typeof(ParticleDrawOrder),
                typeof(float),
                typeof(float),
                typeof(Tuple<Vector2, Vector2>),
            ]);
        MethodInfo? updateMethod = AccessTools.DeclaredMethod(
            typeof(ParticleManager),
            nameof(ParticleManager.Update),
            [typeof(float)]);
        MethodInfo? clearMethod = AccessTools.DeclaredMethod(
            typeof(ParticleManager),
            nameof(ParticleManager.ClearParticles),
            Type.EmptyTypes);

        if (createMethod is null || updateMethod is null || clearMethod is null)
        {
            DebugConsole.ThrowError("[DynamicalParticleEmitter] Required ParticleManager method not found; module is disabled.");
            return;
        }

        FieldInfo? particlesField = AccessTools.Field(typeof(ParticleManager), "particles");
        FieldInfo? countField = AccessTools.Field(typeof(ParticleManager), "particleCount");
        FieldInfo? lifeTimeField = AccessTools.Field(typeof(Particle), "lifeTime");
        if (particlesField?.FieldType != typeof(Particle[]) ||
            countField?.FieldType != typeof(int) ||
            lifeTimeField?.FieldType != typeof(float))
        {
            DebugConsole.ThrowError("[DynamicalParticleEmitter] Required ParticleManager/Particle field not found; module is disabled.");
            return;
        }

        _particlesRef = AccessTools.FieldRefAccess<ParticleManager, Particle[]>(particlesField);
        _particleCountRef = AccessTools.FieldRefAccess<ParticleManager, int>(countField);
        _particleLifeTimeRef = AccessTools.FieldRefAccess<Particle, float>(lifeTimeField);

        harmony.Patch(createMethod, prefix: new HarmonyMethod(typeof(DynamicalParticleEmitterPatch), nameof(CreateParticlePrefix)));
        harmony.Patch(updateMethod, postfix: new HarmonyMethod(typeof(DynamicalParticleEmitterPatch), nameof(UpdatePostfix)));
        harmony.Patch(clearMethod, postfix: new HarmonyMethod(typeof(DynamicalParticleEmitterPatch), nameof(ClearParticlesPostfix)));

        RegisterCommand();
        _installed = true;
        DebugConsole.NewMessage("[DynamicalParticleEmitter] Installed.");
    }

    internal static void ClearRound()
    {
        ResetLiveCounters();
        _emaDt = 1f / 60f;
        _pressureLevel = PressureLevel.Normal;
        ApplyThresholds(NormalScale);
        _lastSettingsPollTime = 0.0;
    }

    internal static void Dispose()
    {
        if (_command is not null)
        {
            DebugConsole.Commands.Remove(_command);
            _command = null;
        }
        ResetLiveCounters();
        ResetDiagnostics();
        DynamicalParticleEmitterRules.Clear();
        _particlesRef = null;
        _particleCountRef = null;
        _particleLifeTimeRef = null;
        _manualOverride = null;
        _settingsEnabled = true;
        _lastSettingsPollTime = 0.0;
        _installed = false;
    }

    private static void ResetLiveCounters()
    {
        _activeCasings = 0;
        _pendingCasings = 0;
        _activeMuzzles = 0;
        _pendingMuzzles = 0;
        _activeSparks = 0;
        _pendingSparks = 0;
        _lastTotalParticles = 0;
        _lastMaxParticles = 0;
        _suppressCasings = false;
        _suppressMuzzles = false;
        _suppressSparks = false;
        _needsResync = false;
    }

    private static void ResetDiagnostics()
    {
        _blockedCasingsTotal = 0;
        _blockedMuzzlesTotal = 0;
        _blockedSparksTotal = 0;
        _retiredCasingsTotal = 0;
    }

    private static void ApplyThresholds(float scale)
    {
        _casingStop = Math.Max(4, (int)MathF.Round(BaseCasingStop * scale));
        _casingResume = Math.Max(1, Math.Min(_casingStop - 1, (int)MathF.Round(BaseCasingResume * scale)));
        _muzzleStop = Math.Max(2, (int)MathF.Round(BaseMuzzleStop * scale));
        _muzzleResume = Math.Max(1, Math.Min(_muzzleStop - 1, (int)MathF.Round(BaseMuzzleResume * scale)));
        _sparkStop = Math.Max(4, (int)MathF.Round(BaseSparkStop * scale));
        _sparkResume = Math.Max(1, Math.Min(_sparkStop - 1, (int)MathF.Round(BaseSparkResume * scale)));
    }

    private static void UpdatePressureTier(int totalParticles, int maxParticles)
    {
        float fps = _emaDt > 0.0001f ? 1f / _emaDt : 60f;
        float poolUsage = maxParticles > 0 ? (float)totalParticles / maxParticles : 0f;

        PressureLevel next = _pressureLevel switch
        {
            PressureLevel.High =>
                (fps < HighPressureFpsExit || poolUsage >= HighPressurePoolExit) ? PressureLevel.High
                : (fps < MidPressureFpsEnter || poolUsage >= MidPressurePoolEnter) ? PressureLevel.Medium
                : PressureLevel.Normal,
            PressureLevel.Medium =>
                (fps < HighPressureFpsEnter || poolUsage >= HighPressurePoolEnter) ? PressureLevel.High
                : (fps < MidPressureFpsExit || poolUsage >= MidPressurePoolExit) ? PressureLevel.Medium
                : PressureLevel.Normal,
            _ =>
                (fps < HighPressureFpsEnter || poolUsage >= HighPressurePoolEnter) ? PressureLevel.High
                : (fps < MidPressureFpsEnter || poolUsage >= MidPressurePoolEnter) ? PressureLevel.Medium
                : PressureLevel.Normal,
        };

        if (next != _pressureLevel)
        {
            _pressureLevel = next;
            ApplyThresholds(next switch
            {
                PressureLevel.High => HighScale,
                PressureLevel.Medium => MidScale,
                _ => NormalScale,
            });
        }
    }

    private static bool CreateParticlePrefix(ParticlePrefab? prefab, ref Particle? __result)
    {
        if (!IsActive || prefab is null || !DynamicalParticleEmitterRules.HasTargets)
        {
            return true;
        }

        if (DynamicalParticleEmitterRules.CasingPrefabs.Contains(prefab))
        {
            if (_suppressCasings || _activeCasings + _pendingCasings >= _casingStop)
            {
                _suppressCasings = true;
                _blockedCasingsTotal++;
                __result = null;
                return false;
            }
            _pendingCasings++;
            return true;
        }

        if (DynamicalParticleEmitterRules.MuzzlePrefabs.Contains(prefab))
        {
            if (_suppressMuzzles || _activeMuzzles + _pendingMuzzles >= _muzzleStop)
            {
                _suppressMuzzles = true;
                _blockedMuzzlesTotal++;
                __result = null;
                return false;
            }
            _pendingMuzzles++;
            return true;
        }

        if (DynamicalParticleEmitterRules.SparkPrefabs.Contains(prefab))
        {
            if (_suppressSparks || _activeSparks + _pendingSparks >= _sparkStop)
            {
                _suppressSparks = true;
                _blockedSparksTotal++;
                __result = null;
                return false;
            }
            _pendingSparks++;
            return true;
        }

        return true;
    }

    private static void UpdatePostfix(ParticleManager __instance, float deltaTime)
    {
        double now = Timing.TotalTime;
        if (now - _lastSettingsPollTime >= SettingsPollInterval || _lastSettingsPollTime == 0.0)
        {
            _lastSettingsPollTime = now;
            bool nextEnabled = PluginSettings.GetBool(SettingName, true);
            if (nextEnabled && !_settingsEnabled) { _needsResync = true; }
            _settingsEnabled = nextEnabled;
        }

        if (deltaTime > 0.0001f)
        {
            float clampedDt = Math.Clamp(deltaTime, 0.001f, 0.25f);
            _emaDt = _emaDt * 0.9f + clampedDt * 0.1f;
        }

        if (!IsActive || !DynamicalParticleEmitterRules.HasTargets)
        {
            _suppressCasings = false;
            _suppressMuzzles = false;
            _suppressSparks = false;
            _pendingCasings = 0;
            _pendingMuzzles = 0;
            _pendingSparks = 0;
            return;
        }

        var countRef = _particleCountRef;
        var particlesRef = _particlesRef;
        var lifeTimeRef = _particleLifeTimeRef;
        if (countRef is null || particlesRef is null || lifeTimeRef is null) { return; }

        int totalCount = countRef(__instance);
        int maxCount = __instance.MaxParticles;
        _lastTotalParticles = totalCount;
        _lastMaxParticles = maxCount;

        UpdatePressureTier(totalCount, maxCount);

        // Zero-scan idle fast path when no tracked casing, muzzle flash, or spark particle exists.
        if (!_needsResync &&
            _activeCasings == 0 && _pendingCasings == 0 &&
            _activeMuzzles == 0 && _pendingMuzzles == 0 &&
            _activeSparks == 0 && _pendingSparks == 0)
        {
            _suppressCasings = false;
            _suppressMuzzles = false;
            _suppressSparks = false;
            return;
        }
        _needsResync = false;

        Particle?[]? particles = particlesRef(__instance);
        if (particles is null || totalCount <= 0)
        {
            ResetLiveCounters();
            return;
        }

        int limit = Math.Min(totalCount, particles.Length);
        int casings = 0;
        int muzzles = 0;
        int sparks = 0;
        int retiredNow = 0;
        int casingStop = _casingStop;
        var casingSet = DynamicalParticleEmitterRules.CasingPrefabs;
        var muzzleSet = DynamicalParticleEmitterRules.MuzzlePrefabs;
        var sparkSet = DynamicalParticleEmitterRules.SparkPrefabs;

        for (int i = 0; i < limit; i++)
        {
            Particle? p = particles[i];
            if (p is null) { continue; }
            ParticlePrefab? prefab = p.Prefab;
            if (prefab is null) { continue; }

            if (casingSet.Contains(prefab))
            {
                if (casings >= casingStop)
                {
                    // Setting lifeTime to 0 (keeping totalLifeTime untouched) lets vanilla Update retire
                    // the particle before CollisionUpdate or sub-emitters run, without mutating pool order.
                    ref float lifeTime = ref lifeTimeRef(p);
                    if (lifeTime > 0f)
                    {
                        lifeTime = 0f;
                        retiredNow++;
                    }
                    continue;
                }
                casings++;
            }
            else if (muzzleSet.Contains(prefab))
            {
                muzzles++;
            }
            else if (sparkSet.Contains(prefab))
            {
                sparks++;
            }
        }

        _activeCasings = casings;
        _activeMuzzles = muzzles;
        _activeSparks = sparks;
        _pendingCasings = 0;
        _pendingMuzzles = 0;
        _pendingSparks = 0;
        _retiredCasingsTotal += retiredNow;

        if (_suppressCasings)
        {
            if (casings <= _casingResume) { _suppressCasings = false; }
        }
        else if (casings >= _casingStop)
        {
            _suppressCasings = true;
        }

        if (_suppressMuzzles)
        {
            if (muzzles <= _muzzleResume) { _suppressMuzzles = false; }
        }
        else if (muzzles >= _muzzleStop)
        {
            _suppressMuzzles = true;
        }

        if (_suppressSparks)
        {
            if (sparks <= _sparkResume) { _suppressSparks = false; }
        }
        else if (sparks >= _sparkStop)
        {
            _suppressSparks = true;
        }
    }

    private static void ClearParticlesPostfix() => ResetLiveCounters();

    private static void RegisterCommand()
    {
        if (DebugConsole.FindCommand("deepparticle") is not null) { return; }
        _command = new DebugConsole.Command(
            "deepparticle|dpe",
            "deepparticle [status|on|off|auto|reset]: inspect or toggle DynamicalParticleEmitter.",
            args =>
            {
                string sub = args.Length > 0 ? args[0].Trim().ToLowerInvariant() : "status";
                switch (sub)
                {
                    case "on":
                        _manualOverride = true;
                        _needsResync = true;
                        DebugConsole.NewMessage("[DynamicalParticleEmitter] Forced ON (session only).");
                        break;
                    case "off":
                        _manualOverride = false;
                        _suppressCasings = false;
                        _suppressMuzzles = false;
                        _suppressSparks = false;
                        DebugConsole.NewMessage("[DynamicalParticleEmitter] Forced OFF (session only).");
                        break;
                    case "auto":
                        _manualOverride = null;
                        _needsResync = true;
                        _lastSettingsPollTime = 0.0;
                        DebugConsole.NewMessage("[DynamicalParticleEmitter] Restored to PluginSettings.");
                        break;
                    case "reset":
                        ResetDiagnostics();
                        DebugConsole.NewMessage("[DynamicalParticleEmitter] Diagnostic counters reset.");
                        break;
                    default:
                        PrintStatus();
                        break;
                }
            });
        DebugConsole.Commands.Add(_command);
    }

    private static void PrintStatus()
    {
        float fps = _emaDt > 0.0001f ? 1f / _emaDt : 0f;
        string mode = _manualOverride.HasValue
            ? (_manualOverride.Value ? "forced ON" : "forced OFF")
            : (_settingsEnabled ? "ON (settings)" : "OFF (settings)");
        DebugConsole.NewMessage(
            $"[DynamicalParticleEmitter] {mode} | tier={_pressureLevel} | emaFPS={fps:0.0} | pool={_lastTotalParticles}/{_lastMaxParticles}");
        DebugConsole.NewMessage(
            $"  targets: casings={DynamicalParticleEmitterRules.CasingPrefabs.Count}, muzzle={DynamicalParticleEmitterRules.MuzzlePrefabs.Count}, sparks={DynamicalParticleEmitterRules.SparkPrefabs.Count}");
        DebugConsole.NewMessage(
            $"  casing: active={_activeCasings} (pending={_pendingCasings}), stop/resume={_casingStop}/{_casingResume}, suppressed={_suppressCasings}, blocked={_blockedCasingsTotal}, retired={_retiredCasingsTotal}");
        DebugConsole.NewMessage(
            $"  muzzle: active={_activeMuzzles} (pending={_pendingMuzzles}), stop/resume={_muzzleStop}/{_muzzleResume}, suppressed={_suppressMuzzles}, blocked={_blockedMuzzlesTotal}");
        DebugConsole.NewMessage(
            $"  sparks: active={_activeSparks} (pending={_pendingSparks}), stop/resume={_sparkStop}/{_sparkResume}, suppressed={_suppressSparks}, blocked={_blockedSparksTotal}");
    }
}
