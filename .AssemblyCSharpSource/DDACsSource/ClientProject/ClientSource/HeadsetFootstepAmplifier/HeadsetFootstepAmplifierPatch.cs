using Barotrauma.Sounds;

namespace HeadsetFootstepAmplifier;

/// <summary>
/// Client-only footstep sound amplifier and door-muffle penetration driven by XML attributes on
/// equipped headsets/helmets.
///
/// Key optimizations over the retired Lua script:
///   - Event-driven equipment cache (CharacterInventory.PutItem / RemoveItem) with lazy refresh on
///     controlled-character switch or revive: ZERO 0.5s polling think loop and instant 0ms response;
///   - O(1) UintIdentifier lookup with zero allocations on the sound hot path;
///   - Hooks SoundPlayer.PlaySound(Sound, ...) directly so volume/range use the already-resolved
///     Sound.BaseGain / Sound.BaseFar (ZERO duplicate SoundPlayer.GetSound LINQ scans!) and
///     door penetration sets ignoreMuffling=true upfront, completely eliminating both the
///     SoundPlayer.ShouldMuffleSound Harmony patch and vanilla Hull.GetApproximateDistance BFS;
///   - Early producer filtering in Ragdoll.PlayImpactSound (skips monsters and self when
///     deep_selffootstepvolumemult == 1) plus strict Prefix + Finalizer context scoping.
/// </summary>
internal static class HeadsetFootstepAmplifierPatch
{
    private const string LogPrefix = "[HeadsetFootstepAmplifier] ";
    private const string FootstepPrefix = "footstep";

    private static Character? _lastControlled;
    private static bool _hasActiveRule;
    private static FootstepAmpRule _activeRule;
    private static bool _dirty = true;

    // Strict call-stack scoped state maintained via Prefix + Finalizer.
    // _activeFootstepTarget: 0 = inactive, 1 = other human, 2 = controlled self.
    private static byte _activeImpactKind;
    private static byte _activeFootstepKind;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? playImpact = AccessTools.DeclaredMethod(typeof(Ragdoll), nameof(Ragdoll.PlayImpactSound),
            [typeof(Limb)]);
        MethodInfo? playSoundTag = AccessTools.DeclaredMethod(typeof(SoundPlayer), nameof(SoundPlayer.PlaySound),
            [typeof(string), typeof(Vector2), typeof(float?), typeof(float?), typeof(Hull)]);
        MethodInfo? playSoundInner = AccessTools.DeclaredMethod(typeof(SoundPlayer), nameof(SoundPlayer.PlaySound),
            [typeof(Sound), typeof(Vector2), typeof(float?), typeof(float?), typeof(float?), typeof(Hull), typeof(bool), typeof(bool)]);
        MethodInfo? putItem = AccessTools.DeclaredMethod(typeof(CharacterInventory), nameof(CharacterInventory.PutItem),
            [typeof(Item), typeof(int), typeof(Character), typeof(bool), typeof(bool), typeof(bool)]);
        MethodInfo? removeItem = AccessTools.DeclaredMethod(typeof(CharacterInventory), nameof(CharacterInventory.RemoveItem),
            [typeof(Item), typeof(bool)]);

        if (playImpact is null || playSoundTag is null || playSoundInner is null)
        {
            DebugConsole.ThrowError(LogPrefix + "required audio hook target missing; footstep amplifier is disabled.");
            return;
        }

        harmony.Patch(playImpact,
            prefix: new HarmonyMethod(typeof(HeadsetFootstepAmplifierPatch), nameof(OnPlayImpactSoundPrefix)),
            finalizer: new HarmonyMethod(typeof(HeadsetFootstepAmplifierPatch), nameof(OnPlayImpactSoundFinalizer)));

        harmony.Patch(playSoundTag,
            prefix: new HarmonyMethod(typeof(HeadsetFootstepAmplifierPatch), nameof(OnPlaySoundTagPrefix)),
            finalizer: new HarmonyMethod(typeof(HeadsetFootstepAmplifierPatch), nameof(OnPlaySoundTagFinalizer)));

        harmony.Patch(playSoundInner,
            prefix: new HarmonyMethod(typeof(HeadsetFootstepAmplifierPatch), nameof(OnPlaySoundInnerPrefix)));

        if (putItem is not null)
        {
            harmony.Patch(putItem, postfix: new HarmonyMethod(typeof(HeadsetFootstepAmplifierPatch), nameof(OnPutItemPostfix)));
        }
        if (removeItem is not null)
        {
            harmony.Patch(removeItem, postfix: new HarmonyMethod(typeof(HeadsetFootstepAmplifierPatch), nameof(OnRemoveItemPostfix)));
        }

        DebugConsole.NewMessage(LogPrefix + "footstep amplification and door penetration hooks installed.");
    }

    internal static void MarkDirty() => _dirty = true;

    internal static void ClearRound()
    {
        _lastControlled = null;
        _hasActiveRule = false;
        _activeRule = default;
        _dirty = true;
        _activeImpactKind = 0;
        _activeFootstepKind = 0;
    }

    internal static void Clear() => ClearRound();

    private static void OnPutItemPostfix(CharacterInventory __instance, int i)
    {
        if (!HeadsetFootstepAmplifierRules.HasRules) { return; }
        if (!ReferenceEquals(__instance.Owner, Character.Controlled)) { return; }
        if (i < 0 || i >= __instance.SlotTypes.Length || __instance.SlotTypes[i] == InvSlotType.Any) { return; }
        _dirty = true;
    }

    private static void OnRemoveItemPostfix(CharacterInventory __instance)
    {
        if (!HeadsetFootstepAmplifierRules.HasRules) { return; }
        if (!ReferenceEquals(__instance.Owner, Character.Controlled)) { return; }
        _dirty = true;
    }

    private static void EnsureActiveRule(Character? controlled)
    {
        if (controlled is null || controlled.Removed || controlled.IsDead)
        {
            _lastControlled = null;
            _hasActiveRule = false;
            _activeRule = default;
            _dirty = true;
            return;
        }

        if (!ReferenceEquals(controlled, _lastControlled))
        {
            _lastControlled = controlled;
            _dirty = true;
        }
        if (!_dirty) { return; }

        _dirty = false;
        _hasActiveRule = false;
        _activeRule = default;

        CharacterInventory? inv = controlled.Inventory;
        if (inv is null) { return; }

        InvSlotType[] slotTypes = inv.SlotTypes;
        bool found = false;
        FootstepAmpRule best = default;

        for (int i = 0; i < slotTypes.Length; i++)
        {
            InvSlotType slot = slotTypes[i];
            if (slot == InvSlotType.Any || slot == InvSlotType.None) { continue; }

            Item? item = inv.GetItemAt(i);
            if (item is null || item.Removed) { continue; }
            if (!HeadsetFootstepAmplifierRules.TryGet(item.Prefab.UintIdentifier, out FootstepAmpRule candidate))
            {
                continue;
            }

            if (!found || IsHigherPriority(candidate, best))
            {
                found = true;
                best = candidate;
            }
        }

        _hasActiveRule = found;
        _activeRule = best;
    }

    private static bool IsHigherPriority(in FootstepAmpRule a, in FootstepAmpRule b)
    {
        if (a.Priority != b.Priority) { return a.Priority > b.Priority; }
        if (a.RangeMult != b.RangeMult) { return a.RangeMult > b.RangeMult; }
        return a.PrefabUintId < b.PrefabUintId;
    }

    private static void OnPlayImpactSoundPrefix(Ragdoll __instance, out byte __state)
    {
        __state = _activeImpactKind;
        _activeImpactKind = 0;

        if (!HeadsetFootstepAmplifierRules.HasRules) { return; }

        Character? producer = __instance?.Character;
        if (producer is null) { return; }

        Character? controlled = Character.Controlled;
        EnsureActiveRule(controlled);
        if (!_hasActiveRule || controlled is null) { return; }

        if (ReferenceEquals(producer, controlled))
        {
            if (_activeRule.SelfVolumeMult != 1f)
            {
                _activeImpactKind = 2;
            }
        }
        else if (producer.IsHuman)
        {
            _activeImpactKind = 1;
        }
    }

    private static Exception? OnPlayImpactSoundFinalizer(byte __state, Exception? __exception)
    {
        _activeImpactKind = __state;
        return __exception;
    }

    private static void OnPlaySoundTagPrefix(string soundTag, out byte __state)
    {
        __state = _activeFootstepKind;
        _activeFootstepKind = 0;

        byte impactKind = _activeImpactKind;
        if (impactKind == 0 || string.IsNullOrEmpty(soundTag))
        {
            return;
        }

        if (soundTag.StartsWith(FootstepPrefix, StringComparison.OrdinalIgnoreCase))
        {
            _activeFootstepKind = impactKind;
        }
    }

    private static Exception? OnPlaySoundTagFinalizer(byte __state, Exception? __exception)
    {
        _activeFootstepKind = __state;
        return __exception;
    }

    private static void OnPlaySoundInnerPrefix(
        Sound sound,
        Vector2 position,
        ref float? volume,
        ref float? range,
        ref bool ignoreMuffling)
    {
        byte kind = _activeFootstepKind;
        if (kind == 0 || sound is null || !_hasActiveRule)
        {
            return;
        }

        // Consume immediately so any nested sound cannot accidentally inherit the flag.
        _activeFootstepKind = 0;

        FootstepAmpRule rule = _activeRule;
        float baseVol = volume ?? sound.BaseGain;

        if (kind == 2)
        {
            volume = baseVol * rule.SelfVolumeMult;
            return;
        }

        float newRange = (range ?? sound.BaseFar) * rule.RangeMult;
        volume = baseVol * rule.VolumeMult;
        range = newRange;

        if (ignoreMuffling || rule.DoorPenetration <= 0f)
        {
            return;
        }

        Character? controlled = Character.Controlled;
        if (controlled is null) { return; }

        // Preserve vanilla underwater and lowpass affliction muffling identically to SoundPlayer.ShouldMuffleSound.
        float lowpassHfGain = controlled.AnimController is { HeadInWater: true } ? 0.2f : 1.0f;
        lowpassHfGain *= controlled.LowPassMultiplier;
        if (lowpassHfGain < 0.5f) { return; }

        float p = rule.DoorPenetration;
        if (p >= 1.0f)
        {
            ignoreMuffling = true;
            return;
        }

        float clearRadius = p * newRange;
        if (Vector2.DistanceSquared(controlled.WorldPosition, position) <= clearRadius * clearRadius)
        {
            ignoreMuffling = true;
        }
    }
}
