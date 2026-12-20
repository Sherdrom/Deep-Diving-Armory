-- SpawnBlindBox.lua
-- When a StatusEffect triggers a configured <LuaHook name="..." />, this script
-- rolls a weighted "blind box" and spawns the selected item into the
-- target character's inventory (or equips it if configured).
-- Supports multiple hooks, each with an independent item pool.

-- Moved to C#: SharedProject/SharedSource/SpawnBlindBox (BlindBoxPatch).
-- The pools now live in the NPC itemsets as <DeepBlindBox>/<DeepPrize> elements; kept as a fallback reference, do not execute twice.
-- The hookName values below point at NPC equipment items removed in e9a8ede6; historical reference only.
do return end

local MOD_NAME = "SpawnBlindBox"

-- ==================== Configuration ====================
-- debug          : true to print diagnostic logs, false for silent operation
-- hooks          : array of hook configs. Each hook has its own independent item pool.
--   hookName     : string  - must match the name attribute in <LuaHook name="..." />
--   items        : table   - blind box pool for this hook. weight is relative;
--                            higher weight = higher probability of being selected.
--     id         : string  - item prefab identifier
--     weight     : number  - relative probability weight
--     amount     (int)    - how many of this item to spawn per roll (default 1)
--     equip      (bool)   - try to equip to an allowed slot (default: hookConfig.equip)
--     forceEquip (bool)   - replace existing item in slot (default: hookConfig.forceEquip)
--     containIn  (string) - item id of a container already in the
--                            inventory; spawns inside its OwnInventory
--     contains   (table)  - items to spawn inside THIS item's OwnInventory
--                            after it is spawned (e.g. magazine into smg)
--     condition  (float)  - item condition (raw value, clamped to [0, MaxCondition])
--     quality    (int)    - item quality level
--     bundle     (table)  - prize bundle: a single roll that yields multiple items.
--                            When set, "id" is ignored; each entry in bundle is a
--                            full item config (supports all item options above
--                            except nested bundle).
--     tags       (table)  - item tags for tag-based selection. When set, "id" is
--                            ignored; a random prefab matching ANY of these tags
--                            is selected each roll. Supports all item options.
--     excludeTags(table)  - exclude prefabs that have ANY of these tags.
--                            Only used together with "tags".
--   amount       : number  - blind box rolls per trigger (each roll picks 1 item)
--   equip        : bool    - default equip behavior (overridable per item)
--   forceEquip   : bool    - default force-equip behavior (overridable per item)
--   condition    (float)  - default condition for all items in this pool
--   quality      (int)    - default quality for all items in this pool

local CONFIG = {
    debug = false,

    hooks = {
        {
            hookName = "deep_separatist_soldier_moderate_equipment",--分离士兵装备
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "gssh01_headset", equip = true},
                               { id = "deep_m1", equip = true, contains = { { id = "deep_plate_metal_6", amount = 1 } }},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "tanzan_m22", equip = true},
                               { id = "deep_6b13", equip = true, contains = { { id = "deep_plate_metal_6", amount = 1 } }},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },

        {
            hookName = "deep_separatist_soldier_moderate_equipment_bag",--分离士兵装备
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_bb102", forceEquip = true},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },

        {
            hookName = "deep_separatist_soldier_moderate_equipment_weapon",--分离士兵武器
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_AK74M", contains = { { id = "deep_545x39_virtual_30_6l23", amount = 1 } }},
                               { id = "deep_545x39_virtual_30_6l23", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_AK103", contains = { { id = "deep_762x39_virtual_30_ak103", amount = 1 } }},
                               { id = "deep_762x39_virtual_30_ak103", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_AKM", contains = { { id = "deep_762x39_virtual_30_ak103", amount = 1 } }},
                               { id = "deep_762x39_virtual_30_ak103", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_AK201", contains = { { id = "deep_556x45_virtual_30_stanag", amount = 1 } }},
                               { id = "deep_556x45_virtual_30_stanag", amount = 4},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_Fearless_Vanguard_equipment",--无畏先锋装备
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "headset", equip = true},
                               { id = "deep_Fearless_Vanguard", equip = true},
                               { id = "deep_Obsidian", equip = true, contains = { { id = "deep_plate_composite_7", amount = 1 },{ id = "deep_plate_composite_arm_7", amount = 1 }}},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_thunder", equip = true},
                               { id = "deep_Fearless_Vanguard", equip = true},
                               { id = "deep_Guardian", equip = true, contains = { { id = "deep_plate_composite_7", amount = 1 } }},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_Fearless_Vanguard_equipment_bag",--无畏先锋装备
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_ghost_bag", forceEquip = true},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_t30_black", forceEquip = true},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_Fearless_Vanguard_equipment_weapon",--无畏先锋武器
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_mp7", contains = { { id = "deep_46x30_virtual_30_mp7", amount = 1 },{ id = "holographic_sight", amount = 1 } }},
                               { id = "deep_46x30_virtual_30_mp7", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_p90", contains = { { id = "deep_57x28_virtual_50_p90", amount = 1 },{ id = "holographic_sight", amount = 1 } }},
                               { id = "deep_57x28_virtual_50_p90", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_mp5sd", contains = { { id = "deep_9x19_virtual_30_mp5", amount = 1 },{ id = "holographic_sight", amount = 1 } }},
                               { id = "deep_9x19_virtual_30_mp5", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_pdw", contains = { { id = "deep_9x19_virtual_30_mp5", amount = 1 },{ id = "holographic_sight", amount = 1 } }},
                               { id = "deep_9x19_virtual_30_mp5", amount = 4},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_sniper_equipment",--狙击手装备
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_hpc", equip = true, contains = { { id = "deep_plate_ceramic_7", amount = 1 }}},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_Guardian", equip = true, contains = { { id = "deep_plate_ceramic_7", amount = 1 } }},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "thor", equip = true, contains = { { id = "deep_plate_ceramic_7", amount = 1 } }},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_sniper_equipment_bag",--狙击手装备
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_ghost_bag", forceEquip = true},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_sniper_equipment_weapon",--狙击手武器
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_AWM", contains = { { id = "deep_338lm_virtual_10_awm", amount = 1 },{ id = "1_3x_sight", amount = 1 } }},
                               { id = "deep_338lm_virtual_10_awm", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_r93", contains = { { id = "deep_762x51_virtual_10_r93", amount = 1 },{ id = "1_3x_sight", amount = 1 }}},
                               { id = "deep_762x51_virtual_10_r93", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_m700", contains = { { id = "deep_762x51_virtual_20_m700", amount = 1 },{ id = "1_3x_sight", amount = 1 }}},
                               { id = "deep_762x51_virtual_20_m700", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_sr25", contains = { { id = "deep_762x51_virtual_20_kac", amount = 1 },{ id = "1_3x_sight", amount = 1 }}},
                               { id = "deep_762x51_virtual_20_kac", amount = 4},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_special_forces_equipment",--特战队员装备
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_fast_helmet_ghost_origin_npc_thermalgoggles", equip = true},
                               { id = "deep_Guardian", equip = true, contains = { { id = "deep_plate_ceramic_7", amount = 1 }}},
                           },
                },
                {
                     weight = 25,
                     bundle = {
                               { id = "deep_fast_helmet_black_npc_thermalgoggles", equip = true},
                               { id = "deep_Ghost", equip = true},
                               { id = "deep_Guardian", equip = true, contains = { { id = "deep_plate_ceramic_7", amount = 1 }}},
                           },
                },
                {
                     weight = 25,
                     bundle = {
                               { id = "deep_fast_helmet_black_npc_thermalgoggles", equip = true},
                               { id = "deep_m43", equip = true},
                               { id = "thor", equip = true, contains = { { id = "deep_plate_ceramic_7", amount = 1 }}},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_special_forces_equipment_bag",--特战队员装备
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_ghost_bag", forceEquip = true},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_t30_black", forceEquip = true},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_special_forces_equipment_weapon",--特战队员武器
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_hk416", contains = { { id = "deep_556x45_virtual_30_stanag", amount = 1 },{ id = "2.5x_sight", amount = 1 }}},
                               { id = "deep_556x45_virtual_30_stanag", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_R4C", contains = { { id = "deep_556x45_virtual_30_stanag", amount = 1 },{ id = "2.5x_sight", amount = 1 }}},
                               { id = "deep_556x45_virtual_30_stanag", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_qbz_97", contains = { { id = "deep_556x45_virtual_30_stanag", amount = 1 },{ id = "2.5x_sight", amount = 1 }}},
                               { id = "deep_556x45_virtual_30_stanag", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_AK19", contains = { { id = "deep_556x45_virtual_30_stanag", amount = 1 },{ id = "2.5x_sight", amount = 1 }}},
                               { id = "deep_556x45_virtual_30_stanag", amount = 4},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_leader_equipment_bag",--首领装备
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_ghost_bag", forceEquip = true},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_t30_black", forceEquip = true},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_leader_equipment_weapon",--首领武器
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_SCAR-H", contains = { { id = "deep_762x51_virtual_50_x25", amount = 1 },{ id = "1_3x_sight", amount = 1 }}},
                               { id = "deep_762x51_virtual_50_x25", amount = 3},
                           },
                },
                {
                     weight = 25,
                     bundle = {
                               { id = "deep_m4_super90", contains = { { id = "deep_12shell_lead", amount = 7 }}},
                               { id = "deep_12shell_lead", amount = 12},
                           },
                },
                {
                     weight = 25,
                     bundle = {
                               { id = "deep_m4_super90", contains = { { id = "deep_12slug_phy", amount = 7 }}},
                               { id = "deep_12slug_phy", amount = 12},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_m249", contains = { { id = "deep_556x45_virtual_100_m249", amount = 1 },{ id = "1_3x_sight", amount = 1 }}},
                               { id = "deep_556x45_virtual_100_m249", amount = 2},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_sniper_elite_equipment_weapon",--狙击手精英武器
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_m82a1", forceEquip=true,contains = { { id = "deep_127x99_virtual_10_m82a1", amount = 1 },{ id = "1_3x_sight", amount = 1 } }},
                               { id = "deep_127x99_virtual_10_m82a1", amount = 2},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_AWM", contains = { { id = "deep_338lm_virtual_10_awm", amount = 1 },{ id = "1_3x_sight", amount = 1 } }},
                               { id = "deep_338lm_virtual_10_awm", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_r93", contains = { { id = "deep_762x51_virtual_10_r93", amount = 1 },{ id = "1_3x_sight", amount = 1 }}},
                               { id = "deep_762x51_virtual_10_r93", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_m700", contains = { { id = "deep_762x51_virtual_20_m700", amount = 1 },{ id = "1_3x_sight", amount = 1 }}},
                               { id = "deep_762x51_virtual_20_m700", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_sr25", contains = { { id = "deep_762x51_virtual_20_kac", amount = 1 },{ id = "1_3x_sight", amount = 1 }}},
                               { id = "deep_762x51_virtual_20_kac", amount = 4},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_hunter_elite_equipment",--追猎装备
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_hpc", equip = true, contains = { { id = "deep_plate_composite_7", amount = 1 }}},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_Guardian", equip = true, contains = { { id = "deep_plate_composite_7", amount = 1 } }},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "thor", equip = true, contains = { { id = "deep_plate_composite_7", amount = 1 } }},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_Obsidian", equip = true, contains = { { id = "deep_plate_composite_7", amount = 1 },{ id = "deep_plate_composite_arm_7", amount = 1 } }},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        {
            hookName = "deep_ghost_hunter_elite_equipment_weapon",--追猎武器
            items = {
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_mp7", forceEquip=true,contains = { { id = "deep_46x30_virtual_30_mp7", amount = 1 },{ id = "red_sight", amount = 1 } }},
                               { id = "deep_46x30_virtual_30_mp7", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_hk416", forceEquip=true,contains = { { id = "deep_556x45_virtual_30_stanag", amount = 1 },{ id = "red_sight", amount = 1 } }},
                               { id = "deep_556x45_virtual_30_stanag", amount = 4},
                           },
                },
                {
                     weight = 50,
                     bundle = {
                               { id = "deep_R4C", forceEquip=true,contains = { { id = "deep_556x45_virtual_30_stanag", amount = 1 },{ id = "red_sight", amount = 1 } }},
                               { id = "deep_556x45_virtual_30_stanag", amount = 4},
                           },
                },
            },
            amount = 1,
            equip = false,
            forceEquip = false,
        },
        -- Example: a second hook with pool-level condition/quality defaults
        -- {
        --     hookName = "spawnarmor",
        --     items = {
        --         { id = "combatsuit",  weight = 40, equip = true },
        --         { id = "divingsuit",  weight = 60, equip = true },
        --     },
        --     amount = 1,
        --     equip = true,
        --     forceEquip = false,
        --     condition = 60,
        --     quality = 1,
        -- },

        -- Example: tag-based item selection (random from all matching prefabs)
        -- {
        --     hookName = "spawnrandomweapon",
        --     items = {
        --         { tags = { "weapon" }, weight = 50 },
        --         { tags = { "weapon", "secweapon" }, excludeTags = { "melee" }, weight = 30 },
        --     },
        --     amount = 1,
        -- },

        --bundle = {
        --{ id = "smg", quality = 1, contains = { { id = "smgmagazine", amount = 3 } } },
        --{ id = "combathelmet",  equip = true },
        --{ id = "combatarmor",   equip = true, forceEquip = true },
    --},
    },
}

-- ==================== Logging ====================

local function Log(msg)
    if CONFIG.debug then
        print("[" .. MOD_NAME .. "] " .. tostring(msg))
    end
end

local function LogError(msg)
    print("[" .. MOD_NAME .. "][ERROR] " .. tostring(msg))
end

-- 通知 NpcMagazineLoadout 重新填充虚拟弹匣(服务端):
-- 盲盒物品经 AddItemToSpawnQueue 异步生成, 通常晚于 NpcMagazineLoadout 基于
-- HumanPrefab.InitializeItem 的填充窗口(ProcessDelay 0.5s), 本体及 contains 配置
-- 生成的虚拟弹匣(如 deep_57x28_virtual_50_p90)会错过填充; 该调用让其在弹匣
-- 就位后按已记录的 NPC 身份再做一次填充。NpcMagazineLoadout 仅服务端加载,
-- 客户端或未配置身份的角色下该全局表/记录不存在, 此处判空自动跳过。
local function NotifyMagazineLoadout(character)
    if character == nil or character.Removed then return end
    if NpcMagazineLoadout ~= nil and NpcMagazineLoadout.RequeueCharacter ~= nil then
        NpcMagazineLoadout.RequeueCharacter(character)
    end
end

-- ==================== Entity Resolution ====================

-- Resolve the target Character from the entity passed to the LuaHook.
-- StatusEffect may target a Character directly, or an Item held by a Character.
-- Uses LuaUserData.IsTargetType for reliable CLR type checking
-- (entity:GetType().Name is unreliable in MoonSharp; type() returns "userdata").
local function GetCharacterFromEntity(entity)
    if entity == nil then return nil end

    if LuaUserData.IsTargetType(entity, "Barotrauma.Character") then
        return entity
    end

    if LuaUserData.IsTargetType(entity, "Barotrauma.Item") then
        local parentInventory = entity.ParentInventory
        if parentInventory == nil then return nil end
        local owner = parentInventory.Owner
        if owner ~= nil and LuaUserData.IsTargetType(owner, "Barotrauma.Character") then
            return owner
        end
        return nil
    end

    return nil
end

-- ==================== Weighted Random Selection ====================

-- Precompute total weight for each hook config at load time.
for _, hookCfg in ipairs(CONFIG.hooks) do
    local tw = 0
    for _, entry in ipairs(hookCfg.items) do
        local w = entry.weight or 0
        if w < 0 then w = 0 end
        tw = tw + w
    end
    hookCfg.totalWeight = tw

    if tw <= 0 then
        LogError("Hook '" .. tostring(hookCfg.hookName)
            .. "' has empty pool or all weights are zero.")
    end
end

-- Returns the selected item config table for the given hook, or nil if invalid.
local function SelectWeightedItem(hookCfg)
    if hookCfg.totalWeight <= 0 then return nil end

    local roll = math.random(1, hookCfg.totalWeight)
    local accumulated = 0

    for _, entry in ipairs(hookCfg.items) do
        local w = entry.weight or 0
        if w < 0 then w = 0 end
        accumulated = accumulated + w
        if roll <= accumulated then
            return entry
        end
    end

    -- Should never reach here if totalWeight is correct, but guard anyway.
    return hookCfg.items[#hookCfg.items]
end

-- ==================== Tag-based Prefab Resolution ====================

-- Find all ItemPrefabs matching the given tag criteria.
-- includeTags: array of tag strings (OR logic - prefab matches if it has any).
-- excludeTags: array of tag strings (prefab excluded if it has any).
-- Returns a list of ItemPrefab objects.
local function FindPrefabsByTags(includeTags, excludeTags)
    local result = {}
    for prefab in ItemPrefab.Prefabs do
        local matched = false
        for _, tag in ipairs(includeTags) do
            if prefab.Tags.Contains(tag) then
                matched = true
                break
            end
        end
        if not matched then
            -- skip
        else
            local excluded = false
            if excludeTags ~= nil then
                for _, tag in ipairs(excludeTags) do
                    if prefab.Tags.Contains(tag) then
                        excluded = true
                        break
                    end
                end
            end
            if not excluded then
                result[#result + 1] = prefab
            end
        end
    end
    return result
end

-- Build tag-based prefab cache at load time.
-- For each item config (including bundle and contains sub-entries) that uses
-- "tags", resolve matching prefabs once and cache them in itemCfg.cachedPrefabs.
local function BuildTagCache(itemCfg)
    if itemCfg.tags ~= nil then
        itemCfg.cachedPrefabs = FindPrefabsByTags(itemCfg.tags, itemCfg.excludeTags)
        if #itemCfg.cachedPrefabs == 0 then
            local tagStr = table.concat(itemCfg.tags, ", ")
            LogError("No items found matching tags: " .. tagStr)
        end
    end
    if itemCfg.bundle ~= nil then
        for _, subItemCfg in ipairs(itemCfg.bundle) do
            BuildTagCache(subItemCfg)
        end
    end
    if itemCfg.contains ~= nil then
        for _, subItemCfg in ipairs(itemCfg.contains) do
            BuildTagCache(subItemCfg)
        end
    end
end

for _, hookCfg in ipairs(CONFIG.hooks) do
    for _, itemCfg in ipairs(hookCfg.items) do
        BuildTagCache(itemCfg)
    end
end

-- Resolve prefab from item config at runtime.
-- If "tags" is set, picks a random prefab from the cached matches.
-- Otherwise, looks up by "id".
-- Returns (prefab, name) or (nil, nil) if not found.
local function ResolvePrefab(itemCfg)
    if itemCfg.tags ~= nil then
        local cached = itemCfg.cachedPrefabs
        if cached == nil or #cached == 0 then
            return nil, nil
        end
        local prefab = cached[math.random(1, #cached)]
        return prefab, prefab.Identifier.Value
    end

    local prefab = ItemPrefab.GetItemPrefab(itemCfg.id)
    if prefab == nil then return nil, nil end
    return prefab, itemCfg.id
end

-- ==================== Item Spawning ====================

-- Equipment slot types to try (excludes InvSlotType.Any).
-- Cannot iterate item.AllowedSlots directly because it returns an
-- IEnumerable<InvSlotType> (HashSet) which is userdata in Lua, not a table.
local EQUIP_SLOT_TYPES = {
    InvSlotType.RightHand,
    InvSlotType.LeftHand,
    InvSlotType.Head,
    InvSlotType.Face,
    InvSlotType.InnerClothes,
    InvSlotType.OuterClothes,
    InvSlotType.Headset,
    InvSlotType.Card,
    InvSlotType.Bag,
}

-- DeepSlotExpanded 自定义槽位兼容:
-- InvSlotType 为 int32 Flags 枚举, 框架以 16384(2^14)~2^30 高段 bit 声明自定义槽
-- (本模组 DeepSlotExpandedSlots.xml: 弹挂2^24/目镜2^25/头套2^26)。
-- 框架的 Item 构造 postfix 已把命中物品的来源槽位(如胸挂的 Headset)改写为自定义 bit,
-- 因此这类物品在上方原版槽位必然 TryPutItem 失败; 此处在原版槽位全部失败后
-- 逐个尝试框架合法 bit 区间, FindLimbSlot 对未声明的 bit 返回 -1 自然跳过,
-- 不耦合具体槽位声明, 后续 XML 新增槽位无需改动本脚本。
local CUSTOM_SLOT_BITS = {}
for power = 14, 30 do
    CUSTOM_SLOT_BITS[#CUSTOM_SLOT_BITS + 1] = 2 ^ power
end

-- 尝试将物品装入单个槽位类型(原版 InvSlotType 或自定义 bit 数值均可)。
-- 返回 true 表示成功装备。
local function TryEquipIntoSlotType(character, inventory, item, forceEquip, slotType)
    local slotIndex = inventory.FindLimbSlot(slotType)
    if slotIndex < 0 then return false end

    if forceEquip then
        local existingItem = inventory.GetItemInLimbSlot(slotType)
        if existingItem ~= nil then
            existingItem.Unequip(character)
            inventory.RemoveItem(existingItem)

            if inventory.TryPutItem(item, slotIndex, false, false, character, true, false, true) then
                item.UnequipAutomatically = false
                Entity.Spawner.AddItemToRemoveQueue(existingItem)
                Log("Replaced: " .. tostring(existingItem.Prefab.Identifier.Value)
                    .. " with " .. tostring(item.Prefab.Identifier.Value)
                    .. " in slot " .. tostring(slotType))
                return true
            end

            -- New item does not fit this slot, restore old item
            inventory.ForceToSlot(existingItem, slotIndex)
            existingItem.Equip(character)
        else
            if inventory.TryPutItem(item, slotIndex, false, false, character, true, false, true) then
                item.UnequipAutomatically = false
                Log("Equipped: " .. tostring(item.Prefab.Identifier.Value)
                    .. " to slot " .. tostring(slotType))
                return true
            end
        end
    else
        if inventory.TryPutItem(item, slotIndex, false, false, character, true, false, true) then
            item.UnequipAutomatically = false
            Log("Equipped: " .. tostring(item.Prefab.Identifier.Value)
                .. " to slot " .. tostring(slotType))
            return true
        end
    end
    return false
end

-- Try to equip an item to one of its allowed equipment slots.
-- Returns true if successfully equipped.
local function TryEquipToSlot(character, inventory, item, forceEquip)
    -- 原版槽位优先, 全部失败后逐个尝试 DeepSlotExpanded 自定义槽 bit
    for _, slotType in ipairs(EQUIP_SLOT_TYPES) do
        if TryEquipIntoSlotType(character, inventory, item, forceEquip, slotType) then
            return true
        end
    end
    for _, bit in ipairs(CUSTOM_SLOT_BITS) do
        if TryEquipIntoSlotType(character, inventory, item, forceEquip, bit) then
            return true
        end
    end
    return false
end

-- Fallback: place item in the first available Any slot.
local function TryPlaceInAnySlot(character, inventory, item)
    for i = 0, inventory.Capacity - 1 do
        if inventory.IsSlotEmpty(i) then
            if inventory.TryPutItem(item, i, false, false, character, true, false, true) then
                Log("Placed in inventory: " .. tostring(item.Prefab.Identifier.Value))
                return true
            end
        end
    end
    return false
end

-- Spawn contained items inside a spawned item's OwnInventory.
-- Used by the "contains" config: e.g. spawn a magazine inside a just-spawned smg.
-- character: 用于在子物品真正生成后通知 NpcMagazineLoadout 填充虚拟弹匣。
-- 注意: EntitySpawnerBudget 对生成队列按每帧0.25ms预算节流, 子物品(如枪内弹匣)
-- 从入队到实际生成可能间隔数秒, 因此必须在 innerItem 回调(实际生成时刻)通知;
-- 若在入队时通知, 重处理窗口(ProcessDelay 0.5s)会早于弹匣生成而错过填充,
-- 表现为备用弹匣(先入队先生成)已填充、枪内弹匣(后生成)保持空弹。
local function SpawnContainedItems(spawnedItem, containsConfig, character)
    if spawnedItem == nil then return end
    if containsConfig == nil or #containsConfig == 0 then return end

    local ownInventory = spawnedItem.OwnInventory
    if ownInventory == nil then
        LogError("Item has no OwnInventory for contains: "
            .. tostring(spawnedItem.Prefab.Identifier.Value))
        return
    end

    for _, subCfg in ipairs(containsConfig) do
        local subPrefab, subName = ResolvePrefab(subCfg)
        if subPrefab == nil then
            if subCfg.tags ~= nil then
                LogError("Contained item prefab not found for tags: "
                    .. table.concat(subCfg.tags, ", "))
            else
                LogError("Contained item prefab not found: " .. tostring(subCfg.id))
            end
        else
            local subAmount = subCfg.amount or 1
            for _ = 1, subAmount do
                Entity.Spawner.AddItemToSpawnQueue(subPrefab, ownInventory,
                    subCfg.condition, subCfg.quality,
                    function(innerItem)
                        if innerItem ~= nil then
                            Log("Spawned contained: " .. tostring(subName)
                                .. " into " .. tostring(spawnedItem.Prefab.Identifier.Value))
                            NotifyMagazineLoadout(character)
                        end
                    end,
                    true, false, InvSlotType.None)
            end
        end
    end
end

-- Spawn a single item config for a character.
-- hookCfg provides default equip/forceEquip values.
-- If itemCfg.bundle is set, iterates the bundle and spawns each sub-item
-- (each sub-item is a full item config, sharing the hookCfg defaults).
local function SpawnItemForCharacter(character, itemCfg, hookCfg)
    -- Bundle: a single prize that yields multiple items.
    if itemCfg.bundle ~= nil then
        for _, subItemCfg in ipairs(itemCfg.bundle) do
            SpawnItemForCharacter(character, subItemCfg, hookCfg)
        end
        return
    end

    local prefab, itemName = ResolvePrefab(itemCfg)
    if prefab == nil then
        if itemCfg.tags ~= nil then
            LogError("Item prefab not found for tags: "
                .. table.concat(itemCfg.tags, ", "))
        else
            LogError("Item prefab not found: " .. tostring(itemCfg.id))
        end
        return
    end

    local amount = itemCfg.amount or 1
    local equip = itemCfg.equip
    if equip == nil then equip = hookCfg.equip end
    local forceEquip = itemCfg.forceEquip
    if forceEquip == nil then forceEquip = hookCfg.forceEquip end
    local condition = itemCfg.condition
    if condition == nil then condition = hookCfg.condition end
    local quality = itemCfg.quality
    if quality == nil then quality = hookCfg.quality end
    local inventory = character.Inventory

    if inventory == nil then
        LogError("Character inventory is nil for: " .. tostring(character.Name))
        return
    end

    -- containIn: spawn inside another item's OwnInventory
    if itemCfg.containIn ~= nil then
        local containerItem = inventory.FindItemByIdentifier(itemCfg.containIn, true)
        if containerItem == nil then
            LogError("Container not found: " .. tostring(itemCfg.containIn)
                .. ", falling back to character inventory for: " .. tostring(itemName))
            for _ = 1, amount do
                Entity.Spawner.AddItemToSpawnQueue(prefab, inventory,
                    condition, quality,
                    function(spawnedItem)
                        if spawnedItem ~= nil then
                            Log("Spawned (fallback): " .. tostring(itemName))
                            NotifyMagazineLoadout(character)
                        end
                    end,
                    true, false, InvSlotType.None)
            end
            return
        end

        if containerItem.OwnInventory == nil then
            LogError("Container has no OwnInventory: " .. tostring(itemCfg.containIn))
            return
        end

        for _ = 1, amount do
            Entity.Spawner.AddItemToSpawnQueue(prefab, containerItem.OwnInventory,
                condition, quality,
                function(spawnedItem)
                    if spawnedItem ~= nil then
                        Log("Spawned: " .. tostring(itemName)
                            .. " into " .. tostring(itemCfg.containIn))
                        NotifyMagazineLoadout(character)
                    end
                end,
                true, false, InvSlotType.None)
        end
        return
    end

    for _ = 1, amount do
        if equip then
            -- Equip path: spawn at position, then manually equip via slot index.
            Entity.Spawner.AddItemToSpawnQueue(prefab, character.WorldPosition,
                condition, quality,
                function(spawnedItem)
                    if spawnedItem == nil then return end
                    if character.Removed or character.IsDead then
                        Entity.Spawner.AddItemToRemoveQueue(spawnedItem)
                        return
                    end

                    if not TryEquipToSlot(character, inventory, spawnedItem, forceEquip) then
                        if not TryPlaceInAnySlot(character, inventory, spawnedItem) then
                            LogError("Could not place item: " .. tostring(itemName))
                        end
                    end

                    SpawnContainedItems(spawnedItem, itemCfg.contains, character)
                    NotifyMagazineLoadout(character)
                end)
        else
            -- Inventory path: spawn directly into inventory.
            Entity.Spawner.AddItemToSpawnQueue(prefab, inventory,
                condition, quality,
                function(spawnedItem)
                    if spawnedItem ~= nil then
                        Log("Spawned: " .. tostring(itemName) .. " (inventory)")
                        SpawnContainedItems(spawnedItem, itemCfg.contains, character)
                        NotifyMagazineLoadout(character)
                    end
                end,
                true, false, InvSlotType.None)
        end
    end
end

-- ==================== Hook Registration ====================

-- Note: Do NOT use the SERVER compile-time constant here.
-- On the client build (single-player, hosting), SERVER is always false.
-- EntitySpawner.AddItemToSpawnQueue already checks GameMain.NetworkMember.IsClient
-- internally and returns early on remote clients, preventing item duplication.

for _, hookCfg in ipairs(CONFIG.hooks) do
    Hook.Add(hookCfg.hookName, MOD_NAME .. ".OnTrigger." .. hookCfg.hookName,
        function(effect, deltaTime, entity, targets, worldPosition, element)
            local character = GetCharacterFromEntity(entity)
            if character == nil then
                Log("[" .. hookCfg.hookName .. "] Could not resolve character from entity, skipping.")
                return
            end
            if character.Removed or character.IsDead then return end
            if character.Inventory == nil then return end

            for _ = 1, hookCfg.amount do
                local selected = SelectWeightedItem(hookCfg)
                if selected == nil then
                    LogError("[" .. hookCfg.hookName .. "] No item selected from pool (check weight config).")
                    return
                end

                local prizeDesc = selected.id
                if selected.tags ~= nil then
                    prizeDesc = "tags[" .. table.concat(selected.tags, ",") .. "]"
                elseif prizeDesc == nil then
                    prizeDesc = "bundle (" .. #(selected.bundle or {}) .. " items)"
                end
                Log("[" .. hookCfg.hookName .. "] Blind box rolled: " .. prizeDesc
                    .. " (weight " .. tostring(selected.weight) .. ")")
                SpawnItemForCharacter(character, selected, hookCfg)
            end
        end)
end

-- ==================== Load Log ====================

local hookNames = {}
for _, hookCfg in ipairs(CONFIG.hooks) do
    hookNames[#hookNames + 1] = hookCfg.hookName
end

Log("Loaded. Hooks: " .. table.concat(hookNames, ", ")
    .. ", hook count: " .. #CONFIG.hooks)
