-- Retired: deep_talent_all is no longer granted (GiveTalentsPatch is no longer installed) and has no
-- active abilities; weapon effects that used to check it now use the team1 DeepEquipEffects condition.
-- Kept as a historical reference only; do not execute.
do return end

if not SERVER and Game.IsMultiplayer then return end

local TALENT_ID = "deep_talent_all"
local talentPrefab

-- 装备后发放天赋的来源包: 主模组与支持包。
-- 支持包武器(如 machinegun_tun 系列机枪)与主模组共用 deep_talent_all 通用天赋
-- 的效果配置(如 AdjustStatvalue HeldWeapons 的蹲下减散布), 装备获取路径保持一致。
local SOURCE_PACKAGE_NAMES = {
    ["Deep-Diving-Armory"] = true,
    ["Deep-Diving-Armory-Supporter-Pack"] = true,
}

local function findTalent()
    local prefabs = TalentPrefab.TalentPrefabs
    local prefab = prefabs[TALENT_ID]
    if prefab then return prefab end

    for id, candidate in pairs(prefabs) do
        if tostring(id) == TALENT_ID then return candidate end
    end
end

local function isTalentSourcePackage(item)
    local package = item and item.Prefab and item.Prefab.ContentPackage
    return package ~= nil and SOURCE_PACKAGE_NAMES[tostring(package.Name)] == true
end

local function giveTalent(item, character)
    if not character or character.Removed or character.TeamID ~= CharacterTeamType.Team1
        or not isTalentSourcePackage(item)
        or not item.HasTag("weapon")
        or character:HasTalent(TALENT_ID) then return end

    talentPrefab = talentPrefab or findTalent()
    if talentPrefab then character:GiveTalent(talentPrefab) end
end

Hook.Patch(
    "GiveTalents.Equip",
    "Barotrauma.Item",
    "Equip",
    { "Barotrauma.Character", "System.Boolean" },
    function(item, ptable) giveTalent(item, ptable["character"]) end,
    Hook.HookMethodType.After
)
