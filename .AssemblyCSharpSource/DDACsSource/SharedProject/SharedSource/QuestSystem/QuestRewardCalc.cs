using System.Collections.Immutable;
using System.Reflection;
using Barotrauma.Abilities;

namespace DeepDivingArmory.Quests;

/// <summary>
/// 计算委托系统的马克与阵营声望奖励，复用原版船员天赋加成：
/// - 马克：AbilityEffectType.OnGainMissionMoney + StatTypes.MissionMoneyGainMultiplier；
/// - 声望：AbilityEffectType.OnCrewGainMissionReputation（仅正数） + Reputation.GetReputationChangeMultiplier（含 StatTypes.ReputationGain/LossMultiplier）；
/// - 在 QuestRewardScope 作用域内拦截 internal 的 AbilityConditionMission.MatchesConditionSpecific，
///   使清除 Missions.xml 的 &lt;Reputation&gt; 后，isaffiliated / missiontype 等天赋条件仍能按委托数据准确生效。
/// </summary>
internal static class QuestRewardCalc
{
    private readonly record struct RewardScope(Identifier MissionType, bool HasPositiveAffiliation);

    private static RewardScope? activeScope;

    private static readonly ConstructorInfo? MoneyObjCtor;
    private static readonly PropertyInfo? MoneyValueProp;
    private static readonly ConstructorInfo? RepObjCtor;
    private static readonly PropertyInfo? RepValueProp;
    private static readonly FieldInfo? CondMissionTypeField;
    private static readonly FieldInfo? CondIsAffiliatedField;

    static QuestRewardCalc()
    {
        var asm = typeof(Mission).Assembly;
        var moneyType = asm.GetType("Barotrauma.AbilityMissionMoneyGainMultiplier");
        if (moneyType != null)
        {
            MoneyObjCtor = moneyType.GetConstructor([typeof(Mission), typeof(float)]);
            MoneyValueProp = moneyType.GetProperty("Value");
        }
        var repType = asm.GetType("Barotrauma.AbilityMissionReputationGainMultiplier");
        if (repType != null)
        {
            RepObjCtor = repType.GetConstructor([typeof(Mission), typeof(float), typeof(Character)]);
            RepValueProp = repType.GetProperty("Value");
        }
        var condType = asm.GetType("Barotrauma.Abilities.AbilityConditionMission");
        if (condType != null)
        {
            CondMissionTypeField = AccessTools.Field(condType, "missionType");
            CondIsAffiliatedField = AccessTools.Field(condType, "isAffiliated");
        }
    }

    internal static void ClearScope() => activeScope = null;

    internal static Faction? ResolveFaction(CampaignMode campaign, string factionId)
    {
        var id = factionId.ToIdentifier();
        if (campaign.GetMatchingFaction(id) is { } matched) { return matched; }
        if (id == "location")
        {
            return campaign.Map?.SelectedLocation?.Faction;
        }
        return null;
    }

    internal static Faction? ResolveOpposingFaction(CampaignMode campaign, Faction? faction)
    {
        if (faction?.Prefab is { OpposingFaction.IsEmpty: false })
        {
            return campaign.GetFaction(faction.Prefab.OpposingFaction);
        }
        return null;
    }

    private static Identifier GetMissionType(Quest q)
    {
        foreach (var o in q.Objectives)
        {
            if (o.Type != ObjectiveType.CompleteMission) { continue; }
            foreach (string targetId in QuestRules.SplitMissionTargets(o.Target))
            {
                if (MissionPrefab.Prefabs.TryGet(targetId.ToIdentifier(), out var prefab) && prefab != null)
                {
                    return prefab.Type;
                }
            }
        }
        return Identifier.Empty;
    }

    private static bool CheckPositiveAffiliation(CampaignMode campaign, Quest q)
    {
        foreach (var (id, amount) in q.Rewards.Reputation)
        {
            if (amount <= 0) { continue; }
            if (ResolveFaction(campaign, id) is { } faction &&
                Faction.GetPlayerAffiliationStatus(faction) is FactionAffiliation.Positive)
            {
                return true;
            }
        }
        return false;
    }

    internal static int CalculateMarks(CampaignMode campaign, Quest q, bool triggerTalents)
    {
        if (q.Rewards.Marks <= 0) { return 0; }
        var crew = GameSession.GetSessionCrewCharacters(CharacterType.Both);
        float multiplier = 1f;
        if (crew != null && crew.Count > 0)
        {
            var prev = activeScope;
            activeScope = new RewardScope(GetMissionType(q), CheckPositiveAffiliation(campaign, q));
            try
            {
                if (MoneyObjCtor != null && MoneyValueProp != null &&
                    MoneyObjCtor.Invoke([null, 1f]) is AbilityObject moneyObj)
                {
                    if (triggerTalents)
                    {
                        CharacterTalent.CheckTalentsForCrew(crew, AbilityEffectType.OnGainMissionMoney, moneyObj);
                    }
                    else
                    {
                        foreach (var c in crew)
                        {
                            c.PreviewTalentEffects(AbilityEffectType.OnGainMissionMoney, moneyObj);
                        }
                    }
                    if (MoneyValueProp.GetValue(moneyObj) is float val && float.IsFinite(val))
                    {
                        multiplier = val;
                    }
                }
                foreach (var c in crew)
                {
                    float stat = c.GetStatValue(StatTypes.MissionMoneyGainMultiplier);
                    if (float.IsFinite(stat)) { multiplier += stat; }
                }
            }
            finally
            {
                activeScope = prev;
            }
        }
        if (!float.IsFinite(multiplier) || multiplier < 0f) { multiplier = 1f; }
        float trustBonus = QuestState.TrustMarksBonus(QuestRuntime.State.Trust.GetValueOrDefault(q.Npc));
        multiplier *= 1f + trustBonus;
        return Math.Max(0, (int)(q.Rewards.Marks * multiplier));
    }

    /// <summary>
    /// 计算委托正声望在应用 OnCrewGainMissionReputation 天赋后的数值（不含 Reputation.AddReputation 内部的 ReputationGainMultiplier）。
    /// </summary>
    internal static float CalculateReputationBeforeStat(CampaignMode campaign, Quest q, int amount, bool triggerTalents)
    {
        if (amount <= 0) { return amount; }
        var crew = GameSession.GetSessionCrewCharacters(CharacterType.Both);
        float multiplier = 1f;
        if (crew != null && crew.Count > 0 && RepObjCtor != null && RepValueProp != null)
        {
            var prev = activeScope;
            activeScope = new RewardScope(GetMissionType(q), CheckPositiveAffiliation(campaign, q));
            try
            {
                if (RepObjCtor.Invoke([null, 1f, null]) is AbilityObject repObj)
                {
                    foreach (var c in crew)
                    {
                        if (triggerTalents)
                        {
                            c.CheckTalents(AbilityEffectType.OnCrewGainMissionReputation, repObj);
                        }
                        else
                        {
                            c.PreviewTalentEffects(AbilityEffectType.OnCrewGainMissionReputation, repObj);
                        }
                    }
                    if (RepValueProp.GetValue(repObj) is float val && float.IsFinite(val))
                    {
                        multiplier = val;
                    }
                }
            }
            finally
            {
                activeScope = prev;
            }
        }
        if (!float.IsFinite(multiplier) || multiplier < 0f) { multiplier = 1f; }
        return amount * multiplier;
    }

    /// <summary>
    /// 仅供 UI 预览：返回叠加了 OnCrewGainMissionReputation 与 ReputationGain/LossMultiplier 后的预计声望变化。
    /// </summary>
    internal static float PreviewReputationTotal(CampaignMode campaign, Quest q, Faction? faction, int amount)
    {
        if (amount == 0) { return 0f; }
        float beforeStat = CalculateReputationBeforeStat(campaign, q, amount, triggerTalents: false);
        float statMult = faction?.Reputation?.GetReputationChangeMultiplier(beforeStat) ?? 1f;
        return float.IsFinite(statMult) ? beforeStat * statMult : beforeStat;
    }

    internal static bool TryMatchCondition(object instance, ref bool result)
    {
        if (activeScope is not { } scope) { return true; }
        if (CondMissionTypeField == null || CondIsAffiliatedField == null) { return true; }

        bool isAffiliated = CondIsAffiliatedField.GetValue(instance) is true;
        if (isAffiliated && !scope.HasPositiveAffiliation)
        {
            result = false;
            return false;
        }
        bool typeMatch = true;
        if (CondMissionTypeField.GetValue(instance) is ImmutableHashSet<Identifier> types && !types.IsEmpty)
        {
            typeMatch = !scope.MissionType.IsEmpty && types.Contains(scope.MissionType);
        }
        result = typeMatch;
        return false;
    }
}

[HarmonyPatch]
internal static class QuestAbilityConditionMissionPatch
{
    private static bool Prepare() => AccessTools.TypeByName("Barotrauma.Abilities.AbilityConditionMission") != null;

    private static MethodBase? TargetMethod()
    {
        var type = AccessTools.TypeByName("Barotrauma.Abilities.AbilityConditionMission");
        return type != null ? AccessTools.DeclaredMethod(type, "MatchesConditionSpecific") : null;
    }

    private static bool Prefix(object __instance, ref bool __result)
        => QuestRewardCalc.TryMatchCondition(__instance, ref __result);
}
