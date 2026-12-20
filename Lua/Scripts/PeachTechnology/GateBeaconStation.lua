-- Moved to C#: SharedProject/SharedSource/GateBeaconStation/ (GateBeaconStationPatch).
-- Kept as a fallback reference; do not execute twice.
do return end

-- =====================================================================
-- 信标站按选中门控 (Gate Beacon Station) - 桃子科技
--
-- 功能:
--   DDA 受管任务 (BeaconMission + beaconTags / SalvageMission + wreckTags)
--   只有在玩家已选中时, 才允许其强制目标连接生成信标站/指定残骸;
--   取消选中后恢复该连接的原始状态 (快照恢复, 原版随机信标/残骸不受影响)。
--
--   修复原版机制缺陷: 信标任务 AdjustLevelData 在任务解锁(实例化)时就
--   强写连接 LevelData, 与"选中"完全无关; 而 Location.DeselectMission
--   (Location.cs L952) 只移除选中状态不回滚 LevelData:
--   BeaconMission.AdjustLevelData (BeaconMission.cs L187-205) 写
--   HasBeaconStation=true 并按 beaconTags 选定 ForceBeaconStation;
--   SalvageMission 在当前版本未重写 AdjustLevelData, 残骸强制改由
--   关卡生成时的 GetSpecificWreck (SalvageMission.cs L771) 完成,
--   因此其补丁统一挂在基类 Mission.AdjustLevelData 上。
--
-- 触发机制:
--   1. Hook.Patch 分别挂 Barotrauma.BeaconMission 与 Barotrauma.Mission
--      的 AdjustLevelData 的 Before 阶段 (即 Harmony Prefix, LuaCs 的
--      HookMethodType 枚举只有 Before/After; 解锁 MissionAction/
--      UnlockMission、存档加载 InstantiateLoadedMissions、关卡随机生成
--      LevelData.CreateRandom 三条路径的唯一收口点):
--      未选中的受管任务直接跳过原版写入。
--   2. 再挂 Barotrauma.Location 的 SelectMission / DeselectMission /
--      SetSelectedMissionIndices 的 After 阶段做地点级对账:
--      选中 -> 调原版 AdjustLevelData 重新强制;
--      取消 -> 恢复施加强制前快照的原始信标状态。
--
-- 快照语义:
--   任务首次真正施加强制前, 记录目标连接 LevelData 的 HasBeaconStation
--   与 ForceBeaconStation/ForceWreck; 取消选中时原样恢复, 该连接上原版
--   随机信标 (BeaconStationChance 机制) 与随机残骸保留。
--
-- 实现约束 (重要):
--   1. 全程不使用 CLR 对象身份比较 (==) 与以 CLR 对象为键的表:
--      MoonSharp 对 userdata 的引用等价判定不可靠, 曾导致选中判定失效
--      (强制被前缀自身跳过)。所有状态键均为字符串:
--      任务状态键 = "预制体identifier@连接LevelData.Seed"
--      地点键     = "NameIdentifier|MapPosition.X|MapPosition.Y"
--      (与原版 Location.cs L273 用 NameIdentifier+索引构造关卡种子同源)
--   2. 选中判定按预制体 identifier 匹配: 原版 HasDuplicateMission
--      (Location.cs L1494/L1547) 保证同地点同预制体任务唯一。
--   3. 不从 ptable 读方法参数: 部分 LuaCs 版本的 ParameterTable 不支持
--      点语法访问字典参数 (抛 cannot access field)。AdjustLevelData 的
--      levelData 由本地推导 (与原版 InstantiateMission L1832 /
--      InstantiateLoadedMissions L1893 取法一致)。
--   4. 不对 CLR 数组直接下标索引 (实测 Mission.Locations[0] 取到 nil,
--      数组下标行为与 List 不同), 起止地点经 for-in 枚举为 Lua 表后按
--      1 起始下标取用, 枚举顺序即数组存储顺序 [起点, 目的地]。
--
-- 多人同步:
--   双端执行 (服务器 + 单人 + 多人客户端), 逻辑完全本地确定, 无网络调用。
--   双端对称是硬性要求: 客户端加载战役存档时同样执行
--   InstantiateLoadedMissions -> AdjustLevelData (Location.cs L1896),
--   客户端若不门控, 开局时 AddExtraMissions (CampaignMode.cs L540) 会
--   自动补原版支线信标任务 (identifier=beacon), 与服务端任务数不一致,
--   触发 Mission equality check 踢人。
--   本脚本不调用 IncrementLastUpdateIdForFlag: 用户驱动的选改由原版
--   OnMissionsSelected (Map.cs L1338) 广播; 开局过渡窗口内脚本的
--   对账对受管任务是空操作, 与原版时序一致。
--
-- 配置:
--   修改下方 WatchedMissions 即可, 追加带 beaconTags (BeaconMission) 或
--   wreckTags (SalvageMission) 的任务 identifier;
--   未列入的任务 (原版/其他内容包) 行为不变。
-- =====================================================================

local MOD_ID = "GateBeaconStation"
-- 调试开关: 当前处于排障阶段, 默认开启, 修复确认后改回 false
local DEBUG = false

-- ==================== 配置 ====================
-- WatchedMissions: 受管任务, 两种类型同构支持:
--   BeaconMission  + beaconTags -> AdjustLevelData 写 HasBeaconStation/ForceBeaconStation
--   SalvageMission + wreckTags  -> AdjustLevelData 写 ForceWreck
-- 均为"解锁即强制、取消不回滚"的同源缺陷, 门控语义一致
local WatchedMissions = {
    "deep_beacon_fight_pirate_normal",
    "deep_beacon_fight_pirate_hard",
    "deep_meet_on_the_battleground_separatists",
}

-- 受管任务索引: 小写 identifier -> true (与游戏 Identifier 不区分大小写语义一致)
local WatchIndex = {}
for _, missionId in ipairs(WatchedMissions) do
    if missionId ~= nil then
        WatchIndex[string.lower(missionId)] = true
    end
end

-- ==================== 状态 ====================
-- 键均为字符串 (见"实现约束"), 无需弱表
-- snapshots: "id@seed" -> { has = bool, force = SubmarineInfo 或 nil }
-- forced:    "id@seed" -> true (已对该任务施加强制)
local snapshots = {}
local forced = {}

-- ==================== 工具 ====================

local DebugLog = AfflictionHelper.CreateDebugLogger(MOD_ID, function() return DEBUG end)

-- 取任务预制体 identifier 字符串 (小写)
local GetMissionIdentifier = AfflictionHelper.GetMissionIdentifier

local function IsWatched(mission)
    local id = GetMissionIdentifier(mission)
    return id ~= nil and WatchIndex[id] == true
end

-- 地点稳定键: NameIdentifier + 地图坐标 (身份无关, 见"实现约束")
local function GetLocationKey(location)
    if location == nil then
        return nil
    end
    local nameId = location.NameIdentifier
    local name = nameId ~= nil and nameId.Value or "?"
    local pos = location.MapPosition
    if pos == nil then
        return name
    end
    return name .. "|" .. tostring(pos.X) .. "|" .. tostring(pos.Y)
end

-- 任务状态键: 预制体 identifier + 目标连接关卡种子 (身份无关)
local function GetStateKey(mission, levelData)
    local id = GetMissionIdentifier(mission) or "?"
    local seed = "?"
    if levelData ~= nil and levelData.Seed ~= nil then
        seed = tostring(levelData.Seed)
    end
    return id .. "@" .. seed
end

-- 取任务起止地点列表 (Lua 表)
-- 注意: 不得对 Mission.Locations (CLR 数组) 直接下标索引, 本环境数组下标
-- 行为不可靠 (实测 Locations[0] 取到 nil); for-in 枚举顺序为数组存储顺序,
-- 即 [起点, 目的地], 与原版 Mission.Locations 语义一致
local function GetMissionLocationList(mission)
    local locs = {}
    if mission == nil or mission.Locations == nil then
        return locs
    end
    for loc in mission.Locations do
        locs[#locs + 1] = loc
    end
    return locs
end

-- 任务对应连接的 LevelData (身份无关匹配)
-- 取法与原版一致 (Location.cs InstantiateMission L1832-1838 /
-- InstantiateLoadedMissions L1893): 起止地点相同取地点自身 LevelData,
-- 否则取两点之间连接的 LevelData
local function GetLevelData(location, mission)
    local locs = GetMissionLocationList(mission)
    local dest = locs[2]
    if dest == nil then
        return location.LevelData
    end
    local destKey = GetLocationKey(dest)
    if destKey == nil or GetLocationKey(location) == destKey then
        return location.LevelData
    end
    for connection in location.Connections do
        local other = connection.OtherLocation(location)
        if other ~= nil and GetLocationKey(other) == destKey then
            return connection.LevelData
        end
    end
    return nil
end

-- 任务是否已选中或激活中 (身份无关, 按预制体 identifier 匹配)
-- 同地点同预制体任务唯一 (原版 HasDuplicateMission 保证), 见"实现约束"
-- 覆盖存档加载 (Location.cs InstantiateLoadedMissions L1891-1896: 先加入
-- SelectedMissions 再调用 AdjustLevelData) 与关卡随机生成 (LevelData.cs
-- CreateRandom L326-332: 仅对 GameMode.Missions 中的激活任务调用)
local function IsSelectedOrActive(mission)
    local missionId = GetMissionIdentifier(mission)
    if missionId == nil then
        return false
    end

    local locs = GetMissionLocationList(mission)
    local origin = locs[1]
    if origin ~= nil then
        for selected in origin.SelectedMissions do
            if GetMissionIdentifier(selected) == missionId then
                return true
            end
        end
    end

    local session = Game.GameSession
    local campaign = session ~= nil and session.Campaign or nil
    if campaign ~= nil then
        for active in campaign.Missions do
            if GetMissionIdentifier(active) == missionId then
                return true
            end
        end
    end

    return false
end

-- 记录强制前快照 (仅在首次强制前捕获, 保留原版随机信标/残骸状态)
-- 三字段全量记录: BeaconMission 只改 HasBeaconStation/ForceBeaconStation,
-- SalvageMission 只改 ForceWreck, 各自恢复时其余字段为无操作
local function TakeSnapshot(stateKey, levelData)
    if snapshots[stateKey] == nil then
        snapshots[stateKey] = {
            has = levelData.HasBeaconStation,
            beacon = levelData.ForceBeaconStation,
            wreck = levelData.ForceWreck,
        }
        DebugLog(string.format(
            "snapshot taken for %s (has=%s beacon=%s wreck=%s)",
            stateKey,
            tostring(levelData.HasBeaconStation),
            tostring(levelData.ForceBeaconStation ~= nil),
            tostring(levelData.ForceWreck ~= nil)))
    end
end

-- ==================== 核心逻辑 ====================

-- AdjustLevelData 收口: 未选中的受管任务跳过原版写入
-- BeaconMission.cs L187: HasBeaconStation=true + 按 beaconTags 选定信标
-- SalvageMission.cs L771: 按 wreckTags 写 ForceWreck
local function OnAdjustLevelData(instance, ptable)
    if not IsWatched(instance) then
        return -- 非受管任务 (原版/其他内容包) 不干预
    end

    local missionId = GetMissionIdentifier(instance) or "?"
    local locs = GetMissionLocationList(instance)
    local origin = locs[1]
    local selectedList = {}
    if origin ~= nil then
        for selected in origin.SelectedMissions do
            selectedList[#selectedList + 1] = GetMissionIdentifier(selected) or "?"
        end
    end

    local isSelectedOrActive = IsSelectedOrActive(instance)
    DebugLog(string.format(
        "AdjustLevelData mission=%s origin=%s originSelected=[%s] selectedOrActive=%s",
        missionId,
        GetLocationKey(origin) or "nil",
        table.concat(selectedList, ","),
        tostring(isSelectedOrActive)))

    if not isSelectedOrActive then
        ptable.PreventExecution = true
        DebugLog("skip AdjustLevelData for unselected mission " .. missionId)
        return
    end

    local levelData = GetLevelData(origin, instance)
    local stateKey = GetStateKey(instance, levelData)
    if levelData ~= nil then
        TakeSnapshot(stateKey, levelData)
        DebugLog(string.format(
            "AdjustLevelData levelData found seed=%s has=%s beacon=%s wreck=%s",
            tostring(levelData.Seed),
            tostring(levelData.HasBeaconStation),
            tostring(levelData.ForceBeaconStation ~= nil),
            tostring(levelData.ForceWreck ~= nil)))
    else
        DebugLog("AdjustLevelData levelData NOT FOUND (derived=nil)")
    end
    forced[stateKey] = true
    DebugLog("allow AdjustLevelData for selected mission " .. missionId)
end

-- 对单个受管任务按选中状态对账 (幂等), 返回是否有实际变更
local function ApplyMissionState(location, mission, isSelected)
    local levelData = GetLevelData(location, mission)
    if levelData == nil then
        DebugLog("ApplyMissionState " ..
            (GetMissionIdentifier(mission) or "?") ..
            " levelData NOT FOUND, skip")
        return false
    end

    local stateKey = GetStateKey(mission, levelData)

    if isSelected then
        -- 已选中: 确保信标/残骸强制已施加 (幂等)
        TakeSnapshot(stateKey, levelData)
        if not forced[stateKey] then
            mission.AdjustLevelData(levelData)
            forced[stateKey] = true
            DebugLog(string.format(
                "forced level data for selected mission %s (has=%s wreck=%s)",
                stateKey,
                tostring(levelData.HasBeaconStation),
                tostring(levelData.ForceWreck ~= nil)))
            return true
        end
        DebugLog("ApplyMissionState " .. stateKey .. " already forced")
    elseif forced[stateKey] then
        -- 已取消: 恢复强制前快照的原始信标/残骸状态
        local snap = snapshots[stateKey]
        if snap ~= nil then
            levelData.HasBeaconStation = snap.has
            levelData.ForceBeaconStation = snap.beacon
            levelData.ForceWreck = snap.wreck
            forced[stateKey] = nil
            DebugLog(string.format(
                "restored level data for deselected mission %s (has=%s wreck=%s)",
                stateKey,
                tostring(snap.has),
                tostring(snap.wreck ~= nil)))
            return true
        end
    end

    return false
end

-- 地点级对账: 让该地点全部受管任务的信标强制状态与已选状态保持一致
-- 选中判定按预制体 identifier 匹配 (同地点同预制体唯一, 见"实现约束")
local function Reconcile(location)
    if location == nil then
        return
    end

    -- 快照已选任务的 identifier 集合, 避免逐任务重复枚举 SelectedMissions
    local selectedIds = {}
    local selectedCount = 0
    for mission in location.SelectedMissions do
        local id = GetMissionIdentifier(mission)
        if id ~= nil then
            selectedIds[id] = true
            selectedCount = selectedCount + 1
        end
    end

    DebugLog(string.format(
        "reconcile location=%s selectedCount=%d",
        GetLocationKey(location) or "?",
        selectedCount))

    for mission in location.AvailableMissions do
        if IsWatched(mission) then
            local id = GetMissionIdentifier(mission)
            DebugLog(string.format(
                "reconcile watched mission=%s isSelected=%s",
                id or "?",
                tostring(selectedIds[id] == true)))
            ApplyMissionState(location, mission, selectedIds[id] == true)
        end
    end
end

-- ==================== 钩子注册 ====================

-- 三个入口统一做地点级对账 (幂等, 仅遍历受管任务)。
-- 对账本身无网络副作用 (不触发增量广播), 开局期的自动选/取消为空操作。

-- 覆盖: UI 勾选 (CampaignUI.cs L463) / 原版自动选 (CampaignMode.cs L514, L648)
Hook.Patch("Barotrauma.Location", "SelectMission",
    function(instance, ptable)
        Reconcile(instance)
    end,
    Hook.HookMethodType.After)

-- 覆盖: UI 取消 (CampaignUI.cs L467) / Map 内部目的地不符取消 (Map.cs L1334) /
--       任务冲突自动取消 (AvoidMissionConflicts) / 离开哨站自动取消
--       (CampaignMode.cs L526, L1549)
Hook.Patch("Barotrauma.Location", "DeselectMission",
    function(instance, ptable)
        Reconcile(instance)
    end,
    Hook.HookMethodType.After)

-- 覆盖: 多人整表替换 (客户端请求 -> Map.SelectMission ->
--       SetSelectedMissionIndices, Map.cs L1324) 与客户端地图状态重放
--       (MultiPlayerCampaign.cs ClientRead L646), 任务可能被整表移除
Hook.Patch("Barotrauma.Location", "SetSelectedMissionIndices",
    function(instance, ptable)
        Reconcile(instance)
    end,
    Hook.HookMethodType.After)

-- 受管任务写入收口 (解锁/存档加载/关卡随机生成三条路径), 两个任务类型共用
-- 同一前缀处理函数 OnAdjustLevelData:
--   BeaconMission.AdjustLevelData (BeaconMission.cs L187, 写 HasBeaconStation/ForceBeaconStation)
--   Mission.AdjustLevelData       (Mission.cs L1297, 当前版本 SalvageMission 未重写;
--                                  残骸强制在关卡生成时经 SalvageMission.GetSpecificWreck 完成)
-- LuaCs 的 HookMethodType 只有 Before/After (ILuaCsHook.cs L21),
-- Before 即 Harmony Prefix, 支持 ptable.PreventExecution 跳过原方法。
-- 必须传显式参数类型: 两个类的 AdjustLevelData 均是对基类
-- Mission.AdjustLevelData 的重写, GetMethods 按名匹配会同时返回基类
-- 方法与重写 (同名同参数量) -> AmbiguousMatchException, 补丁注册失败,
-- 脚本在此中断导致门控完全不生效 (LuaPatcherService.cs L366/L384)
Hook.Patch("GateBeaconStation.BeaconMission.AdjustLevelData",
    "Barotrauma.BeaconMission", "AdjustLevelData",
    { "Barotrauma.LevelData" },
    function(instance, ptable)
        OnAdjustLevelData(instance, ptable)
    end,
    Hook.HookMethodType.Before)

-- 当前版本 SalvageMission 没有重写 AdjustLevelData (只有 GetSpecificWreck):
-- 经 Barotrauma.SalvageMission 反射得到的是 ReflectedType=SalvageMission、
-- DeclaringType=Mission 的继承方法, Harmony 的 IsDeclaredMember 检查会抛
-- "You can only patch implemented methods/constructors", 因此直接补丁声明类 Mission。
Hook.Patch("GateBeaconStation.Mission.AdjustLevelData",
    "Barotrauma.Mission", "AdjustLevelData",
    { "Barotrauma.LevelData" },
    function(instance, ptable)
        OnAdjustLevelData(instance, ptable)
    end,
    Hook.HookMethodType.Before)

-- 加载确认 (不受 DEBUG 门控, 用于确认双端脚本与补丁均已注册)
print(string.format(
    "[%s] loaded (debug=%s), hooks: Location.SelectMission/DeselectMission/" ..
    "SetSelectedMissionIndices After + BeaconMission/Mission.AdjustLevelData Before",
    MOD_ID, tostring(DEBUG)))
