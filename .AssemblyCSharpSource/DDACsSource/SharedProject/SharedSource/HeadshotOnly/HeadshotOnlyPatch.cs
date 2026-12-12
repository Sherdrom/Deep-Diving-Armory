namespace HeadshotOnly;

/// <summary>
/// 致命爆头「只作用于人类头部」的补丁。
///
/// Lua 原实现（已停用）：
/// <code>
/// Hook.Patch("Barotrauma.CharacterHealth", "AddLimbAffliction",
///     { "Barotrauma.Limb", "Barotrauma.Affliction", "System.Boolean", "System.Boolean" },
///     function(instance, p) ... p.PreventExecution = true ... end, Hook.HookMethodType.Before)
/// </code>
/// 这里用 Harmony Prefix 复刻同一语义：返回 false 等于 Lua 的 PreventExecution。
///
/// 目标是 CharacterHealth 的私有重载
/// <c>AddLimbAffliction(Limb limb, Affliction newAffliction, bool allowStacking, bool recalculateVitality)</c>——
/// 它是「按具体肢体施加 limbspecific Affliction」的唯一入口（ApplyDamage / ApplyAffliction 都会走到它），
/// 而 ApplyAffliction 传入 limb = null 时走的是另一个五参数重载（加到全部肢体），Lua 版也未曾拦截，此处保持一致。
/// </summary>
internal static class HeadshotOnlyPatch
{
    private const string LogPrefix = "[HeadshotOnly] ";

    internal static void Install(Harmony harmony)
    {
        // 私有方法，且同名重载有两个，必须按参数类型精确取：DeclaredMethod 会连 NonPublic 一起找。
        var target = AccessTools.DeclaredMethod(typeof(CharacterHealth), "AddLimbAffliction",
            [typeof(Limb), typeof(Affliction), typeof(bool), typeof(bool)]);
        if (target == null)
        {
            // 游戏改签名时宁可留下显眼的错误日志，也不要静默变成「谁都能秒杀」。
            DebugConsole.ThrowError(LogPrefix +
                "CharacterHealth.AddLimbAffliction(Limb, Affliction, bool, bool) not found - " +
                "fatal headshot restriction is disabled.");
            return;
        }

        harmony.Patch(target, prefix: new HarmonyMethod(typeof(HeadshotOnlyPatch), nameof(OnlyHumanHead)));
        DebugConsole.NewMessage(LogPrefix + "致命爆头只对人类头部生效。");
    }

    /// <summary>
    /// Prefix：返回 false 时跳过原方法（= PreventExecution）。
    /// 参数名必须与目标方法一致，Harmony 按名字绑定；未用到的两个 bool 直接省略。
    /// </summary>
    private static bool OnlyHumanHead(CharacterHealth __instance, Limb? limb, Affliction? newAffliction)
    {
        // Prefab 理论上不会为 null，防御性处理：拿不到标识就当普通 Affliction 放行。
        if (newAffliction?.Prefab is not { } prefab) { return true; }

        string identifier = prefab.Identifier.Value;
        if (!HeadshotOnlyRule.IsDeadlyHeadshot(identifier)) { return true; }

        return HeadshotOnlyRule.Allows(identifier,
            isHuman: __instance.Character?.IsHuman == true,
            isHead: limb?.type == LimbType.Head);
    }
}
