-- Assist upgrades in DDA have been migrated to item XML (<DeepEquipEffects> in weapon/sight/AssistUpgrading.xml)
-- and are applied by the C# AdjustEquipmentStat module.
-- Only the optional external DLC item below remains here because its prefab is not shipped in DDA or SupporterPack.
return {
    -- 十星将军(dlc)
    ["deep_ten_star_general_assist_upgrading"] = {
        optionalPrefab = true,
        stats = {
            { statType = "SkillGainSpeed", value = 10 },
        },
        talentMarkers = { "deep_ten_star_general_assist_upgrading" },
    },
}
