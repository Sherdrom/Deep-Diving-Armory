-- ============================================================
-- ControlHookHub.lua  Character.Control 系 patch 合并调度器
-- ============================================================
-- 背景：多个脚本各自 Hook.Patch Character.Control /
-- Character.ControlLocalPlayer（均为每帧调用路径）。LuaCs 每个 patch
-- 是一次独立的 Lua 互操作，9 个脚本即每帧 9 次跨语言调用，全部计入
-- F3 面板 Update:Character 分区。
--
-- 方案：本文件只挂 1 个 Control patch + 1 个 ControlLocalPlayer patch，
-- 各脚本启动时向本 hub 注册回调，patch 内以纯 Lua 循环分发，
-- 每帧互操作从 N 次降为 2 次。
--
-- 语义保持：原 patch 均为 After 类型且互不依赖（各自早退守卫，
-- 无注册顺序要求）；hub 按"先注册先执行"分发，与原先独立 postfix
-- 的注册顺序语义一致。回调不修改 ptable（After 无此需求）。
--
-- 加载顺序：必须在所有注册方之前 dofile（由 Autorun/init.lua 保证）。
-- 多人同步：无网络交互，双端独立生效，与原实现一致。
-- ============================================================

DDAControlHub = DDAControlHub or {}

local controlHandlers = {}
local controlLocalHandlers = {}

-- 注册 Character.Control（After）回调：全角色路径（玩家 + AI）
function DDAControlHub.RegisterControl(fn)
    controlHandlers[#controlHandlers + 1] = fn
end

-- 注册 Character.ControlLocalPlayer（After）回调：仅本地玩家每帧一次
function DDAControlHub.RegisterControlLocalPlayer(fn)
    controlLocalHandlers[#controlLocalHandlers + 1] = fn
end

Hook.Patch(
    "DDAControlHub.Control",
    "Barotrauma.Character", "Control",
    function(instance, ptable)
        for i = 1, #controlHandlers do
            controlHandlers[i](instance, ptable)
        end
    end,
    Hook.HookMethodType.After
)

-- ControlLocalPlayer 仅客户端存在（专用服务器无此方法，patch 会抛错并中断 init.lua）
if CLIENT or not Game.IsMultiplayer then
    Hook.Patch(
        "DDAControlHub.ControlLocalPlayer",
        "Barotrauma.Character", "ControlLocalPlayer",
        function(instance, ptable)
            for i = 1, #controlLocalHandlers do
                controlLocalHandlers[i](instance, ptable)
            end
        end,
        Hook.HookMethodType.After
    )
end
