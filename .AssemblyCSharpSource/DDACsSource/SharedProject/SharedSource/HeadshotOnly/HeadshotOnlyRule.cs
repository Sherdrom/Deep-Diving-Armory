namespace HeadshotOnly;

/// <summary>
/// 致命爆头的生效规则（移植自 Lua/Scripts/PeachTechnology/HeadShotOnly.lua）。
///
/// deep_headshot_deadly / deep_headshot_deadly_irresistible 的强度是按人类最大生命值标定的，
/// 因此只允许加在「人类」的「头部」上；其他情况（非人类生物、非头部肢体、没有肢体）一律丢弃，
/// 否则怪物会被一发秒杀、打腿也会触发致命爆头。
///
/// 这里刻意不引用任何游戏类型：规则本身是纯函数，双端共用，也便于脱离游戏做单元测试。
/// </summary>
internal static class HeadshotOnlyRule
{
    internal const string Deadly = "deep_headshot_deadly";
    internal const string DeadlyIrresistible = "deep_headshot_deadly_irresistible";

    /// <summary>是否为受本补丁约束的致命爆头 Affliction。Identifier 语义是大小写不敏感。</summary>
    internal static bool IsDeadlyHeadshot(string? identifier)
        => string.Equals(identifier, Deadly, StringComparison.OrdinalIgnoreCase)
        || string.Equals(identifier, DeadlyIrresistible, StringComparison.OrdinalIgnoreCase);

    /// <summary>
    /// 该次添加是否放行。非致命爆头的 Affliction 永远放行；致命爆头只放行「人类 + 头部」。
    /// </summary>
    internal static bool Allows(string? identifier, bool isHuman, bool isHead)
        => !IsDeadlyHeadshot(identifier) || (isHuman && isHead);
}
