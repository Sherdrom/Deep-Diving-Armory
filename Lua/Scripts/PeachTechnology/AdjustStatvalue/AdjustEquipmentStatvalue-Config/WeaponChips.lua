-- Weapon chips migrated to item XML: every effect now lives in <DeepEquipEffects> on the chip item
-- (weapon/sight/accessory.xml) and is applied by the C# AdjustEquipmentStat module.
-- Do not add chip entries here again: they would be applied a second time.
--
-- chip_friendly_fire: friendly fire scaling is the deep_friendlydamagemultiplier item attribute,
-- handled by the C# NoFriendlyDamage module (a legacy marker also zeroed friendly healing).
-- chip_gun_in_water: the in-water multiplier is the deep_inwatermultiplier ammo attribute, and the
-- C# DamageFallOff module reads the chip directly from the held weapon's container.
return {}
