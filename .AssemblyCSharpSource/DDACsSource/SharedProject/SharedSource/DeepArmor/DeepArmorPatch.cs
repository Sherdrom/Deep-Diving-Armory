using Barotrauma.Items.Components;
using Barotrauma.Networking;
#if CLIENT
using Barotrauma.Sounds;
#endif

namespace DeepArmor;

[NetworkSerialize]
internal readonly record struct DeepArmorRicochetPacket(
    uint PrefabUintId,
    float WorldX,
    float WorldY) : INetSerializableStruct;

/// <summary>
/// High-performance native C# armor ballistic system replacing Lua/Scripts/AliceTechnology/armorMain.lua
/// and CL_PlayRicochetSound.lua, cleanly isolated from VCE's VCE_ArmorSystem via the DeepArmor prefix.
///
/// Key optimizations:
///   - Zero heap allocations on the Character.DamageLimb hot path (O(1) array limb->slot map,
///     O(1) UintIdentifier rule lookup, 1-cycle ulong LimbType bitmask, index-loop IList scan,
///     pre-resolved AfflictionPrefab & precomputed ceramic/composite/metal durability factors);
///   - Direct in-process call to DeepHitmarker.HitmarkerSync (eliminates HitmarkerSync's DamageLimb
///     Postfix and Lua sentinel hack);
///   - Deduplicates ricochet audio by canonical file path on client (1 shared OpenAL Sound buffer
///     instead of loading ricochet.ogg 89 separate times) and unicasts MP sound packets ONLY to
///     clients within SoundRange;
///   - Prevents false ricochet / ricochet.ogg spam on StatusEffect self-recoil (playSound == false),
///     self-damage (attacker == target), and blunttrauma impacts (fixing AST + HS-3000 audio spam).
/// </summary>
internal static class DeepArmorPatch
{
    private const string LogPrefix = "[DeepArmor] ";
    private static readonly Identifier BluntTraumaId = new("blunttrauma");

    private readonly record struct LimbSlotMapping(InvSlotType OuterSlot, int PlateSlotIndex);

    // O(1) array lookup indexed by (int)LimbType (replaces Lua limbtoslot hash table).
    private static readonly LimbSlotMapping[] LimbToSlot = BuildLimbToSlotTable();

#if CLIENT
    private static readonly Dictionary<string, Sound?> SoundCache = new(StringComparer.OrdinalIgnoreCase);
#endif

    private static LimbSlotMapping[] BuildLimbToSlotTable()
    {
        int maxVal = 0;
        foreach (LimbType lt in Enum.GetValues<LimbType>())
        {
            if ((int)lt > maxVal) { maxVal = (int)lt; }
        }

        var table = new LimbSlotMapping[maxVal + 1];
        for (int i = 0; i < table.Length; i++)
        {
            table[i] = new LimbSlotMapping(InvSlotType.None, -1);
        }

        table[(int)LimbType.Head] = new(InvSlotType.Head, 0);
        table[(int)LimbType.Torso] = new(InvSlotType.OuterClothes, 0);
        table[(int)LimbType.Waist] = new(InvSlotType.OuterClothes, 0);
        table[(int)LimbType.LeftArm] = new(InvSlotType.OuterClothes, 1);
        table[(int)LimbType.LeftForearm] = new(InvSlotType.OuterClothes, 1);
        table[(int)LimbType.LeftHand] = new(InvSlotType.OuterClothes, 1);
        table[(int)LimbType.RightArm] = new(InvSlotType.OuterClothes, 1);
        table[(int)LimbType.RightForearm] = new(InvSlotType.OuterClothes, 1);
        table[(int)LimbType.RightHand] = new(InvSlotType.OuterClothes, 1);
        table[(int)LimbType.LeftThigh] = new(InvSlotType.OuterClothes, 2);
        table[(int)LimbType.LeftLeg] = new(InvSlotType.OuterClothes, -1);
        table[(int)LimbType.LeftFoot] = new(InvSlotType.OuterClothes, -1);
        table[(int)LimbType.RightThigh] = new(InvSlotType.OuterClothes, 2);
        table[(int)LimbType.RightLeg] = new(InvSlotType.OuterClothes, -1);
        table[(int)LimbType.RightFoot] = new(InvSlotType.OuterClothes, -1);
        return table;
    }

    internal static void Install(Harmony harmony)
    {
        MethodInfo? damageLimb = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.DamageLimb),
            [typeof(Vector2), typeof(Limb), typeof(IEnumerable<Affliction>), typeof(float), typeof(bool), typeof(Vector2),
             typeof(Character), typeof(float), typeof(bool), typeof(float), typeof(bool), typeof(bool), typeof(bool),
             typeof(bool)]);

        if (damageLimb is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.DamageLimb not found; DeepArmor is disabled.");
            return;
        }

        harmony.Patch(damageLimb,
            prefix: new HarmonyMethod(typeof(DeepArmorPatch), nameof(OnDamageLimbPrefix)));

        DebugConsole.NewMessage(LogPrefix + "native ballistic armor hook installed.");
    }

#if CLIENT
    internal static void RegisterNetwork()
    {
        DeepDivingArmory.Plugin.Network.RegisterHandler<DeepDivingArmory.NetworkHeader, DeepArmorRicochetPacket>(
            DeepDivingArmory.NetworkHeader.DeepArmorRicochet,
            packet =>
            {
                try
                {
                    if (!DeepArmorRules.TryGet(packet.PrefabUintId, out DeepArmorRule rule) || !rule.PlaySound)
                    {
                        return;
                    }
                    PlayRicochetLocal(rule, new Vector2(packet.WorldX, packet.WorldY));
                }
                catch (Exception ex)
                {
                    DebugConsole.AddWarning(LogPrefix + "error playing ricochet sound packet: " + ex.Message);
                }
            });
    }

    internal static void DisposeGraphics()
    {
        foreach (Sound? snd in SoundCache.Values)
        {
            if (snd is { Disposed: false })
            {
                snd.Dispose();
            }
        }
        SoundCache.Clear();
    }

    private static void PlayRicochetLocal(DeepArmorRule rule, Vector2 worldPos)
    {
        if (!rule.PlaySound || string.IsNullOrEmpty(rule.RicochetSoundPath)) { return; }

        if (!SoundCache.TryGetValue(rule.RicochetSoundPath, out Sound? sound) || sound is { Disposed: true })
        {
            sound = File.Exists(rule.RicochetSoundPath)
                ? GameMain.SoundManager.LoadSound(rule.RicochetSoundPath)
                : null;
            SoundCache[rule.RicochetSoundPath] = sound;
        }

        if (sound is { Disposed: false })
        {
            SoundPlayer.PlaySound(sound, worldPos, volume: 1.0f, range: rule.SoundRange, freqMult: 1.0f);
        }
    }
#endif

    private static bool OnDamageLimbPrefix(
        Character __instance,
        Limb? hitLimb,
        IEnumerable<Affliction>? afflictions,
        bool playSound,
        Character? attacker,
        ref float damageMultiplier,
        ref float penetration,
        ref AttackResult __result)
    {
        // Authoritative only (server in MP, local in SP).
        if (GameMain.NetworkMember is { IsClient: true }) { return true; }
        if (!DeepArmorRules.HasRules || __instance is null || hitLimb is null || afflictions is null) { return true; }

        Character? targetChar = hitLimb.character;
        if (targetChar is null || targetChar.Removed) { return true; }

        ResolveEquippedArmor(targetChar, hitLimb.type, out Item? outerItem, out DeepArmorRule? clothRule,
            out Item? innerPlate, out DeepArmorRule? plateRule);

        if (clothRule is null && plateRule is null) { return true; }

        // Only allow inner plate when outer cloth is a configured plate carrier (exact armorMain parity).
        if (plateRule is not null && (clothRule is null || !clothRule.IsPlateCarrier))
        {
            plateRule = null;
            innerPlate = null;
        }

        // Single pass over afflictions with zero boxing for IList<Affliction>.
        bool executeCloth = false;
        bool executePlate = false;
        float clothStrength = 0f;
        float plateStrength = 0f;
        Affliction? clothTopAff = null;
        Affliction? plateTopAff = null;

        bool clothActive = clothRule is not null && clothRule.ProtectsLimb(hitLimb.type);
        bool plateActive = plateRule is not null;
        if (!clothActive && !plateActive) { return true; }

        if (afflictions is IList<Affliction> affList)
        {
            for (int i = 0; i < affList.Count; i++)
            {
                InspectAffliction(affList[i], clothRule, clothActive, plateRule, plateActive,
                    ref executeCloth, ref clothStrength, ref clothTopAff,
                    ref executePlate, ref plateStrength, ref plateTopAff);
            }
        }
        else
        {
            foreach (Affliction aff in afflictions)
            {
                InspectAffliction(aff, clothRule, clothActive, plateRule, plateActive,
                    ref executeCloth, ref clothStrength, ref clothTopAff,
                    ref executePlate, ref plateStrength, ref plateTopAff);
            }
        }

        if (!executeCloth && !executePlate) { return true; }

        float origPen = penetration;
        int penLevel = (int)MathF.Floor((origPen + 0.00001f) * 10f);
        if ((clothRule is { ClampPen: true }) || (plateRule is { ClampPen: true }))
        {
            origPen = Math.Clamp(origPen, 0f, 1f);
            penLevel = Math.Clamp(penLevel, 0, 10);
        }

        float dmgMult = 1.0f;

        if (executePlate && plateRule is not null && innerPlate is not null)
        {
            if (!EvaluateArmorLayer(plateRule, innerPlate, ref penLevel, ref dmgMult, plateStrength, plateTopAff,
                    targetChar, hitLimb, attacker, playSound, out bool hasBlocked, out bool hasRicochet))
            {
                DeepHitmarker.HitmarkerSync.OnArmorOutcome(targetChar, attacker, hasBlocked, hasRicochet);
                __result = new AttackResult();
                return false;
            }
        }

        if (executeCloth && clothRule is not null && outerItem is not null)
        {
            if (!EvaluateArmorLayer(clothRule, outerItem, ref penLevel, ref dmgMult, clothStrength, clothTopAff,
                    targetChar, hitLimb, attacker, playSound, out bool hasBlocked, out bool hasRicochet))
            {
                DeepHitmarker.HitmarkerSync.OnArmorOutcome(targetChar, attacker, hasBlocked, hasRicochet);
                __result = new AttackResult();
                return false;
            }
        }

        float decreasedPen = origPen - (penLevel * 0.1f);
        penetration = origPen + 0.00001f - decreasedPen;
        damageMultiplier *= dmgMult;
        return true;
    }

    private static void InspectAffliction(
        Affliction? aff,
        DeepArmorRule? clothRule,
        bool clothActive,
        DeepArmorRule? plateRule,
        bool plateActive,
        ref bool executeCloth,
        ref float clothStrength,
        ref Affliction? clothTopAff,
        ref bool executePlate,
        ref float plateStrength,
        ref Affliction? plateTopAff)
    {
        if (aff is null) { return; }

        if (clothActive && clothRule is not null)
        {
            if (clothRule.TargetsAny)
            {
                clothStrength += aff.Strength;
                if (clothTopAff is null || aff.Strength > clothTopAff.Strength) { clothTopAff = aff; }
                executeCloth = true;
            }
            else if (clothRule.MatchesAffliction(aff))
            {
                if (!executeCloth || aff.Strength > clothStrength)
                {
                    clothStrength = aff.Strength;
                    clothTopAff = aff;
                }
                executeCloth = true;
            }
        }

        if (plateActive && plateRule is not null)
        {
            if (plateRule.TargetsAny)
            {
                plateStrength += aff.Strength;
                if (plateTopAff is null || aff.Strength > plateTopAff.Strength) { plateTopAff = aff; }
                executePlate = true;
            }
            else if (plateRule.MatchesAffliction(aff))
            {
                if (!executePlate || aff.Strength > plateStrength)
                {
                    plateStrength = aff.Strength;
                    plateTopAff = aff;
                }
                executePlate = true;
            }
        }
    }

    private static void ResolveEquippedArmor(
        Character character,
        LimbType limbType,
        out Item? outerItem,
        out DeepArmorRule? clothRule,
        out Item? innerPlate,
        out DeepArmorRule? plateRule)
    {
        outerItem = null;
        clothRule = null;
        innerPlate = null;
        plateRule = null;

        CharacterInventory? inv = character.Inventory;
        if (inv is null) { return; }

        int ltIdx = (int)limbType;
        if ((uint)ltIdx >= (uint)LimbToSlot.Length) { return; }

        LimbSlotMapping mapping = LimbToSlot[ltIdx];
        if (mapping.OuterSlot == InvSlotType.None) { return; }

        // Body armor / exoskeleton covering the head takes priority over Head slot (exact armorMain parity).
        if (limbType == LimbType.Head)
        {
            Item? bodyArmor = inv.GetItemInLimbSlot(InvSlotType.OuterClothes);
            if (bodyArmor is not null && !bodyArmor.Removed &&
                DeepArmorRules.TryGet(bodyArmor.Prefab.UintIdentifier, out DeepArmorRule bodyRule) &&
                bodyRule.ProtectsLimb(LimbType.Head))
            {
                outerItem = bodyArmor;
                clothRule = bodyRule;
                if (bodyArmor.OwnInventory is { } bodyInv)
                {
                    Item? torsoPlate = bodyInv.GetItemAt(0);
                    if (torsoPlate is not null && !torsoPlate.Removed &&
                        DeepArmorRules.TryGet(torsoPlate.Prefab.UintIdentifier, out DeepArmorRule tpRule))
                    {
                        innerPlate = torsoPlate;
                        plateRule = tpRule;
                    }
                }
                return;
            }
        }

        Item? equipped = inv.GetItemInLimbSlot(mapping.OuterSlot);
        if (equipped is null || equipped.Removed) { return; }
        if (!DeepArmorRules.TryGet(equipped.Prefab.UintIdentifier, out DeepArmorRule foundCloth)) { return; }

        outerItem = equipped;
        clothRule = foundCloth;

        if (mapping.PlateSlotIndex >= 0 && equipped.OwnInventory is { } ownInv)
        {
            Item? plate = ownInv.GetItemAt(mapping.PlateSlotIndex);
            if (plate is not null && !plate.Removed &&
                DeepArmorRules.TryGet(plate.Prefab.UintIdentifier, out DeepArmorRule foundPlate))
            {
                innerPlate = plate;
                plateRule = foundPlate;
            }
        }
    }

    /// <summary>
    /// Evaluates one armor layer (plate or carrier/helmet/suit). Returns true to continue damage pipeline,
    /// or false if the hit was completely stopped by ricochet or insufficient penetration.
    /// </summary>
    private static bool EvaluateArmorLayer(
        DeepArmorRule rule,
        Item armorItem,
        ref int penLevel,
        ref float dmgMult,
        float strength,
        Affliction? topAff,
        Character victim,
        Limb limb,
        Character? attacker,
        bool playSound,
        out bool hasBlocked,
        out bool hasRicochet)
    {
        hasBlocked = false;
        hasRicochet = false;

        // Masked helmet with raised visor (LightComponent.IsOn == true) gives no protection.
        if (rule.IsHelmet && armorItem.GetComponent<LightComponent>() is { IsOn: true })
        {
            return true;
        }

        // 1. Ricochet check:
        //    Skip for broken plates (Condition <= 0), non-impact StatusEffects (playSound == false,
        //    e.g. HS-3000 firing recoil), self-damage (attacker == victim), blunttrauma, and
        //    overwhelming penetration (penLevel - Level >= ForcePenOverride).
        bool canRicochet = armorItem.Condition > 0f
            && rule.RicochetChance > 0f
            && playSound
            && (attacker is null || !ReferenceEquals(attacker, victim))
            && (topAff is null || topAff.Identifier != BluntTraumaId)
            && (penLevel - rule.Level < rule.ForcePenOverride);

        if (canRicochet && RollChance(rule.RicochetChance))
        {
            ApplyCorrection(rule, strength, dmgMult, victim, limb, attacker);
            EmitRicochetSound(rule, armorItem.WorldPosition);
            hasRicochet = true;
            hasBlocked = penLevel < rule.Level;
            penLevel = 0;
            dmgMult = 0f;
            return false;
        }

        // 2. Plate durability reduction (only when !IgnoreDamage and penLevel != 0).
        if (!rule.IgnoreDamage && penLevel != 0 && rule.LinearDamageStep > 0f)
        {
            float cond = armorItem.Condition;
            switch (rule.Material)
            {
                case DeepArmorMaterial.Ceramic:
                    if (cond > 0.001f)
                    {
                        float strengthFactor = MathF.Max(1f, strength / 20f);
                        armorItem.Condition = cond - strengthFactor * (rule.CeramicDamageFactor / cond);
                    }
                    break;
                case DeepArmorMaterial.Composite:
                    {
                        float strengthFactor = MathF.Max(1f, strength / 20f);
                        armorItem.Condition = cond - strengthFactor * rule.LinearDamageStep;
                    }
                    break;
                default: // Metal
                    armorItem.Condition = cond - rule.LinearDamageStep;
                    break;
            }
        }

        // 3. Non-penetration block (plate still intact after durability loss).
        if (penLevel < rule.Level && armorItem.Condition > 0f)
        {
            ApplyCorrection(rule, strength, dmgMult, victim, limb, attacker);
            hasBlocked = true;
            penLevel = 0;
            dmgMult = 0f;
            return false;
        }

        // 4. Penetration succeeded: reduce remaining penetration and apply after-effect multiplier.
        if (armorItem.Condition > 0f)
        {
            penLevel -= (int)MathF.Floor(rule.Level * rule.PenResistance);
            dmgMult *= rule.AfterEffectMultiplier;
        }

        return true;
    }

    private static bool RollChance(float probability)
    {
        if (probability >= 1f) { return true; }
        if (probability <= 0f) { return false; }
        return Rand.Range(0f, 1f, Rand.RandSync.Unsynced) <= probability;
    }

    private static void ApplyCorrection(
        DeepArmorRule rule,
        float strength,
        float dmgMult,
        Character victim,
        Limb limb,
        Character? attacker)
    {
        if (!rule.EnableCorrection || rule.CorrectionMultiplier <= 0f) { return; }

        AfflictionPrefab? prefab = rule.CorrectionPrefab;
        if (prefab is null && !rule.CorrectionAfflictionId.IsEmpty)
        {
            AfflictionPrefab.Prefabs.TryGet(rule.CorrectionAfflictionId, out prefab);
            rule.CorrectionPrefab = prefab;
        }
        if (prefab is null) { return; }

        float corrStrength = strength * rule.CorrectionMultiplier * dmgMult * victim.MaxVitality * 0.01f;
        if (corrStrength <= 0f || !float.IsFinite(corrStrength)) { return; }

        Character? source = attacker is not null && !attacker.Removed && !ReferenceEquals(attacker, victim)
            ? attacker
            : null;
        Affliction corrAff = prefab.Instantiate(corrStrength, source);
        victim.CharacterHealth.ApplyAffliction(limb, corrAff, allowStacking: true, ignoreUnkillability: false, recalculateVitality: false);

        if (source is not null)
        {
            float vitalityLoss = corrAff.GetVitalityDecrease(victim.CharacterHealth);
            if (vitalityLoss > 0f)
            {
                victim.ApplyKarmaChangeFromSource(source, -vitalityLoss);
            }
        }
    }

    private static void EmitRicochetSound(DeepArmorRule rule, Vector2 worldPos)
    {
        if (!rule.PlaySound || rule.SoundRange <= 0f) { return; }

#if SERVER
        if (GameMain.Server?.ConnectedClients is not { Count: > 0 } clients) { return; }
        float maxDistSq = rule.SoundRange * rule.SoundRange;
        var packet = new DeepArmorRicochetPacket(rule.PrefabUintId, worldPos.X, worldPos.Y);
        for (int i = 0; i < clients.Count; i++)
        {
            Client client = clients[i];
            if (client.Character is { Removed: false } listener &&
                Vector2.DistanceSquared(listener.WorldPosition, worldPos) <= maxDistSq)
            {
                DeepDivingArmory.Plugin.Network.SendToClient(
                    client,
                    DeepDivingArmory.NetworkHeader.DeepArmorRicochet,
                    packet);
            }
        }
#else
        PlayRicochetLocal(rule, worldPos);
#endif
    }
}
