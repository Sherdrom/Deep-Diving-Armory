-- 已由 C# 插件接管：SharedProject/SharedSource/Hs3000ExoskeletonLock/（Hs3000ExoskeletonLockPatch + Hs3000ExoskeletonLockRule）。
-- 保留此文件用于回退参考，禁止重复执行。
do return end

-- =====================================================================
-- Hs3000ExoskeletonLock.lua (HS-3000 外骨骼持握限制)
--
-- 功能:
--   仅当角色 OuterClothes 槽位装备 deep_exoskeleton_ast_rivet 时,
--   才允许将 deep_hs3000 装入 LeftHand/RightHand 手部槽位。
--   一旦外骨骼离开角色身上 (脱下/换装/拖到地上/被销毁/被夺走),
--   手上已持握的 deep_hs3000 立即掉落到角色脚下。
--   背包携带与 deep_hs3000 自带的 Bag 穿戴形态不受影响。
--
-- 拦截点 (Hook.Patch):
--   A. Barotrauma.CharacterInventory.CanBePutInSlot(Item, int, bool, bool)  (L360)
--      角色物品栏槽位准入语义总闸, TryPutItem / FindAllowedSlot /
--      TrySwapping(换槽回退) 全部经过它。Before 前缀在
--      "物品为 deep_hs3000 且目标为手部槽位且未穿外骨骼" 时
--      PreventExecution + return false, 覆盖:
--      - 客户端拖拽本地预测 (槽位红色边框高亮拒绝)
--      - 服务器权威校验 (拦截所有客户端含未装脚本者, 随后由
--        corrective network event 自动纠正)
--      - AI 机器人换装路径
--   B. Barotrauma.CharacterInventory.RemoveItem(Item, bool)  (L392)
--      Inventory.PutItem(移槽/脱装必经, Inventory.cs L697) /
--      Item.Remove(销毁必经, Item.cs L5330) / Item.Drop(掉落必经,
--      Item.cs L3942) 都会调用。After 后缀检测到外骨骼离开角色
--      物品栏时, 强制掉落其双手上的 deep_hs3000。
--
-- 多人同步:
--   A 双端注册: 客户端本地即拒 (不产生脏的物品栏状态), 服务器权威
--   拦截并自动纠正未装脚本的客户端; 单机/主机进程 SERVER 与 CLIENT
--   同进程, 注册一次进程级生效。
--   B 注册不限端, 但掉落动作仅 SERVER or not Game.IsMultiplayer 执行:
--   服务器是物品栏权威, 未装脚本的客户端脱装同样会被服务端强制掉落
--   并同步全员, 避免双端双重掉落造成物品栏闪烁/分叉。
--
-- 性能:
--   事件驱动零轮询。两个钩子均为纯函数式判定, 无 per-item 缓存表,
--   免 roundStart 清理与跨巡回状态污染; 判定按开销升序短路:
--   IsHandSlot(两次标志比较) -> Identifier 精确比较 (Identifier.Value
--   内部归一化小写, 无逐帧字符串分配) -> 外骨骼检查。
--   钩内再入安全: hs3000:Drop 触发的 RemoveItem 再次进入钩子时,
--   item 非外骨骼直接返回, 无递归风险。
--
-- 边界说明:
--   ForceToSlot (控制台/事件后台直塞) 不经过 CanBePutInSlot, 不拦截;
--   本模组 NPC 配装不含 deep_hs3000, 该路径无可达实例。
--   支持包未装载时两个 identifier 的实例不存在, 钩子全部走快速放行
--   路径, 零影响。
-- =====================================================================

if not SERVER and not CLIENT then return end

-- ==================== 配置 ====================

local DEBUG_MODE = false

local ITEM_HS3000 = "deep_hs3000"                    -- 手部槽位限制的目标武器
local ITEM_EXO    = "deep_exoskeleton_ast_rivet"     -- 解锁持握的外骨骼 (OuterClothes)

-- ==================== 基础 ====================

local MOD_ID = "Hs3000ExoskeletonLock"

local dbg = AfflictionHelper.CreateVarargDebugLogger(MOD_ID, function() return DEBUG_MODE end)

-- 取物品 prefab 标识符字符串 (统一小写), 不可判时返回 nil
local function GetPrefabIdentValue(item)
    if item == nil or item.Removed then return nil end
    local prefab = item.Prefab
    if prefab == nil or prefab.Identifier == nil then return nil end
    return prefab.Identifier.Value
end

-- 角色是否装备了 rivet 外骨骼 (OuterClothes 槽位)
local function HasRivetExoskeleton(character)
    local inventory = character.Inventory
    if inventory == nil then return false end
    local outer = inventory.GetItemInLimbSlot(InvSlotType.OuterClothes)
    return GetPrefabIdentValue(outer) == ITEM_EXO
end

-- 强制掉落角色双手上的 deep_hs3000 (仅服务端/单机调用)
local function DropHeldHs3000(character)
    if character == nil or character.Removed or character.IsDead then return end

    local inventory = character.Inventory
    if inventory == nil then return end

    for _, handSlot in ipairs({ InvSlotType.RightHand, InvSlotType.LeftHand }) do
        local held = inventory.GetItemInLimbSlot(handSlot)
        if held ~= nil and not held.Removed
            and GetPrefabIdentValue(held) == ITEM_HS3000
            and held.ParentInventory == inventory then
            held.Drop(character)
            dbg("dropped held " .. ITEM_HS3000 .. " from character " .. tostring(character.Name))
        end
    end
end

-- ==================== Hook A: 手部槽位准入拦截 (Before) ====================

-- 命中条件: 物品为 deep_hs3000 且目标槽位为手部槽位且未穿外骨骼
-- PreventExecution = true 并 return false: 跳过原方法并以 Lua 返回值
-- 作为方法返回值 (官方语义, 同 BlockContainerInsertion.lua)
local function CanBePutInSlotPrefix(instance, ptable)
    local slotIndex = ptable["i"]
    if not instance.IsHandSlot(slotIndex) then return end

    local item = ptable["item"]
    if GetPrefabIdentValue(item) ~= ITEM_HS3000 then return end

    local owner = instance.Owner
    if owner ~= nil and not owner.Removed and HasRivetExoskeleton(owner) then
        return
    end

    ptable.PreventExecution = true
    dbg("blocked equip:", tostring(item ~= nil and item.Name or "unknown"),
        "slot=" .. tostring(slotIndex),
        "side=" .. (SERVER and "SERVER" or "CLIENT"))
    return false
end

Hook.Patch("Barotrauma.CharacterInventory", "CanBePutInSlot",
    { "Barotrauma.Item", "System.Int32", "System.Boolean", "System.Boolean" },
    CanBePutInSlotPrefix,
    Hook.HookMethodType.Before)

-- ==================== Hook B: 外骨骼离身强制掉落 (After) ====================

-- 仅当离开物品栏的物品为外骨骼时触发; 掉落动作只在服务端/单机执行
local function RemoveItemPostfix(instance, ptable)
    if GetPrefabIdentValue(ptable["item"]) ~= ITEM_EXO then return end
    if not (SERVER or not Game.IsMultiplayer) then return end

    DropHeldHs3000(instance.Owner)
end

Hook.Patch("Barotrauma.CharacterInventory", "RemoveItem",
    { "Barotrauma.Item", "System.Boolean" },
    RemoveItemPostfix,
    Hook.HookMethodType.After)

print("[" .. MOD_ID .. "] OK! locked=" .. ITEM_HS3000 .. " required=" .. ITEM_EXO)
