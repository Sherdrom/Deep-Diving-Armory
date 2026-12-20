-- 已由 C# 插件接管：SharedProject/SharedSource/NoCollisionHoldable/（NoCollisionHoldablePatch）。
-- 行为改为按 XML 开关：<Holdable ... deep_nocollisionholdable="true">，未标注的物品保持原版碰撞。
-- 保留此文件用于回退参考，禁止重复执行。
do return end

local DEBUG = false

local function log(...)
	if DEBUG then
		print("[NoCollisionHoldable]", ...)
	end
end

-- IsHuman 反射判定缓存: [userData] = true/false
-- LuaUserData.HasMember 是反射调用，每次碰撞接触执行一次的成本不可忽视；
-- 同一实体的 userData 对象在回合内稳定，首次判定后直接查表。
-- 回合结束清空，防止跨回合实体复用导致陈旧判定。
local isHumanCache = {}

local function IsHumanUserData(userData)
	local cached = isHumanCache[userData]
	if cached ~= nil then
		return cached
	end
	cached = LuaUserData.HasMember(userData, "IsHuman") and true or false
	isHumanCache[userData] = cached
	return cached
end

Hook.Patch(
	"Barotrauma.Items.Components.Holdable",
	"OnPusherCollision",
	{
		"FarseerPhysics.Dynamics.Fixture",
		"FarseerPhysics.Dynamics.Fixture",
		"FarseerPhysics.Dynamics.Contacts.Contact"
	},
	function(instance, ptable)
		local other = ptable["other"]
		if other == nil then
			return
		end

		local userData = other.Body.UserData
		if userData == nil then
			return
		end

		if IsHumanUserData(userData) then
			log("Pusher passes through: " .. userData.Name)
			ptable.PreventExecution = true
			return false
		end

		ptable.PreventExecution = true
		return true
	end,
	Hook.HookMethodType.Before
)

Hook.Add("roundEnd", "NoCollisionHoldable.CacheReset", function()
	for k in pairs(isHumanCache) do
		isHumanCache[k] = nil
	end
end)