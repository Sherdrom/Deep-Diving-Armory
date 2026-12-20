-- 已由 C# 插件接管：SharedProject/SharedSource/AfflictionRestriction/（deep_onlyaffectcharacter / deep_onlyaffectlimbs）。
-- 保留此文件用于回退参考，禁止重复执行。
do return end

local DEADLY_AFFLICTIONS = {
	deep_headshot_deadly = true,
	deep_headshot_deadly_irresistible = true,
}

Hook.Patch("Barotrauma.CharacterHealth", "AddLimbAffliction",
{
	"Barotrauma.Limb",
	"Barotrauma.Affliction",
	"System.Boolean",
	"System.Boolean"
},
function(instance, p)
	local prefab = p["newAffliction"].Prefab
	local identifier = prefab and prefab.Identifier.Value
	if not identifier or not DEADLY_AFFLICTIONS[identifier] then
		return
	end

	local character = instance.Character
	if not character.IsHuman then
		p.PreventExecution = true
		return
	end

	local limb = p["limb"]
	if limb == nil or limb.type ~= LimbType.Head then
		p.PreventExecution = true
		return
	end
end, Hook.HookMethodType.Before)