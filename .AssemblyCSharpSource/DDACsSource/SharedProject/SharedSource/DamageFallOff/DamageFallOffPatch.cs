using System.Globalization;
using Barotrauma.Items.Components;
using VCE_VirtualizedMagazine;

namespace DamageFallOff;

/// <summary>
/// Applies the <c>DeepDamageFallOffAll</c> element of the fired round (see <see cref="DamageFallOffRules"/>).
/// Ported from Lua/Scripts/PeachTechnology/DamageFallOffAll.lua.
///
/// The Lua decided the profile from talent markers written onto the shooter and from the
/// <c>deep_condition_100</c> gun tag. Both are gone: the round that was fired is the single source of
/// truth, and virtualized rounds are resolved through the magazine's top identifier (the same value
/// the projectile data was parsed from, right before the shot).
///
/// Two prefixes, matching the Lua's two hooks:
///   A. Character.ApplyAttack records the multiplier of this shot (distance, water, leviathan);
///   B. CharacterHealth.ApplyDamage scales the affliction strengths before they are applied.
/// The hand-off is a thread-static token: both calls happen synchronously on the same thread inside
/// one shot, so no per-character table or TTL is needed, and an unrelated damage source cannot pick
/// up a stale multiplier.
///
/// The <c>deepfalloff</c> console command reports the rule table, traces the resolution of each shot
/// and runs a synthetic two-distance hit probe, so a falloff regression can be diagnosed from one
/// console line instead of guessing which link broke.
/// </summary>
internal static class DamageFallOffPatch
{
    private const string LogPrefix = "[DamageFallOff] ";

    /// <summary>Below this distance the shot counts as point-blank and is never reduced.</summary>
    private const float MeleeThreshold = 150f;

    /// <summary>Original Lua constant: humans count as leviathans above this mass.</summary>
    private const float LeviathanMassThreshold = 3000f;

    private static readonly Identifier VirtualizedProjectileId = new("VCE_VirtualizedProjectile");
    private static readonly Identifier GunshotWoundId = new("gunshotwound");

    /// <summary>
    /// "Underwater Drag Optimization" weapon chip. The Lua gave the shooter a talent marker while the
    /// chip was mounted on a held weapon; reading the accessory from the firing weapon keeps the module
    /// independent of AdjustEquipmentStatvalue.lua (whose scripts can fail across campaign rounds on a
    /// server) and needs no marker bookkeeping. A mounted chip cancels the in-water multiplier only,
    /// exactly like the Lua's <c>inWater = false</c>.
    /// </summary>
    private static readonly Identifier InWaterChipId = new("chip_gun_in_water");

    private readonly struct PendingState
    {
        internal readonly bool Active;
        internal readonly ushort TargetId;
        internal readonly float Multiplier;

        internal PendingState(bool active, ushort targetId, float multiplier)
        {
            Active = active;
            TargetId = targetId;
            Multiplier = multiplier;
        }
    }

    /// <summary>
    /// Raw values of the last resolved shot on this thread, filled by <see cref="RecordShot"/> and
    /// <see cref="ScaleAfflictions"/>. Struct writes only: the hot path never formats anything, the
    /// deepfalloff command does the formatting on demand.
    /// </summary>
    private struct ShotTrace
    {
        internal Identifier Source;
        internal ushort Target;
        internal float Distance;
        internal float Multiplier;
        internal bool SourceRemoved;
        internal bool Resolved;
        internal bool Water;
        internal bool Leviathan;
        internal bool Consumed;
        internal byte Outcome; // 0 = skipped (no attacker), 1 = rule missed, 2 = no reduction, 3 = armed
    }

    [ThreadStatic] private static float pendingMultiplier;
    [ThreadStatic] private static ushort pendingTargetId;
    [ThreadStatic] private static bool pending;
    [ThreadStatic] private static ShotTrace lastShot;

    /// <summary>Set only while the deepfalloff probe is applying its synthetic hits.</summary>
    [ThreadStatic] private static bool probing;

    private static bool traceOn;
    private static DebugConsole.Command? command;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? applyAttack = AccessTools.DeclaredMethod(typeof(Character), "ApplyAttack",
            [typeof(Character), typeof(Vector2), typeof(Attack), typeof(float), typeof(Vector2),
             typeof(bool), typeof(Limb), typeof(float)]);
        if (applyAttack is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.ApplyAttack not found; ammo damage falloff is disabled.");
            return;
        }

        MethodInfo? applyDamage = AccessTools.DeclaredMethod(typeof(CharacterHealth), "ApplyDamage",
            [typeof(Limb), typeof(AttackResult), typeof(bool), typeof(bool)]);
        if (applyDamage is null)
        {
            DebugConsole.ThrowError(LogPrefix + "CharacterHealth.ApplyDamage not found; ammo damage falloff is disabled.");
            return;
        }

        harmony.Patch(applyAttack,
            prefix: new HarmonyMethod(typeof(DamageFallOffPatch), nameof(RecordShot)),
            finalizer: new HarmonyMethod(typeof(DamageFallOffPatch), nameof(RestoreToken)));
        harmony.Patch(applyDamage, prefix: new HarmonyMethod(typeof(DamageFallOffPatch), nameof(ScaleAfflictions)));

        // Diagnostic only: while the probe runs, report the strength the applier actually receives.
        // The 5-parameter overload serves both limb-specific and whole-body applications.
        MethodInfo? addLimbAffliction = FindAddLimbAffliction();
        if (addLimbAffliction is not null)
        {
            harmony.Patch(addLimbAffliction,
                prefix: new HarmonyMethod(typeof(DamageFallOffPatch), nameof(DumpLimbAffliction)));
        }

        DebugConsole.NewMessage(LogPrefix + "ranged damage follows the DeepDamageFallOffAll element of the fired round.");
        RegisterCommand();
    }

    /// <summary>Drops a token left over from an interrupted shot (also called on round end).</summary>
    internal static void Clear()
    {
        pending = false;
        pendingTargetId = 0;
        pendingMultiplier = 1f;
    }

    internal static void Dispose()
    {
        traceOn = false;
        if (command is not null)
        {
            DebugConsole.Commands.Remove(command);
            command = null;
        }
    }

    private static void RecordShot(Character __instance, Character? attacker, Attack? attack, out PendingState __state)
    {
        __state = new PendingState(pending, pendingTargetId, pendingMultiplier);
        pending = false;
        pendingTargetId = 0;
        pendingMultiplier = 1f;

        lastShot = default;
        if (attacker is null || attacker.Removed || __instance.Removed) { return; }

        Item? source = attack?.SourceItem;
        lastShot.Source = source?.Prefab.Identifier ?? Identifier.Empty;
        lastShot.SourceRemoved = source is { Removed: true };
        lastShot.Target = __instance.ID;
        lastShot.Distance = Vector2.Distance(attacker.WorldPosition, __instance.WorldPosition);

        if (!TryResolveRule(source, out DamageFallOffRule rule))
        {
            lastShot.Outcome = 1;
            TraceShot();
            return;
        }

        float multiplier = 1f;
        if (lastShot.Distance > MeleeThreshold) { multiplier *= rule.DistanceMultiplier(lastShot.Distance); }

        bool inWater = rule.InWaterMultiplier < 1f && (attacker.InWater || __instance.InWater) && !HasInWaterChip(source);
        if (inWater)
        {
            multiplier *= rule.InWaterMultiplier;
            lastShot.Water = true;
        }
        bool leviathan = rule.LeviathanMultiplier < 1f && attacker.IsHuman && __instance.Mass >= LeviathanMassThreshold;
        if (leviathan)
        {
            multiplier *= rule.LeviathanMultiplier;
            lastShot.Leviathan = true;
        }

        lastShot.Resolved = true;
        lastShot.Multiplier = multiplier;
        if (multiplier >= 1f)
        {
            lastShot.Outcome = 2;
            TraceShot();
            return;
        }
        pendingTargetId = __instance.ID;
        pendingMultiplier = multiplier;
        pending = true;
        lastShot.Outcome = 3;
        TraceShot();
    }

    /// <summary>
    /// Always runs when ApplyAttack exits (including early returns and exceptions) so an attack that
    /// never reaches ApplyDamage cannot leave a stale multiplier armed for unrelated damage, and
    /// nested attacks restore their enclosing state.
    /// </summary>
    private static Exception? RestoreToken(PendingState __state, Exception? __exception)
    {
        pending = __state.Active;
        pendingTargetId = __state.TargetId;
        pendingMultiplier = __state.Multiplier;
        return __exception;
    }

    /// <summary>
    /// Resolves the round that produced the attack. Projectiles report the projectile item as their
    /// source; a virtualized round is a placeholder whose real ammo is the magazine's top identifier
    /// (the magazine pops it only after the shot, so it still names the round being fired).
    /// A physically fired round is dropped out of the gun mid-shot and removed with a short delay, but
    /// prefab data is immutable content, so the direct lookup deliberately works past <c>Removed</c>.
    /// </summary>
    private static bool TryResolveRule(Item? source, out DamageFallOffRule rule)
    {
        rule = default;
        if (source is null) { return false; }

        ItemPrefab prefab = source.Prefab;
        if (prefab.Identifier == VirtualizedProjectileId)
        {
            if (source.Removed ||
                source.ParentInventory is not ItemInventory { Container: VirtualizedMagazine magazine }) { return false; }
            Identifier ammo = magazine.TopIdentifier;
            if (ammo.IsEmpty) { return false; }
            if (!ItemPrefab.Prefabs.TryGet(ammo, out ItemPrefab? ammoPrefab) || ammoPrefab is null) { return false; }
            prefab = ammoPrefab;
        }

        return DamageFallOffRules.TryGet(prefab.UintIdentifier, out rule);
    }

    /// <summary>
    /// Whether the weapon that fired this shot carries the underwater chip. Only in-water shots whose
    /// round declares <c>deep_inwatermultiplier</c> reach this check, so the launched-item lookup and the
    /// container walk stay off the common path. The launcher comes from the same helper the chip
    /// modules use, so a virtualized round resolves to the weapon that owns the magazine.
    /// </summary>
    private static bool HasInWaterChip(Item? source)
    {
        Item? gun = PeachCombatHelper.SourceGun.Find(source);
        ItemInventory? own = gun?.OwnInventory;
        if (own is null) { return false; }

        foreach (Item contained in own.AllItems)
        {
            if (contained is null || contained.Removed) { continue; }
            if (contained.Prefab.Identifier == InWaterChipId) { return true; }
        }
        return false;
    }

    private static void ScaleAfflictions(CharacterHealth __instance, AttackResult attackResult)
    {
        if (!pending) { return; }
        if (__instance.Character is not { } target || target.ID != pendingTargetId) { return; }
        // One shot can trigger several damage applications on the same target before ApplyAttack
        // returns: talent abilities run inside Limb.AddDamage and apply their own afflictions
        // through additional ApplyDamage calls. Consuming the token on the first call let that
        // talent damage steal the multiplier, leaving the round's own afflictions unscaled. The
        // token therefore stays armed for the whole ApplyAttack window; its finalizer clears it.
        lastShot.Consumed = true;
        float multiplier = pendingMultiplier;
        if (multiplier >= 1f || attackResult.Afflictions is null) { return; }

        var afflictions = attackResult.Afflictions;
        for (int i = 0; i < afflictions.Count; i++)
        {
            Affliction? affliction = afflictions[i];
            if (affliction is null) { continue; }
            if (probing)
            {
                DebugConsole.NewMessage($"{LogPrefix}probe: ApplyDamage prefix sees " +
                    $"{affliction.Identifier.Value} {affliction.Strength:0.####}, scaling to {affliction.Strength * multiplier:0.####}.");
            }
            affliction.Strength *= multiplier;
        }
    }

    /// <summary>Finds the 5-parameter AddLimbAffliction by shape; its first parameter type is private.</summary>
    private static MethodInfo? FindAddLimbAffliction()
    {
        foreach (MethodInfo method in AccessTools.GetDeclaredMethods(typeof(CharacterHealth)))
        {
            if (!string.Equals(method.Name, "AddLimbAffliction", StringComparison.Ordinal)) { continue; }
            ParameterInfo[] parameters = method.GetParameters();
            if (parameters.Length != 5) { continue; }
            if (parameters[1].ParameterType != typeof(Limb) ||
                parameters[2].ParameterType != typeof(Affliction)) { continue; }
            return method;
        }
        return null;
    }

    private static void DumpLimbAffliction(Affliction? newAffliction)
    {
        if (!probing || newAffliction is null) { return; }
        DebugConsole.NewMessage($"{LogPrefix}probe: AddLimbAffliction receives " +
            $"{newAffliction.Identifier.Value} {newAffliction.Strength:0.####}.");
    }

    private static void TraceShot()
    {
        if (!traceOn) { return; }
        DebugConsole.NewMessage(LogPrefix + DescribeShot());
    }

    private static string DescribeShot()
    {
        ShotTrace shot = lastShot;
        if (shot.Outcome == 0 && shot.Source.IsEmpty) { return "no shot traced yet"; }
        string outcome = shot.Outcome switch
        {
            1 => "rule missed",
            2 => "no reduction",
            3 => "armed",
            _ => "skipped (no attacker)"
        };
        return $"shot {shot.Source.Value}(removed={shot.SourceRemoved}) -> id {shot.Target}: " +
            $"d={shot.Distance:0} mult={shot.Multiplier:0.####} water={shot.Water} leviathan={shot.Leviathan} " +
            $"{outcome}{(shot.Consumed ? ", consumed" : "")}";
    }

    private static void RegisterCommand()
    {
        if (command is not null) { return; }
        command = new DebugConsole.Command("deepfalloff",
            "deepfalloff [trace|probe [itemId] [nearCm] [farCm]]: report falloff rules, trace each shot, or run a synthetic hit probe.",
            RunCommand);
        DebugConsole.Commands.Add(command);
    }

    private static void RunCommand(string[] args)
    {
        string sub = args.Length > 0 ? args[0].ToLowerInvariant() : "status";
        switch (sub)
        {
            case "trace":
                traceOn = !traceOn;
                DebugConsole.NewMessage($"{LogPrefix}per-shot trace {(traceOn ? "on" : "off")}: fire a round and read the console.");
                return;
            case "probe":
                RunProbe(args);
                return;
            default:
                DebugConsole.NewMessage(
                    $"{LogPrefix}{DamageFallOffRules.Count} falloff rule(s); " +
                    $"deep_12shell_lead={RuleState("deep_12shell_lead")}, shotgunshell={RuleState("shotgunshell")}, " +
                    $"trace={(traceOn ? "on" : "off")}; last shot: {DescribeShot()}.");
                return;
        }
    }

    private static string RuleState(string itemId) =>
        DamageFallOffRules.Has(new Identifier(itemId)) ? "rule" : "MISSING";

    /// <summary>
    /// Synthetic two-distance hit with the round's own projectile attack: the same chain a real
    /// shot walks (ApplyAttack -> DamageLimb -> ApplyDamage), at controlled distances. The near/far
    /// ratio isolates the distance multiplier from armor, water and stacking effects.
    /// </summary>
    private static void RunProbe(string[] args)
    {
        Identifier itemId = args.Length > 1 ? new Identifier(args[1]) : new Identifier("deep_12shell_lead");
        float nearDistance = ParseDistance(args, 2, 60f);
        float farDistance = ParseDistance(args, 3, 1100f);

        Character? attacker = Character.Controlled;
        if (attacker is not { Removed: false, IsDead: false })
        {
            attacker = null;
            foreach (Character candidate in Character.CharacterList)
            {
                if (candidate is { IsHuman: true, Removed: false, IsDead: false }) { attacker = candidate; break; }
            }
        }
        if (attacker is null)
        {
            DebugConsole.NewMessage(LogPrefix + "probe needs a living character in a running round.");
            return;
        }

        Character? target = null;
        CharacterTeamType savedTeam = CharacterTeamType.None;
        foreach (Character candidate in Character.CharacterList)
        {
            if (candidate is { Removed: false, IsDead: false, IsHuman: true } && candidate != attacker &&
                candidate.TeamID != attacker.TeamID)
            {
                target = candidate;
                break;
            }
        }
        if (target is null)
        {
            // Only friendly characters around: dodge the vanilla friendly-fire gate for the probe.
            foreach (Character candidate in Character.CharacterList)
            {
                if (candidate is { Removed: false, IsDead: false, IsHuman: true } && candidate != attacker)
                {
                    target = candidate;
                    savedTeam = candidate.TeamID;
                    target.TeamID = CharacterTeamType.None;
                    break;
                }
            }
        }
        if (target is null)
        {
            DebugConsole.NewMessage(LogPrefix + "probe needs a second character in the round.");
            return;
        }

        if (!ItemPrefab.Prefabs.TryGet(itemId, out ItemPrefab? prefab) || prefab is null)
        {
            DebugConsole.NewMessage($"{LogPrefix}probe: no item prefab \"{itemId.Value}\".");
            return;
        }
        Item? round = null;
        foreach (Item candidate in Item.ItemList)
        {
            if (candidate is { Removed: false } && candidate.Prefab.Identifier == itemId) { round = candidate; break; }
        }
        bool spawned = false;
        if (round is null)
        {
            round = new Item(prefab, attacker.WorldPosition, attacker.Submarine);
            spawned = true;
        }
        if (round.GetComponent<Projectile>() is not { Attack: { } attack })
        {
            DebugConsole.NewMessage($"{LogPrefix}probe: \"{itemId.Value}\" has no projectile attack.");
            return;
        }
        Limb? limb = target.AnimController?.GetLimb(LimbType.Torso);
        if (limb is null)
        {
            DebugConsole.NewMessage(LogPrefix + "probe: target has no torso limb.");
            return;
        }

        try
        {
            probing = true;
            target.TeleportTo(attacker.WorldPosition + new Vector2(0f, nearDistance));
            float before = target.CharacterHealth.GetAfflictionStrengthByIdentifier(GunshotWoundId, true);
            AttackResult nearResult = target.ApplyAttack(attacker, target.WorldPosition, attack, 0.016f, target.WorldPosition, true, limb, 0f);
            float nearHit = target.CharacterHealth.GetAfflictionStrengthByIdentifier(GunshotWoundId, true) - before;
            DumpResult("near", in nearResult);

            target.TeleportTo(attacker.WorldPosition + new Vector2(0f, farDistance));
            before = target.CharacterHealth.GetAfflictionStrengthByIdentifier(GunshotWoundId, true);
            AttackResult farResult = target.ApplyAttack(attacker, target.WorldPosition, attack, 0.016f, target.WorldPosition, true, limb, 0f);
            float farHit = target.CharacterHealth.GetAfflictionStrengthByIdentifier(GunshotWoundId, true) - before;
            DumpResult("far", in farResult);

            float ratio = nearHit > 0f ? farHit / nearHit : 0f;
            DebugConsole.NewMessage(
                $"{LogPrefix}probe {itemId.Value}{(spawned ? " (spawned for the probe)" : "")}: " +
                $"near({nearDistance:0})=+{nearHit:0.###}, far({farDistance:0})=+{farHit:0.###}, ratio={ratio:0.####} " +
                $"(expect ~0.2083 at 1100cm, ~0.05 past the end distance); " +
                $"in water: attacker={attacker.InWater}, target={target.InWater}.");
            DebugConsole.NewMessage($"{LogPrefix}far hit resolution: {DescribeShot()}");
        }
        finally
        {
            probing = false;
            if (savedTeam != CharacterTeamType.None) { target.TeamID = savedTeam; }
        }
    }

    /// <summary>Reports the per-affliction strengths of one probe hit after ApplyAttack returned.</summary>
    private static void DumpResult(string label, in AttackResult result)
    {
        if (result.Afflictions is not { } afflictions) { return; }
        for (int i = 0; i < afflictions.Count; i++)
        {
            Affliction? affliction = afflictions[i];
            if (affliction is null) { continue; }
            DebugConsole.NewMessage($"{LogPrefix}probe: {label} hit returned " +
                $"{affliction.Identifier.Value} {affliction.Strength:0.####}.");
        }
    }

    private static float ParseDistance(string[] args, int index, float fallback) =>
        args.Length > index &&
        float.TryParse(args[index], NumberStyles.Float, CultureInfo.InvariantCulture, out float value) &&
        float.IsFinite(value) && value >= 0f
            ? value
            : fallback;
}
