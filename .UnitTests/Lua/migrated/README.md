# Migrated Lua tests

These Lua tests cover scripts whose behaviour now lives in the C# plugin under
`SharedProject/SharedSource/<Feature>/`. The Lua implementations were disabled with a
`do return end` header, so they no longer register the hooks these tests stub out and the
tests cannot pass any more. They are kept for reference only.

CI runs `lua5.4 .UnitTests/Lua/*.test.lua`, which does not recurse, so nothing in this
directory is executed. Restore a test to the parent directory if the Lua script is ever
re-enabled.

| Test | Former Lua script | C# replacement |
| --- | --- | --- |
| `GiveTalents.test.lua` | `Lua/Scripts/PeachTechnology/GiveTalents.lua` | `SharedSource/GiveTalents/` |
| `HeadShotMultiplier.test.lua` | `Lua/Scripts/PeachTechnology/HeadShotMultiplier.lua` | `SharedSource/HeadShotMultiplier/` |
| `DamageFallOffAll.test.lua` | `Lua/Scripts/PeachTechnology/DamageFallOffAll.lua` | `SharedSource/DamageFallOff/` |
| `NoFriendlyDamage.test.lua` | `Lua/Scripts/PeachTechnology/NoFriendlyDamage.lua` | `SharedSource/NoFriendlyDamage/` |
| `AdjustEquipmentSpawnSync.test.lua` | `Lua/Scripts/PeachTechnology/AdjustStatvalue/AdjustEquipmentStatvalue.lua` | `SharedSource/AdjustEquipmentStat/` |
| `AdjustEquipmentStatvalue.test.lua` | `Lua/Scripts/PeachTechnology/AdjustStatvalue/AdjustEquipmentStatvalue.lua` | `SharedSource/AdjustEquipmentStat/` |
| `EnemyBattleBehavior.test.lua` | `Lua/Scripts/PeachTechnology/EnemyBattleBehavior.lua` | `SharedSource/EnemyBattleBehavior/` |
| `MissileFramework.test.lua` | `Lua/Scripts/AliceTechnology/missileframework.lua` | none (disabled, not migrated; only consumer `deep_fgm172a/b` lives in `weapon/explosive/launchers.xml`, which is absent from `filelist.xml`, so the prefab never loaded and the SACLOS framework never guided anything) |
| `VirtualMagazineReload.test.lua` | `Lua/Scripts/BenzeneTechnology/{reloadPatch,VirtualMagazineReload}.lua` | `SharedSource/MagazineReload/` (covered by `DeepAmmoLoaderRegression/MagazineReloadTests.cs`) |
