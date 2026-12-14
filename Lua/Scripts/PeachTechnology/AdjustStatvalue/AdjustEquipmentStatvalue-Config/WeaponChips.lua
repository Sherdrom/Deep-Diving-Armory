return {
    -- chip_friendly_fire：友伤缩放改由物品 XML 的 friendlydamagemultiplier 决定，
    -- 由 C# NoFriendlyDamage 模块只对"装着该芯片的枪射出的子弹"生效，此处不再写标记
    -- （旧标记会让持有芯片的人给友军治疗时也被清零）。
    -- chip_gun_in_water：水中衰减改由子弹的 DamageFallOffAll.inwatermultiplier 决定，
    -- 芯片本身由 C# DamageFallOff 模块直接读武器容器判定（免除 inwatermultiplier），此处不写标记。
    ["chip_first_aid"] = {
        blockedByEnemyResistance = true,
        statsKey = "chip_first_aid",
        stats = { { statType = "MovementSpeed", value = 0.1 } },
        flags = { "MoveNormallyWhileDragging" },
    },
    ["chip_rapid_receiver"] = {
        blockedByEnemyResistance = true,
        statsKey = "chip_rapid_receiver",
        stats = {
            { statType = "RangedAttackSpeed", value = 0.15 },
            { statType = "RangedSpreadReduction", value = -0.3 },
        },
    },
    ["chip_unstable_gunpowder"] = {
        blockedByEnemyResistance = true,
        statsKey = "chip_unstable_gunpowder",
        stats = { { statType = "RangedAttackMultiplier", value = 0.2 } },
    },
    ["chip_improved_barrel"] = {
        blockedByEnemyResistance = true,
        statsKey = "improved_barrel",
        stats = { { statType = "RangedSpreadReduction", value = 0.2 } },
    },
    ["chip_oc_gun"] = {
        blockedByEnemyResistance = true,
        statsKey = "chip_oc_gun",
        stats = {
            { statType = "RangedSpreadReduction", value = -0.8 },
            { statType = "RangedAttackMultiplier", value = 0.3 },
            { statType = "RangedAttackSpeed", value = 0.3 },
        },
    },
    ["chip_headshot"] = {
        talentMarkers = { "chip_headshot_detect" },
    },
    ["chip_bodyshot"] = {
        affliction = { id = "chip_bodyshot_detect", strength = 20 },
    },
}
