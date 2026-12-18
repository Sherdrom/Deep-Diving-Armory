namespace AdjustEquipmentStat;

/// <summary>
/// Compatibility layer replacing Lua/Scripts/PeachTechnology/AdjustStatvalue/LegacyAfflictions.lua
/// (plus the optional external DLC fallback for <c>deep_ten_star_general_assist_upgrading</c>).
///
/// The legacy Affliction identifiers derive their <see cref="EffectRule"/>s directly from the
/// parsed item XML rules in <see cref="AdjustEquipmentStatRules"/>, keeping a single source of truth
/// so XML balance updates automatically propagate to old saves and third-party mods.
/// </summary>
internal static class AdjustEquipmentStatLegacy
{
    internal static readonly Identifier TenStarGeneralId = new("deep_ten_star_general_assist_upgrading");

    /// <summary>
    /// Fallback rule for an external copy of the expansion pack chip whose XML does not declare
    /// <c>&lt;DeepEquipEffects&gt;</c> yet (e.g. an older workshop/third-party package). Mirrors the
    /// chip XML: wearable-scoped SkillGainSpeed +10 plus the retired talent's economy stats.
    /// </summary>
    internal static readonly EffectRule TenStarGeneralRule = new(
        source: EffectSource.Wearable,
        statGroup: null,
        statsKey: null,
        blockedGroups: Array.Empty<string>(),
        conditions: Array.Empty<ConditionTerm>(),
        interval: 0.5f,
        blockedByDeepEnemy: false,
        target: EffectTarget.Self,
        range: 0f,
        fabricationRefundChance: 0f,
        fabricationRefundTags: Array.Empty<Identifier>(),
        stats:
        [
            new StatDelta(StatTypes.SkillGainSpeed, 10f),
            new StatDelta(StatTypes.ReputationGainMultiplier, 1f),
            new StatDelta(StatTypes.MissionMoneyGainMultiplier, 1f),
            new StatDelta(StatTypes.ExperienceGainMultiplier, 1f),
            new StatDelta(StatTypes.ExtraMissionCount, 10f),
            new StatDelta(StatTypes.ExtraSpecialSalesCount, 10f),
            new StatDelta(StatTypes.StoreSellMultiplier, 1f),
            new StatDelta(StatTypes.StoreBuyMultiplier, 1f),
            new StatDelta(StatTypes.ShipyardBuyMultiplier, 1f),
        ],
        flags: Array.Empty<AbilityFlags>(),
        talentMarkers: Array.Empty<Identifier>(),
        resistances: Array.Empty<ResistanceDelta>(),
        afflictions: Array.Empty<AfflictionDelta>());

    private static readonly EffectRule EmptyRule = new(
        source: EffectSource.None,
        statGroup: null,
        statsKey: null,
        blockedGroups: Array.Empty<string>(),
        conditions: Array.Empty<ConditionTerm>(),
        interval: 0.5f,
        blockedByDeepEnemy: false,
        target: EffectTarget.Self,
        range: 0f,
        fabricationRefundChance: 0f,
        fabricationRefundTags: Array.Empty<Identifier>(),
        stats: Array.Empty<StatDelta>(),
        flags: Array.Empty<AbilityFlags>(),
        talentMarkers: Array.Empty<Identifier>(),
        resistances: Array.Empty<ResistanceDelta>(),
        afflictions: Array.Empty<AfflictionDelta>());

    private static readonly (string LegacyId, string ItemId)[] SubAliases =
    {
        ("chip_assistant_1", "chip_assistant"),
        ("chip_cqb_1", "chip_cqb"),
        ("chip_doc_1", "chip_doc"),
        ("chip_electrician_1", "chip_electrician"),
        ("chip_electrician_2", "chip_electrician_2"),
        ("chip_ergonomics_1", "chip_ergonomics"),
        ("chip_learn_1", "chip_learn"),
        ("chip_learn_2", "chip_learn_2"),
        ("chip_learn_3", "chip_learn_3"),
        ("chip_mechanical_1", "chip_mechanical"),
        ("chip_mechanical_2", "chip_mechanical_2"),
        ("chip_medic_1", "chip_medic"),
        ("chip_medic_2", "chip_medic_2"),
        ("chip_security_1", "chip_security"),
        ("chip_security_2", "chip_security_2"),
        ("deep_chip_blaster_equipped", "chip_blaster"),
        ("deep_chip_commando_equipped", "chip_commando"),
        ("deep_chip_cqb_equipped", "chip_cqb"),
        ("deep_chip_frogman_equipped", "chip_frogman"),
        ("deep_chip_heavy_defender_equipped", "chip_heavy_defender"),
        ("deep_chip_machinegunner_equipped", "chip_machinegunner"),
        ("deep_chip_marksman_equipped", "chip_marksman"),
        ("deep_chip_striker_equipped", "chip_striker"),
        ("deep_chip_ten_star_general_assist_upgrading_effect", "deep_ten_star_general_assist_upgrading"),
        ("chip_captain_1", "chip_captain"),
        ("chip_captain_2", "chip_captain_2"),
    };

    private static readonly string[] TalentMarkerProfiles =
    {
        "chip_frogman_1",
        "deep_chip_heavy_defender",
        "deep_chip_marksman_1",
        "deep_chip_striker",
        "deep_commando_1",
    };

    private static readonly (string LegacyId, string ItemId)[] FixedPlateAliases =
    {
        ("deep_plate_ceramic_debuff", "deep_plate_ceramic_4"),
        ("deep_plate_ceramic_arm_debuff", "deep_plate_ceramic_arm_4"),
        ("deep_plate_ceramic_groin_debuff", "deep_plate_ceramic_groin_4"),
        ("deep_plate_composite_debuff", "deep_plate_composite_6"),
        ("deep_plate_composite_arm_debuff", "deep_plate_composite_arm_6"),
        ("deep_plate_composite_groin_debuff", "deep_plate_composite_groin_6"),
    };

    private static readonly string[] CoordinationMarkers =
    {
        "chip_captain_only_one",
        "chip_captain_talent_decrease",
        "chip_captain_talent_detect",
    };

    private static readonly string[] FinalEffectIdentifiers =
    {
        "1_3x_sight", "2.5x_sight", "2x_sight", "3x_sight", "8x_sight",
        "chip_first_aid", "chip_headshot_detect", "chip_oc_gun", "chip_rapid_receiver",
        "chip_unstable_gunpowder", "corner_grip", "cqr_grips", "deep_18c_buttstock",
        "deep_Burst", "deep_Semi", "deep_compensator",
        "deep_fn57_mute", "deep_laser_1",
        "deep_machinegunner_heavy_detect", "deep_machinegunner_light_detect", "deep_muffler",
        "deep_muzzle_brake", "deep_pistol_mozambique_aff",
        "deep_shotgun_damgage_balance", "deep_shotgun_damgage_balance_12shell",
        "deep_sniper_aim_heavy_damage_reduce_1", "deep_sniper_aim_heavy_damage_reduce_2",
        "deep_sniper_aim_heavy_damage_reduce_3", "deep_stable_shooting",
        "deep_sub_hanging_debuff",
        "extended_barrel", "flash_hider", "holographic_sight",
        "improved_barrel", "oblique_grips", "red_sight", "smg",
        "thermalgoggles_sight", "thermalgoggles_sight_6x", "vertical_grip",
        "vertical_grip_short", "vertical_grips_hollow_out",
    };

    private static readonly (string LegacyId, string ProfileKey)[] UpgradeProfiles =
    {
        ("deep_upgrade_tool_steel_tit_confirm_gl", "deep_upgrade_gl"),
        ("deep_upgrade_tool_steel_tit_confirm_machinegun", "deep_upgrade_machinegun"),
        ("deep_upgrade_tool_steel_tit_confirm_pistol", "deep_upgrade_pistol"),
        ("deep_upgrade_tool_steel_tit_confirm_rifle", "deep_upgrade_rifle"),
        ("deep_upgrade_tool_steel_tit_confirm_shotgun", "deep_upgrade_shotgun"),
        ("deep_upgrade_tool_steel_tit_confirm_smg", "deep_upgrade_smg"),
        ("deep_upgrade_tool_steel_tit_confirm_sniper", "deep_upgrade_sniper"),
    };

    /// <summary>Builds the legacy Affliction identifier -> EffectRule[] lookup from parsed item rules.</summary>
    internal static Dictionary<Identifier, EffectRule[]> Build(Dictionary<string, EffectRule[]> byItemId)
    {
        // Index single-effect profiles by deep_statskey and talentmarker (first match wins, matching Lua).
        var profiles = new Dictionary<string, EffectRule>(StringComparer.OrdinalIgnoreCase);
        foreach (EffectRule[] itemRules in byItemId.Values)
        {
            for (int i = 0; i < itemRules.Length; i++)
            {
                EffectRule rule = itemRules[i];
                if (rule.StatsKey is not null) { profiles.TryAdd(rule.StatsKey, rule); }
                for (int m = 0; m < rule.TalentMarkers.Length; m++)
                {
                    profiles.TryAdd(rule.TalentMarkers[m].Value, rule);
                }
            }
        }

        // Ensure the optional DLC rule is always indexable for legacy saves even if the DLC is absent.
        if (!byItemId.ContainsKey(TenStarGeneralId.Value))
        {
            profiles.TryAdd(TenStarGeneralId.Value, TenStarGeneralRule);
        }

        var legacy = new Dictionary<Identifier, EffectRule[]>();

        void AddItemAlias(string legacyId, string itemId, bool keepConditions = false)
        {
            EffectRule[]? sourceRules;
            if (!byItemId.TryGetValue(itemId, out sourceRules))
            {
                if (itemId.Equals(TenStarGeneralId.Value, StringComparison.OrdinalIgnoreCase))
                {
                    sourceRules = [TenStarGeneralRule];
                }
                else
                {
                    return;
                }
            }
            var copied = new EffectRule[sourceRules.Length];
            for (int i = 0; i < sourceRules.Length; i++)
            {
                copied[i] = sourceRules[i].AsLegacy(keepConditions);
            }
            legacy[new Identifier(legacyId)] = copied;
        }

        void AddProfile(string legacyId, string? profileKey = null, bool keepConditions = false)
        {
            if (profiles.TryGetValue(profileKey ?? legacyId, out EffectRule? rule))
            {
                legacy[new Identifier(legacyId)] = [rule.AsLegacy(keepConditions)];
            }
        }

        foreach ((string legacyId, string itemId) in SubAliases)
        {
            AddItemAlias(legacyId, itemId);
        }

        foreach (string id in TalentMarkerProfiles)
        {
            AddProfile(id);
        }

        foreach ((string legacyId, string itemId) in FixedPlateAliases)
        {
            AddItemAlias(legacyId, itemId);
        }

        string[] metalFamilies = { "", "arm_", "groin_" };
        foreach (string family in metalFamilies)
        {
            int first = family.Length == 0 ? 3 : 4;
            int last = family.Length == 0 ? 10 : 9;
            for (int level = first; level <= last; level++)
            {
                string itemId = $"deep_plate_metal_{family}{level}";
                AddItemAlias($"{itemId}_debuff", itemId);
            }
        }

        foreach (string id in CoordinationMarkers)
        {
            legacy[new Identifier(id)] = [EmptyRule];
        }

        foreach (string id in FinalEffectIdentifiers)
        {
            AddProfile(id);
        }

        foreach ((string legacyId, string profileKey) in UpgradeProfiles)
        {
            AddProfile(legacyId, profileKey);
        }

        // Detector identifiers that still evaluate character-only conditions dynamically.
        AddProfile("deep_machinegun_crouch", keepConditions: true);
        AddProfile("deep_pistol_mozambique_hand", "deep_pistol_mozambique_aff", keepConditions: true);
        AddProfile("deep_knife_detect_1", keepConditions: true);
        AddItemAlias("deep_wuchuan_detection", "deep_wuchuan", keepConditions: true);

        var sniperEffects = new List<EffectRule>(3);
        if (profiles.TryGetValue("deep_sniper_aim_heavy_damage_reduce_1", out EffectRule? s1))
        {
            sniperEffects.Add(s1.AsLegacy(keepConditions: true));
        }
        if (profiles.TryGetValue("deep_sniper_aim_heavy_damage_reduce_2", out EffectRule? s2))
        {
            sniperEffects.Add(s2.AsLegacy(keepConditions: true));
        }
        if (profiles.TryGetValue("deep_sniper_aim_heavy_damage_reduce_3", out EffectRule? s3))
        {
            sniperEffects.Add(s3.AsLegacy(keepConditions: true));
        }
        if (sniperEffects.Count > 0)
        {
            legacy[new Identifier("deep_sniper_aim_heavy")] = sniperEffects.ToArray();
        }

        return legacy;
    }
}
