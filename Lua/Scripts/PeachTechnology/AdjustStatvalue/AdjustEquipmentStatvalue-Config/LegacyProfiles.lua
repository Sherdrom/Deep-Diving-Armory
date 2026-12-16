-- Frozen pre-migration equipment profiles used exclusively by LegacyAfflictions.lua
-- so old saves carrying deprecated Affliction identifiers keep working after the XML migration.
-- None of these entries are registered into active CONFIG.subItems / weaponAccessories / heldWeapons.

local function mergeInto(target, source)
    for k, v in pairs(source) do target[k] = v end
end

local subItems = {}
local weaponAccessories = {}
local heldWeapons = {}

-- From ArmorPlates.lua
mergeInto(subItems, (function()
local items = {

    -- 子体：钢制主插板
    ["deep_plate_metal_3"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.15 },
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },

    ["deep_plate_metal_4"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.2 },
            { statType = "WeaponsSkillBonus", value = -20 },
        },
    },

    ["deep_plate_metal_5"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.25 },
            { statType = "WeaponsSkillBonus", value = -25 },
        },
    },

    ["deep_plate_metal_6"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.3 },
            { statType = "WeaponsSkillBonus", value = -30 },
        },
    },

    ["deep_plate_metal_7"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.35 },
            { statType = "WeaponsSkillBonus", value = -35 },
        },
    },

    ["deep_plate_metal_8"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.4 },
            { statType = "WeaponsSkillBonus", value = -40 },
        },
    },

    ["deep_plate_metal_9"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.45 },
            { statType = "WeaponsSkillBonus", value = -45 },
        },
    },

    ["deep_plate_metal_10"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.5 },
            { statType = "WeaponsSkillBonus", value = -50 },
        },
    },

    -- 子体：钢制手臂插板
    ["deep_plate_metal_arm_4"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_metal_arm_5"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },

    ["deep_plate_metal_arm_6"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -20 },
        },
    },

    ["deep_plate_metal_arm_7"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -25 },
        },
    },

    ["deep_plate_metal_arm_8"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -30 },
        },
    },

    ["deep_plate_metal_arm_9"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -35 },
        },
    },

    -- 子体：钢制腹股沟插板
    ["deep_plate_metal_groin_4"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_metal_groin_5"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },

    ["deep_plate_metal_groin_6"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -20 },
        },
    },

    ["deep_plate_metal_groin_7"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -25 },
        },
    },

    ["deep_plate_metal_groin_8"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -30 },
        },
    },

    ["deep_plate_metal_groin_9"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -35 },
        },
    },

    -- 子体：陶瓷主插板
    ["deep_plate_ceramic_4"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.1 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_5"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.1 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_6"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.1 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_7"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.1 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_8"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.1 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_9"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.1 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_10"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.1 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    -- 子体：陶瓷手臂插板
    ["deep_plate_ceramic_arm_4"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_arm_5"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_arm_6"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_arm_7"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_arm_8"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_arm_9"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    -- 子体：陶瓷腹股沟插板
    ["deep_plate_ceramic_groin_4"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_groin_5"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_groin_6"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_groin_7"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_groin_8"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_ceramic_groin_9"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    -- 子体：复合主插板
    ["deep_plate_composite_6"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.2 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_composite_7"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.2 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_composite_8"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.2 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_composite_9"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.2 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_composite_10"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.2 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_rf3"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.2 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    ["deep_plate_br6"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.2 },
            { statType = "WeaponsSkillBonus", value = -10 },
        },
    },

    -- 子体：复合手臂插板
    ["deep_plate_composite_arm_6"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },

    ["deep_plate_composite_arm_7"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },

    ["deep_plate_composite_arm_8"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },

    ["deep_plate_composite_arm_9"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },

    -- 子体：复合腹股沟插板
    ["deep_plate_composite_groin_6"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },

    ["deep_plate_composite_groin_7"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },

    ["deep_plate_composite_groin_8"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },

    ["deep_plate_composite_groin_9"] = {
        stats = {
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },




}

-- 插板惩罚已迁移为原生 StatValue；重装防御者通过同组屏蔽保持原有免疫语义。
for _, cfg in pairs(items) do cfg.statGroup = "deep_plate_debuff" end

return items
end)())

-- From ArmorUpgrades.lua
mergeInto(subItems, (function()
return {
    -- 子体：护甲升级
    ["chip_ergonomics"] = {
        stats = {
            { statType = "MovementSpeed", value = 0.2 },
            { statType = "WeaponsSkillBonus", value = 20 },
        },
    },

    ["chip_heavy_armor"] = {
        stats = {
            { statType = "MovementSpeed", value = -0.2 },
            { statType = "WeaponsSkillBonus", value = -20 },
        },
        affliction = { id = "chip_heavy_armor", strength = 1 },
    },

    ["chip_strengthening_of_limbs"] = {
        affliction = { id = "chip_strengthening_of_limbs", strength = 1 },
    },

    ["chip_emergency_defibrillation"] = {
        talentMarkers = { "chip_emergency_defibrillation_detect" },
    },

}
end)())

-- From NeuralAdjustments.lua
mergeInto(subItems, (function()
return {
    -- 子体：神经调整
    ["chip_cqb"] = {
        stats = {
            { statType = "MovementSpeed", value = 0.2 },
            { statType = "AttackMultiplier", value = 0.1 },
        },
        resistances = { { id = "stun", multiplier = 0.75 } },
    },

    ["chip_frogman"] = {
        talentMarkers = { "chip_frogman_1" },
    },

    ["chip_marksman"] = {
        stats = {
            { statType = "AttackMultiplier", value = 0.5 },
            { statType = "RangedSpreadReduction", value = 0.5 },
            { statType = "RangedAttackSpeed", value = -0.2 },
        },
        talentMarkers = { "deep_chip_marksman_1" },
    },

    ["chip_commando"] = {
        stats = {
            { statType = "MovementSpeed", value = 0.2 },
            { statType = "RangedSpreadReduction", value = -0.5 },
        },
        resistances = {
            { id = "stun", multiplier = 0.75 },
            { id = "damage", multiplier = 0.75 },
        },
        talentMarkers = { "deep_commando_1" },
    },

    ["chip_heavy_defender"] = {
        stats = {
            { statType = "AttackMultiplier", value = -0.3 },
            { statType = "RangedAttackSpeed", value = -0.3 },
        },
        blocksStatGroups = { "deep_plate_debuff" },
        talentMarkers = { "deep_chip_heavy_defender" },
    },

    ["chip_blaster"] = {
        stats = {
            { statType = "ExplosionDamageMultiplier", value = 0.5 },
            { statType = "ExplosionRadiusMultiplier", value = 0.2 },
        },
        affliction = {
            { id = "deep_chip_blaster", strength = 2 },
        },
    },

    ["chip_machinegunner"] = {
        affliction = {
            { id = "deep_machinegunner_detect", strength = 2 },
        },
    },

    ["chip_striker"] = {
        stats = {
            { statType = "RangedSpreadReduction", value = -0.3 },
            { statType = "RangedAttackSpeed", value = -0.2 },
            { statType = "WalkingSpeed", value = 0.2 },
        },
        resistances = {
            { id = "damage", multiplier = 0.75 },
            { id = "stun", multiplier = 0.75 },
        },
        talentMarkers = { "deep_chip_striker" },
    },

    ["chip_doc"] = {
        stats = {
            { statType = "MedicalSkillOverride", value = 60 },
            { statType = "WeaponsSkillOverride", value = 60 },
            { statType = "MovementSpeed", value = 0.2 },
            { statType = "DebuffDurationMultiplier", value = 0.5 },
        },
        flags = { "MoveNormallyWhileDragging"}
    },
    
    --友军指示器
    ["deep_firendlyfire_avoid_tac"] = {
        blockedByEnemyResistance = false,
        talentMarkers = { "deep_firendlyfire_avoid_tac_detect" },
    },

}
end)())

-- From AssistUpgrades.lua
mergeInto(subItems, (function()
return {
    -- 子体：辅助升级
    ["chip_learn"] = {
        stats = {
            { statType = "SkillGainSpeed", value = 1 },
        },
    },

    ["chip_learn_2"] = {
        stats = {
            { statType = "SkillGainSpeed", value = 2 },
            { statType = "HelmSkillOverride", value = 60 },
            { statType = "MedicalSkillOverride", value = 60 },
            { statType = "WeaponsSkillOverride", value = 60 },
            { statType = "ElectricalSkillOverride", value = 60 },
            { statType = "MechanicalSkillOverride", value = 60 },
        },
    },

    ["chip_learn_3"] = {
        stats = {
            { statType = "SkillGainSpeed", value = 3 },
            { statType = "HelmSkillOverride", value = 80 },
            { statType = "MedicalSkillOverride", value = 80 },
            { statType = "WeaponsSkillOverride", value = 80 },
            { statType = "ElectricalSkillOverride", value = 80 },
            { statType = "MechanicalSkillOverride", value = 80 },
        },
        flags = { "GainSkillPastMaximum"}
    },

    ["chip_mechanical"] = {
        stats = {
            { statType = "MechanicalSkillGainSpeed", value = 1 },
            { statType = "MechanicalRepairSpeed", value = 0.3 },
            { statType = "RepairToolStructureRepairMultiplier", value = 0.3 },
            { statType = "RepairToolStructureDamageMultiplier", value = 0.3 },
            { statType = "RepairToolDeattachTimeMultiplier", value = 0.3 },
            { statType = "FlowResistance", value = 0.5 },
        },
    },

    ["chip_mechanical_2"] = {
        stats = {
            { statType = "MechanicalSkillGainSpeed", value = 2 },
            { statType = "MechanicalSkillOverride", value = 55 },
            { statType = "MechanicalRepairSpeed", value = 0.5 },
            { statType = "RepairToolStructureRepairMultiplier", value = 0.5 },
            { statType = "RepairToolStructureDamageMultiplier", value = 0.5 },
            { statType = "RepairToolDeattachTimeMultiplier", value = 0.5 },
            { statType = "DeconstructorSpeedMultiplier", value = 0.5 },
            { statType = "FabricationSpeed", value = 0.5 },
            { statType = "IncreaseFabricationQuality", value = 1 },
            { statType = "FlowResistance", value = 0.8 },
        },
    },

    ["chip_electrician"] = {
        stats = {
            { statType = "ElectricalSkillGainSpeed", value = 1 },
            { statType = "MaxRepairConditionMultiplierElectrical", value = 0.3 },
            { statType = "RepairSpeed", value = 0.5 },
            { statType = "FlowResistance", value = 0.5 },
        },
        resistances = {
            { id = "burn", multiplier = 0.5 },
            { id = "electricshock", multiplier = 0.5 },
        },
    },

    ["chip_electrician_2"] = {
        stats = {
            { statType = "ElectricalSkillGainSpeed", value = 2 },
            { statType = "ElectricalSkillOverride", value = 55 },
            { statType = "MaxRepairConditionMultiplierElectrical", value = 0.5 },
            { statType = "RepairSpeed", value = 0.7 },
            { statType = "DeconstructorSpeedMultiplier", value = 0.5 },
            { statType = "FabricationSpeed", value = 0.5 },
            { statType = "IncreaseFabricationQuality", value = 1 },
            { statType = "FlowResistance", value = 0.8 },
        },
        resistances = {
            { id = "burn", multiplier = 0.7 },
            { id = "electricshock", multiplier = 0.7 },
        },
    },

    ["chip_security"] = {
        stats = {
            { statType = "WeaponsSkillGainSpeed", value = 1 },
            { statType = "MovementSpeed", value = 0.1 },
            { statType = "MaximumHealthMultiplier", value = 0.1 },
            { statType = "MeleeAttackMultiplier", value = 0.2 },
            { statType = "MeleeAttackSpeed", value = 0.2 },
            { statType = "BuffDurationMultiplier", value = 0.2 },
            { statType = "DebuffDurationMultiplier", value = 0.2 },
            { statType = "FlowResistance", value = 0.5 },
            { statType = "RangedSpreadReduction", value = 0.2 },
            { statType = "TurretAttackSpeed", value = 0.1 },
        },
    },

    ["chip_security_2"] = {
        stats = {
            { statType = "WeaponsSkillGainSpeed", value = 2 },
            { statType = "MovementSpeed", value = 0.2 },
            { statType = "MaximumHealthMultiplier", value = 0.2 },
            { statType = "MeleeAttackMultiplier", value = 0.4 },
            { statType = "MeleeAttackSpeed", value = 0.4 },
            { statType = "BuffDurationMultiplier", value = 0.4 },
            { statType = "DebuffDurationMultiplier", value = 0.4 },
            { statType = "FlowResistance", value = 0.8 },
            { statType = "RangedSpreadReduction", value = 0.25 },
            { statType = "TurretAttackSpeed", value = 0.15 },
            { statType = "TeamAttackMultiplier", value = -0.5 },
            { statType = "TurretPowerCostReduction", value = 0.2 },
        },
    },

    ["chip_medic"] = {
        stats = {
            { statType = "MedicalSkillGainSpeed", value = 1 },
            { statType = "MovementSpeed", value = 0.1 },
            { statType = "PoisonMultiplier", value = 0.2 },
            { statType = "CPRBoost", value = 0.5 },
            { statType = "GeneticMaterialRefineBonus", value = 0.1 },
            { statType = "GeneticMaterialTaintedProbabilityReductionOnCombine", value = 0.5 },
        },
    },

    ["chip_medic_2"] = {
        stats = {
            { statType = "MedicalSkillGainSpeed", value = 2 },
            { statType = "MovementSpeed", value = 0.2 },
            { statType = "PoisonMultiplier", value = 0.3 },
            { statType = "CPRBoost", value = 0.7 },
            { statType = "GeneticMaterialRefineBonus", value = 0.2 },
            { statType = "GeneticMaterialTaintedProbabilityReductionOnCombine", value = 0.7 },
        },
    },

    -- 船长芯片

    ["chip_captain"] = {
        stats = {
            { statType = "HelmSkillGainSpeed", value = 1 },
        },
        talentMarkers = { "chip_captain" },
    },

    ["chip_captain_2"] = {
        stats = {
            { statType = "HelmSkillGainSpeed", value = 2 },
        },
        talentMarkers = { "chip_captain_2" },
    },

    -- 十星将军(dlc)
    ["deep_ten_star_general_assist_upgrading"] = {
        optionalPrefab = true,
        stats = {
            { statType = "SkillGainSpeed", value = 10 },
        },
        talentMarkers = { "deep_ten_star_general_assist_upgrading" },
    },

    -- 助手芯片
    ["chip_assistant"] = {
        stats = {
            { statType = "SkillGainSpeed", value = 0.5 },
            { statType = "MovementSpeed", value = 0.1 },
        },
        resistances = { { id = "oxygenlow", multiplier = 0 } },
        affliction = {
            { id = "clownpower", strength = 10 },
            { id = "psychosis", strength = 10 },
        },
    },

    ["chip_assistant_2"] = {
        stats = {
            { statType = "SkillGainSpeed", value = 1 },
            { statType = "MovementSpeed", value = 0.2 },
        },
        resistances = { { id = "oxygenlow", multiplier = 0 } },
        affliction = {
            { id = "chip_assistant_2", strength = 2 },
            { id = "clownpower", strength = 10 },
        },
    },

}
end)())

-- From WeaponGrips.lua
mergeInto(weaponAccessories, (function()
local function isInside(character)
    return character and character.CurrentHull ~= nil
end

local function hostIsReloading(_, host)
    return host and host.Condition < 1
end

return {
    ["vertical_grip"] = {
        blockedByEnemyResistance = true,
        statsKey = "vertical_grip",
        stats = {
            { statType = "FlowResistance", value = 1 },
            { statType = "WeaponsSkillBonus", value = 5 },
            { statType = "WalkingSpeed", value = -0.1 },
        },
        resistances = { { id = "stun", multiplier = 0.7, source = "vertical_grip" } },
    },

    ["vertical_grips_short"] = {
        blockedByEnemyResistance = true,
        statsKey = "vertical_grip_short",
        stats = {
            { statType = "FlowResistance", value = 0.5 },
            { statType = "WeaponsSkillBonus", value = 10 },
        },
        resistances = { { id = "stun", multiplier = 0.8, source = "vertical_grip_short" } },
    },

    ["vertical_grips_hollow_out"] = {
        blockedByEnemyResistance = true,
        statsKey = "vertical_grips_hollow_out",
        stats = {
            { statType = "WeaponsSkillGainSpeed", value = 1 },
            { statType = "WeaponsSkillBonus", value = 15 },
            { statType = "ExperienceGainMultiplier", value = 0.3 },
        },
        resistances = { { id = "stun", multiplier = 0.9, source = "vertical_grips_hollow_out" } },
    },

    ["cqr_grips"] = {
        blockedByEnemyResistance = true,
        pollInterval = 0.9,
        when = isInside,
        statsKey = "cqr_grips",
        stats = {
            { statType = "WalkingSpeed", value = 0.1 },
            { statType = "WeaponsSkillBonus", value = 10 },
        },
        resistances = { { id = "stun", multiplier = 0.2, source = "cqr_grips" } },
    },

    ["oblique_grips"] = {
        blockedByEnemyResistance = true,
        pollInterval = 0.9,
        when = hostIsReloading,
        statsKey = "oblique_grips",
        stats = { { statType = "WalkingSpeed", value = 0.2 } },
        resistances = { { id = "stun", multiplier = 0.5, source = "oblique_grips" } },
    },

    ["corner_grip"] = {
        blockedByEnemyResistance = true,
        statsKey = "corner_grip",
        stats = {
            { statType = "WalkingSpeed", value = 0.15 },
            { statType = "WeaponsSkillBonus", value = 25 },
        },
    },

    ["deep_18c_buttstock"] = {
        statsKey = "deep_18c_buttstock",
        stats = {
            { statType = "WalkingSpeed", value = -0.1 },
            { statType = "RangedSpreadReduction", value = 0.2 },
            { statType = "WeaponsSkillBonus", value = 10 },
        },
    },
}
end)())

-- From WeaponSights.lua
mergeInto(weaponAccessories, (function()
local laser = {
    blockedByEnemyResistance = true,
    statsKey = "deep_laser_1",
    stats = {
        { statType = "RangedSpreadReduction", value = 0.1 },
        { statType = "WeaponsSkillBonus", value = 10 },
        { statType = "TeamAttackMultiplier", value = -0.5 },
    },
}

return {
    ["focusingflashlight_small"] = laser,
    ["spreadflashlight_small"] = laser,
    ["deep_laser"] = laser,
    ["deep_laser_R"] = laser,

    ["holographic_sight"] = {
        blockedByEnemyResistance = true,
        statsKey = "holographic_sight",
        stats = {
            { statType = "RangedSpreadReduction", value = 0.3 },
            { statType = "WalkingSpeed", value = 0.2 },
            { statType = "RangedAttackMultiplier", value = 0.15 },
            { statType = "WeaponsSkillBonus", value = 15 },
        },
    },
    ["2x_sight"] = {
        blockedByEnemyResistance = true,
        statsKey = "2x_sight",
        stats = {
            { statType = "RangedSpreadReduction", value = 0.4 },
            { statType = "WeaponsSkillBonus", value = 10 },
            { statType = "RangedAttackMultiplier", value = 0.1 },
            { statType = "WalkingSpeed", value = 0.15 },
        },
    },
    ["2.5x_sight"] = {
        blockedByEnemyResistance = true,
        statsKey = "2.5x_sight",
        stats = {
            { statType = "RangedSpreadReduction", value = 0.6 },
            { statType = "WeaponsSkillBonus", value = 20 },
            { statType = "RangedAttackMultiplier", value = 0.05 },
            { statType = "WalkingSpeed", value = 0.1 },
        },
    },
    ["3x_sight"] = {
        blockedByEnemyResistance = true,
        statsKey = "3x_sight",
        stats = {
            { statType = "RangedSpreadReduction", value = 0.8 },
            { statType = "WeaponsSkillBonus", value = 30 },
            { statType = "WalkingSpeed", value = -0.25 },
        },
    },
    ["red_sight"] = {
        blockedByEnemyResistance = true,
        statsKey = "red_sight",
        stats = {
            { statType = "RangedSpreadReduction", value = 0.15 },
            { statType = "WalkingSpeed", value = 0.3 },
            { statType = "RangedAttackMultiplier", value = 0.2 },
            { statType = "WeaponsSkillBonus", value = 20 },
        },
    },
    ["thermalgoggles_sight"] = {
        blockedByEnemyResistance = true,
        statsKey = "thermalgoggles_sight",
        stats = {
            { statType = "RangedSpreadReduction", value = 0.3 },
            { statType = "WeaponsSkillBonus", value = -15 },
        },
    },
    ["thermalgoggles_sight_6x"] = {
        blockedByEnemyResistance = true,
        statsKey = "thermalgoggles_sight_6x",
        stats = {
            { statType = "RangedSpreadReduction", value = 0.8 },
            { statType = "WeaponsSkillBonus", value = 25 },
            { statType = "WalkingSpeed", value = -0.3 },
        },
    },
    ["8x_sight"] = {
        blockedByEnemyResistance = true,
        statsKey = "8x_sight",
        stats = {
            { statType = "RangedSpreadReduction", value = 0.9 },
            { statType = "WeaponsSkillBonus", value = 30 },
            { statType = "RangedAttackMultiplier", value = 0.3 },
            { statType = "RangedAttackSpeed", value = -0.2 },
            { statType = "WalkingSpeed", value = -0.3 },
        },
    },
    ["1_3x_sight"] = {
        blockedByEnemyResistance = true,
        statsKey = "1_3x_sight",
        stats = {
            { statType = "RangedSpreadReduction", value = 0.7 },
            { statType = "WeaponsSkillBonus", value = 25 },
        },
    },
}
end)())

-- From WeaponMuzzles.lua
mergeInto(weaponAccessories, (function()
local shortMarkers = {
    affliction = {
        { id = "deep_muzzle_short_detect", strength = 2 },
        { id = "deep_muzzle_none_detect", strength = 2 },
    },
}

local longMarkers = {
    affliction = {
        { id = "deep_muzzle_long_detect", strength = 2 },
        { id = "deep_muzzle_none_detect", strength = 2 },
    },
}

local function hostMoving(_, host)
    return host and host.Speed >= 1
end

local function hostStationary(_, host)
    return host and host.Speed < 1
end

local flashHider = {
    blockedByEnemyResistance = true,
    when = hostMoving,
    statsKey = "flash_hider",
    stats = {
        { statType = "RangedSpreadReduction", value = 0.1 },
        { statType = "RangedAttackMultiplier", value = 0.2 },
        { statType = "WeaponsSkillBonus", value = 10 },
    },
}

local compensator = {
    blockedByEnemyResistance = true,
    when = hostStationary,
    statsKey = "deep_compensator",
    stats = {
        { statType = "MaximumHealthMultiplier", value = 0.25 },
        { statType = "RangedSpreadReduction", value = 0.1 },
        { statType = "RangedAttackMultiplier", value = 0.1 },
        { statType = "WeaponsSkillBonus", value = 10 },
    },
}

return {
    ["extended_barrel"] = {
        effects = {
            {
                blockedByEnemyResistance = true,
                statsKey = "extended_barrel",
                stats = {
                    { statType = "RangedSpreadReduction", value = 0.3 },
                    { statType = "RangedAttackMultiplier", value = 0.2 },
                    { statType = "RangedAttackSpeed", value = -0.15 },
                    { statType = "WeaponsSkillBonus", value = -15 },
                },
            },
            longMarkers,
        },
    },
    ["deep_flash_hider"] = { pollInterval = 0.9, effects = { flashHider, shortMarkers } },
    ["deep_compensator"] = { pollInterval = 0.9, effects = { compensator, shortMarkers } },
    ["deep_muzzle_brake"] = {
        effects = {
            {
                blockedByEnemyResistance = true,
                statsKey = "deep_muzzle_brake",
                stats = {
                    { statType = "RangedSpreadReduction", value = 0.3 },
                    { statType = "WeaponsSkillBonus", value = 20 },
                },
            },
            shortMarkers,
        },
    },
    ["deep_muffler"] = {
        effects = {
            {
                blockedByEnemyResistance = true,
                statsKey = "deep_muffler",
                stats = {
                    { statType = "SoundRangeMultiplier", value = -0.8 },
                    { statType = "RangedSpreadReduction", value = 0.2 },
                    { statType = "WeaponsSkillBonus", value = -15 },
                },
                talentMarkers = { "deep_muffler" },
            },
            longMarkers,
        },
    },
}
end)())

-- From WeaponUnderbarrels.lua
mergeInto(weaponAccessories, (function()
local debuff = {
    blockedByEnemyResistance = true,
    statsKey = "deep_sub_hanging_debuff",
    stats = {
        { statType = "MovementSpeed", value = -0.2 },
        { statType = "WeaponsSkillBonus", value = -20 },
    },
}

local SHOTGUN_AMMO_TAG = Identifier("deep_round_shotgun_attenuation")
local function hasShotgunAmmo(_, _, accessory)
    local inventory = accessory and accessory.OwnInventory
    return inventory and inventory:FindItemByTag(SHOTGUN_AMMO_TAG, false) ~= nil
end

local shotgunMarker = {
    when = hasShotgunAmmo,
    talentMarkers = { "deep_shotgun_damgage_balance_12shell" },
}

return {
    ["deep_sub_hanging_master_key"] = { pollInterval = 0.9, effects = { debuff, shotgunMarker } },
    ["deep_sub_hanging_m203"] = debuff,
    ["deep_sub_hanging_gp25"] = debuff,
    ["deep_sub_hanging_qlg10a"] = debuff,
}
end)())

-- From WeaponMagazines.lua
mergeInto(weaponAccessories, (function()
local items = {}

local function add(itemIds, cfg)
    for _, itemId in ipairs(itemIds) do
        assert(not items[itemId], "duplicate weapon magazine config: " .. itemId)
        items[itemId] = cfg
    end
end

add({
    "deep_762x51_virtual_25_l7awm",
    "deep_762x51_virtual_10_m700",
    "deep_762x51_virtual_10_r93",
    "deep_762x54r_virtual_10_sv98",
    "deep_45acp_virtual_11_m1911",
}, {
    blockedByEnemyResistance = true,
    statsKey = "expansion_mag_light",
    stats = {
        { statType = "WeaponsSkillBonus", value = -10 },
        { statType = "MovementSpeed", value = -0.05 },
    },
})

add({
    "deep_556x45_virtual_40_stanag",
    "deep_545x39_virtual_45_6l26",
    "deep_762x39_virtual_40_6p2sb11",
    "deep_45acp_virtual_40_mac",
    "deep_46x30_virtual_40_mp7",
    "deep_9x19_virtual_33_glock",
    "deep_338lm_virtual_10_mk22",
    "deep_338lm_virtual_10_awm",
    "deep_762x51_virtual_20_m700",
    "deep_9x19_virtual_50_x5",
}, {
    blockedByEnemyResistance = true,
    statsKey = "expansion_mag",
    stats = {
        { statType = "WeaponsSkillBonus", value = -15 },
        { statType = "MovementSpeed", value = -0.1 },
    },
})

add({
    "deep_545x39_virtual_60_6l31",
    "deep_556x45_virtual_60_d60",
    "deep_556x45_virtual_60_stanag",
    "deep_762x39_virtual_50_x47",
    "deep_762x39_virtual_73_aka16",
    "deep_762x39_virtual_75_molot",
    "deep_762x51_virtual_50_x25",
    "deep_9x19_virtual_50_glock",
    "deep_45acp_virtual_50_tom50",
    "deep_58x42_virtual_75_qbz",
    "deep_762x51_virtual_50_m14",
    "deep_792x57_virtual_75_mg",
}, {
    blockedByEnemyResistance = true,
    statsKey = "expansion_drum",
    stats = {
        { statType = "WeaponsSkillBonus", value = -20 },
        { statType = "MovementSpeed", value = -0.15 },
    },
})

-- 12号霰弹25发弹鼓使用 VirtualizedMagazine，可混装霰弹/独头弹。
-- 衰减不在弹鼓上挂静态标记，由 DamageFallOffAll 按当前顶部弹种逐发判断。
add({
    "deep_12shell_virtual_25_aa12",
}, {
    blockedByEnemyResistance = true,
    statsKey = "expansion_drum",
    stats = {
        { statType = "WeaponsSkillBonus", value = -20 },
        { statType = "MovementSpeed", value = -0.15 },
    },
})

add({
    "deep_45acp_virtual_50_tom100",
    "deep_127x99_virtual_20_m82a1",
    "deep_545x39_virtual_95_rpk16",
    "deep_556x45_virtual_100_beta_cmag",
    "deep_556x45_virtual_100_stanag",
    "deep_58x42_virtual_100_qbz",
    "deep_792x57_virtual_300_mg",
}, {
    blockedByEnemyResistance = true,
    statsKey = "expansion_drum_heavy",
    stats = {
        { statType = "WeaponsSkillBonus", value = -30 },
        { statType = "MovementSpeed", value = -0.2 },
    },
})

-- 距离衰减已改由子弹物品的 <DeepDamageFallOffAll> 元素声明（DamageFallOff C# 模块），
-- 这里不再给弹匣/弹药写入 deep_damage_fall_off_* 标记。

-- 9x39 30发弹匣：轻型扩容惩罚（同一物品只能注册一次）
add({
    "deep_9x39_virtual_30_mod4",
    "deep_9x39_virtual_30_sr3m130",
}, {
    blockedByEnemyResistance = true,
    statsKey = "expansion_mag_light",
    stats = {
        { statType = "WeaponsSkillBonus", value = -10 },
        { statType = "MovementSpeed", value = -0.05 },
    },
})

return items
end)())

-- From HeldWeapons.lua
mergeInto(heldWeapons, (function()
local items = {}
local COMMON_TALENT = Identifier("deep_talent_all")
local ELITE_ENEMY_TALENT = Identifier("deep_talent_elite_enemy")

local function addEffect(itemIds, effect)
    for _, itemId in ipairs(itemIds) do
        local cfg = items[itemId]
        if not cfg then
            cfg = { effects = {} }
            items[itemId] = cfg
        end
        cfg.effects[#cfg.effects + 1] = effect
    end
end

local function hasTalent(character, identifier)
    return character and character:HasTalent(identifier)
end

local function isCrouched(character)
    local controller = character and character.AnimController
    return controller
        and LuaUserData.IsTargetType(controller, "Barotrauma.HumanoidAnimController")
        and controller.Crouching
end

local function vitalityAtMost(character, percentage)
    local maxVitality = character and character.MaxVitality
    return maxVitality and maxVitality > 0
        and character.Vitality / maxVitality <= percentage
end

local function hasCommonTalent(character)
    return hasTalent(character, COMMON_TALENT)
end

local function commonCrouched(character)
    return hasCommonTalent(character) and isCrouched(character)
end

local function commonBelow50(character)
    return hasCommonTalent(character) and vitalityAtMost(character, 0.5)
end

local function commonBelow80(character)
    return hasCommonTalent(character) and vitalityAtMost(character, 0.8)
end

local function commonBelow20(character)
    return hasCommonTalent(character) and vitalityAtMost(character, 0.2)
end

local function wuchuanCrouched(character)
    return (hasCommonTalent(character) or hasTalent(character, ELITE_ENEMY_TALENT))
        and isCrouched(character)
end

local function wuchuanHidden(character)
    return wuchuanCrouched(character) and vitalityAtMost(character, 0.5)
end

local function commonInSmoke(character)
    local health = character and character.CharacterHealth
    return hasCommonTalent(character) and health
        and health:GetAfflictionStrengthByIdentifier("m18_smoke") > 0
end

local function switchableValue(item, field)
    local component = item and item.GetComponentString
        and item.GetComponentString("RangedWeapon")
    local property = component and component.SerializableProperties
        and component.SerializableProperties[Identifier(field)]
    return property and property:GetValue(component)
end

local function currentFireMode(mode)
    return function(_, host)
        return tonumber(switchableValue(host, "currentFireModeSelected")) == mode
    end
end

local function currentProjectileWithMasterKey(_, host)
    if tonumber(switchableValue(host, "currentProjectileSelected")) == 1 then
        local inventory = host and host.OwnInventory
        local masterKey = inventory and inventory.GetItemAt and inventory:GetItemAt(1)
        return masterKey and masterKey.Prefab
            and tostring(masterKey.Prefab.Identifier) == "deep_sub_hanging_master_key"
    end
end

local function hasUpgradeTag(_, host)
    return host and host.HasTag and host.HasTag("deep_upgrade_tool_steel_tit_confirm")
end

local smg = {
    blockedByEnemyResistance = true,
    statsKey = "smg",
    stats = {
        { statType = "MaximumHealthMultiplier", value = 0.2 },
        { statType = "MovementSpeed", value = 0.15 },
        { statType = "FlowResistance", value = 1 },
    },
    resistances = { { id = "stun", multiplier = 0.7, source = "smg" } },
}

addEffect({
    "deep_c1",
    "deep_mac10",
    "deep_mp5k",
    "deep_mp5sd",
    "deep_mp7",
    "deep_p90",
    "deep_pdw",
    "deep_pp19",
    "deep_pp19_warrior",
    "deep_thompson",
    "deep_ump45",
    "deep_vector",
    "deep_vhs_d3_baka",
}, smg)

local muffler = {
    blockedByEnemyResistance = true,
    statsKey = "deep_muffler",
    stats = {
        { statType = "SoundRangeMultiplier", value = -0.8 },
        { statType = "RangedSpreadReduction", value = 0.2 },
        { statType = "WeaponsSkillBonus", value = -15 },
    },
    talentMarkers = { "deep_muffler" },
}

addEffect({
    "deep_asval",
    "deep_asvalmod4",
    "deep_g36c_roger",
    "deep_LYXN",
    "deep_mp5sd",
}, muffler)

addEffect({
    "deep_6p41_darkdog",
    "deep_dp28",
    "deep_hs3000",
    "deep_m249",
    "deep_m60",
    "deep_mg42",
    "deep_pkp",
    "deep_rm338_taizong",
    "deep_rpd_thesun",
    "deep_rpk",
    "deep_rpk16",
}, {
    blockedByEnemyResistance = true,
    when = commonCrouched,
    statsKey = "deep_machinegun_crouch",
    stats = { { statType = "RangedSpreadReduction", value = 0.7 } },
})

addEffect({
    "deep_6p41_darkdog",
    "deep_dp28",
    "deep_hs3000",
    "deep_m60",
    "deep_mg42",
    "deep_pkp",
    "deep_rm338_taizong",
}, {
    blockedByEnemyResistance = true,
    talentMarkers = { "deep_machinegunner_heavy_detect" },
})

addEffect({
    "deep_m249",
    "deep_rpd_thesun",
    "deep_rpk",
    "deep_rpk16",
}, {
    blockedByEnemyResistance = true,
    talentMarkers = { "deep_machinegunner_light_detect" },
})

addEffect({
    "deep_CZ75",
    "deep_FN57",
    "deep_fn57_mute",
    "deep_glock17",
    "deep_M1911",
    "deep_M45meusoc",
    "deep_pmm",
    "deep_USP",
}, {
    blockedByEnemyResistance = true,
    when = commonBelow50,
    statsKey = "deep_pistol_mozambique_aff",
    stats = {
        { statType = "AttackMultiplier", value = 0.5 },
        { statType = "RangedAttackSpeed", value = 0.1 },
    },
})

local heavySnipers = {
    "deep_m82a1",
    "deep_ntw20",
    "deep_ptrd",
}

addEffect(heavySnipers, {
    blockedByEnemyResistance = true,
    when = commonBelow80,
    statsKey = "deep_sniper_aim_heavy_damage_reduce_1",
    stats = {
        { statType = "AttackMultiplier", value = -0.1 },
        { statType = "RangedSpreadReduction", value = -0.3 },
    },
})

addEffect(heavySnipers, {
    blockedByEnemyResistance = true,
    when = commonBelow50,
    statsKey = "deep_sniper_aim_heavy_damage_reduce_2",
    stats = {
        { statType = "AttackMultiplier", value = -0.1 },
        { statType = "RangedSpreadReduction", value = -0.3 },
    },
})

addEffect(heavySnipers, {
    blockedByEnemyResistance = true,
    when = commonBelow20,
    statsKey = "deep_sniper_aim_heavy_damage_reduce_3",
    stats = {
        { statType = "AttackMultiplier", value = -0.1 },
        { statType = "RangedSpreadReduction", value = -0.3 },
    },
})

addEffect({ "deep_qbz_191", "deep_qbz_192" }, {
    talentMarkers = { "deep_stable_shooting" },
})

addEffect({ "deep_fn57_mute", "deep_sa58_sheep" }, {
    blockedByEnemyResistance = true,
    statsKey = "deep_fn57_mute",
    stats = {
        { statType = "SoundRangeMultiplier", value = -0.5 },
        { statType = "SightRangeMultiplier", value = -0.5 },
    },
})

addEffect({ "deep_sa58_sheep" }, {
    blockedByEnemyResistance = true,
    statsKey = "deep_laser_1",
    stats = {
        { statType = "RangedSpreadReduction", value = 0.1 },
        { statType = "WeaponsSkillBonus", value = 10 },
        { statType = "TeamAttackMultiplier", value = -0.5 },
    },
})

addEffect({ "deep_LYXN" }, {
    blockedByEnemyResistance = true,
    statsKey = "red_sight",
    stats = {
        { statType = "RangedSpreadReduction", value = 0.15 },
        { statType = "WalkingSpeed", value = 0.3 },
        { statType = "RangedAttackMultiplier", value = 0.2 },
        { statType = "WeaponsSkillBonus", value = 20 },
    },
})

-- 该效果对 miracleworker 提供 200% Affliction 抗性，原生 AbilityResistance
-- 会把负倍率钳制为 0，无法完全等价，因此保留为事件施加的 Affliction。
addEffect({ "deep_pp19" }, {
    blockedByEnemyResistance = true,
    affliction = { id = "deep_pp19_buffalo", strength = 2 },
})

addEffect({ "deep_knife" }, {
    blockedByEnemyResistance = true,
    when = commonInSmoke,
    statsKey = "deep_knife_detect_1",
    stats = {
        { statType = "MeleeAttackMultiplier", value = 20 },
        { statType = "MeleeAttackSpeed", value = -0.5 },
    },
})

addEffect({ "deep_wuchuan" }, {
    when = wuchuanCrouched,
    statsKey = "deep_wuchuan_crouch",
    stats = { { statType = "MeleeAttackSpeed", value = 3 } },
    resistances = { { id = "damage", multiplier = 0.2, source = "deep_wuchuan_crouch" } },
})

addEffect({ "deep_wuchuan" }, {
    when = wuchuanHidden,
    flags = { "IgnoredByEnemyAI" },
})

addEffect({ "deep_g36c_roger" }, {
    talentMarkers = { "chip_headshot_detect" },
})

-- SwitchableRangedWeapon modes and projectile selection. These were XML
-- OnActive Afflictions; the state machine now polls only the held host.
addEffect({
    "deep_74m_103", "deep_9a91", "deep_AK101", "deep_AK103", "deep_AK12",
    "deep_AK15", "deep_AK19", "deep_AK201", "deep_AK205", "deep_AK47",
    "deep_AK47_gold", "deep_AK74", "deep_AK74M", "deep_AK74M_mygo", "deep_AK81",
    "deep_AKM", "deep_arx200", "deep_ASH", "deep_asval", "deep_asvalmod4",
    "deep_aug", "deep_c1", "deep_c7a1", "deep_C8-SFW", "deep_EF88", "deep_FAMAS",
    "deep_G36C", "deep_g3a3", "deep_HK33", "deep_hk416", "deep_L85A2", "deep_LYXN",
    "deep_m4", "deep_mac10", "deep_mk17_peach", "deep_mkb42h", "deep_mp5k",
    "deep_mp5sd", "deep_mp7", "deep_ots12", "deep_ots14", "deep_p90", "deep_pdw",
    "deep_pp19", "deep_pp19_warrior", "deep_qbz_03", "deep_qbz_191", "deep_qbz_192",
    "deep_qbz_95", "deep_qbz_95_1", "deep_qbz_97", "deep_qbz95_chixiao", "deep_R4C",
    "deep_rpk", "deep_rpk16", "deep_sa58_sheep", "deep_SCAR-H", "deep_SCAR-H_shield",
    "deep_sg556", "deep_sr3m", "deep_thompson", "deep_ump45", "deep_vector",
    "deep_vhs_d3_baka",
}, {
    pollInterval = 0.9,
    when = currentFireMode(1),
    statsKey = "deep_Semi",
    statGroup = "deep_Semi",
    stats = {
        { statType = "RangedAttackMultiplier", value = 0.3 },
        { statType = "RangedSpreadReduction", value = 0.7 },
    },
})

addEffect({
    "deep_FAMAS", "deep_hk416", "deep_m4", "deep_mp5k", "deep_mp5sd", "deep_mp7",
    "deep_pdw", "deep_sg556", "deep_ump45", "deep_vector",
}, {
    pollInterval = 0.9,
    when = currentFireMode(2),
    statsKey = "deep_Burst",
    blocksStatGroups = { "deep_Semi" },
    stats = {
        { statType = "RangedAttackMultiplier", value = 0.1 },
        { statType = "RangedSpreadReduction", value = 0.5 },
    },
})

addEffect({
    "deep_1887", "deep_410", "deep_aa12", "deep_bosg", "deep_doublebarrel",
    "deep_m4_super90", "deep_m590", "deep_m870", "deep_pigcat_three_shotgun",
    "deep_short_doublebarrel", "deep_supernova",
}, {
    talentMarkers = { "deep_shotgun_damgage_balance" },
})

addEffect({
    "deep_74m_103", "deep_AK103", "deep_AK12", "deep_AK15", "deep_AK19", "deep_AK201",
    "deep_AK205", "deep_AK74M", "deep_AK74M_mygo", "deep_AKM", "deep_arx200", "deep_ASH",
    "deep_c7a1", "deep_C8-SFW", "deep_FAMAS", "deep_G36C", "deep_g3a3", "deep_HK33",
    "deep_hk416", "deep_L85A2", "deep_LYXN", "deep_mk17_peach", "deep_mkb42h", "deep_qbz_03",
    "deep_qbz_191", "deep_qbz_192", "deep_qbz_95_1", "deep_qbz_97", "deep_qbz95_chixiao",
    "deep_R4C", "deep_SCAR-H", "deep_SCAR-H_shield", "deep_sg556",
}, {
    pollInterval = 0.5,
    when = currentProjectileWithMasterKey,
    talentMarkers = { "deep_shotgun_damgage_balance" },
})

local upgradeRifles = {
    "deep_9a91", "deep_AK101", "deep_AK103", "deep_AK201", "deep_AK47", "deep_AK47_gold",
    "deep_AK74", "deep_AK74M", "deep_AK81", "deep_AKM", "deep_arx200", "deep_aug",
    "deep_c7a1", "deep_C8-SFW", "deep_EF88", "deep_FAMAS", "deep_G36C", "deep_g3a3",
    "deep_HK33", "deep_L85A2", "deep_m4", "deep_ots12", "deep_qbz_95", "deep_sg556",
}

local upgradeSmgs = {
    "deep_c1", "deep_mac10", "deep_mp5k", "deep_mp5sd", "deep_p90", "deep_pdw",
    "deep_thompson", "deep_ump45",
}

local upgradePistols = {
    "deep_44Magnum", "deep_FN57", "deep_glock17", "deep_M1911", "deep_pmm", "deep_USP",
}

local upgradeSnipers = {
    "deep_56ban", "deep_98k", "deep_AWM", "deep_fn49", "deep_gew43", "deep_Lee",
    "deep_m1_garand", "deep_m14", "deep_M1903", "deep_M700", "deep_Mosin", "deep_ptrd",
    "deep_R93", "deep_sks", "deep_sr25", "deep_sv98", "deep_type_38", "deep_zhongzheng",
}

local upgradeMachineguns = { "deep_dp28", "deep_m60", "deep_rpk", "deep_rpk16" }
local upgradeShotguns = { "deep_1887", "deep_doublebarrel", "deep_m590", "deep_short_doublebarrel", "deep_supernova" }
local upgradeGrenadeLaunchers = { "deep_gl40", "deep_m79" }

local function addUpgradeEffect(itemIds, statsKey, stats)
    addEffect(itemIds, {
        pollInterval = 0.25,
        when = hasUpgradeTag,
        statsKey = statsKey,
        stats = stats,
    })
end

local commonUpgradeStats = {
    { statType = "RangedAttackMultiplier", value = 0.3 },
    { statType = "RangedAttackSpeed", value = 0.1 },
    { statType = "RangedSpreadReduction", value = 0.5 },
}
addUpgradeEffect(upgradeRifles, "deep_upgrade_rifle", commonUpgradeStats)
addUpgradeEffect(upgradeSmgs, "deep_upgrade_smg", commonUpgradeStats)
addUpgradeEffect(upgradePistols, "deep_upgrade_pistol", commonUpgradeStats)
addUpgradeEffect(upgradeSnipers, "deep_upgrade_sniper", commonUpgradeStats)
addUpgradeEffect(upgradeMachineguns, "deep_upgrade_machinegun", commonUpgradeStats)
addUpgradeEffect(upgradeShotguns, "deep_upgrade_shotgun", {
    { statType = "RangedAttackMultiplier", value = 0.3 },
    { statType = "RangedAttackSpeed", value = 0.1 },
})
addUpgradeEffect(upgradeGrenadeLaunchers, "deep_upgrade_gl", {
    { statType = "RangedAttackMultiplier", value = 0.3 },
})

return items
end)())

return { subItems = subItems, weaponAccessories = weaponAccessories, heldWeapons = heldWeapons }
