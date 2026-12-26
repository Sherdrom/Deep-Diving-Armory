namespace DeepDivingArmory.Quests;

/// <summary>
/// 桥接 NPC 委托系统的 CompleteMission 目标与原版 Campaign Mission 生命周期：
/// - 接取委托 / 抵达新站点 / 手动重派时，在权威端通过 MissionAction.UnlockMission 将对应 Mission 写入当前站点 AvailableMissions（不强选）；
/// - 放弃委托时，仅在无其他进行中委托引用同一 Mission 时取消当前站点勾选；
/// - 监听 Mission.End(TransitionType)（仅权威端）在 mission.Completed == true 时推进对应委托进度。
/// 不缓存任何 Mission / Location / SubmarineInfo 实例，避免 ALC 卸载泄漏。
/// </summary>
internal static class QuestMissionBridge
{
    internal const int StateMissing = 0;
    internal const int StateAvailable = 1;
    internal const int StateSelectedOrActive = 2;
    internal const int StateIncompatible = 3;

    private static bool IsAuthoritative
    {
        get
        {
#if SERVER
            return true;
#else
            return GameMain.IsSingleplayer;
#endif
        }
    }

    private static bool validated;

    internal static void ResetValidation() => validated = false;

    internal static void ValidatePrefabsOnce(QuestRules rules)
    {
        if (validated) { return; }
        validated = true;
        foreach (var q in rules.Quests.Values)
        {
            foreach (var o in q.Objectives)
            {
                if (o.Type != ObjectiveType.CompleteMission) { continue; }
                foreach (string targetId in QuestRules.SplitMissionTargets(o.Target))
                {
                    if (!MissionPrefab.Prefabs.ContainsKey(targetId.ToIdentifier()))
                    {
                        DebugConsole.AddWarning($"[DDA] Quest '{q.Id}' objective '{o.Id}' references unknown mission '{targetId}'.");
                    }
                }
            }
        }
    }

    internal static bool HasLocationSupport(Location location, MissionPrefab prefab)
    {
        // 对齐原版 Location.InstantiateMission(MissionPrefab, out LocationConnection) 规则：
        // - 仅声明 AllowedLocationTypes 且无 AllowedConnectionTypes 时，要求当前站点本身匹配 IsAllowed(loc, loc)；
        // - 其余情况（含均为空的常驻航道任务，如沉船清理/画皮信标/遗迹/海盗信标/武装冲突），只要有相邻航道连接即可派发。
        if (prefab.IsAllowed(location, location)) { return true; }
        if (prefab.AllowedLocationTypes.Count > 0 && prefab.AllowedConnectionTypes.Count == 0)
        {
            return false;
        }
        return location.Connections.Count > 0;
    }

    internal static int ComputeState(CampaignMode campaign, string missionId)
    {
        var id = missionId.ToIdentifier();
        if (!MissionPrefab.Prefabs.TryGet(id, out var prefab) || prefab == null)
        {
            return StateMissing;
        }
        // 已在当前航道执行中的任务视作已选中/进行中。
        foreach (var active in campaign.Missions)
        {
            if (active.Prefab.Identifier == id) { return StateSelectedOrActive; }
        }
        var location = campaign.Map?.CurrentLocation;
        if (location == null) { return StateMissing; }
        foreach (var selected in location.SelectedMissions)
        {
            if (selected.Prefab.Identifier == id) { return StateSelectedOrActive; }
        }
        foreach (var available in location.AvailableMissions)
        {
            if (available.Prefab.Identifier == id) { return StateAvailable; }
        }
        return HasLocationSupport(location, prefab) ? StateMissing : StateIncompatible;
    }

    internal static int PickBestState(int current, int candidate)
    {
        static int Rank(int state) => state switch
        {
            StateSelectedOrActive => 3,
            StateAvailable => 2,
            StateMissing => 1,
            _ => 0
        };
        return Rank(candidate) > Rank(current) ? candidate : current;
    }

    internal static bool RefreshStates(CampaignMode campaign, QuestRules rules, QuestState state)
    {
        var next = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        foreach (var questId in state.Active.Keys)
        {
            if (!rules.Quests.TryGetValue(questId, out var q)) { continue; }
            foreach (var o in q.Objectives)
            {
                if (o.Type != ObjectiveType.CompleteMission) { continue; }
                string[] targets = QuestRules.SplitMissionTargets(o.Target);
                int best = StateIncompatible;
                foreach (string targetId in targets)
                {
                    if (!next.TryGetValue(targetId, out int single))
                    {
                        single = ComputeState(campaign, targetId);
                        next[targetId] = single;
                    }
                    best = PickBestState(best, single);
                }
                if (targets.Length > 1)
                {
                    next[o.Target] = best;
                }
            }
        }
        if (next.Count == state.Missions.Count && next.All(p => state.Missions.GetValueOrDefault(p.Key, -1) == p.Value))
        {
            return false;
        }
        state.Missions.Clear();
        foreach (var pair in next) { state.Missions.Add(pair.Key, pair.Value); }
        return true;
    }

    internal static bool TryDispatchMission(CampaignMode campaign, string missionId)
    {
        if (!IsAuthoritative) { return false; }
        var location = campaign.Map?.CurrentLocation;
        if (location == null) { return false; }
        var id = missionId.ToIdentifier();
        if (!MissionPrefab.Prefabs.TryGet(id, out var prefab) || prefab == null)
        {
            DebugConsole.AddWarning($"[DDA] Cannot dispatch unknown mission '{missionId}'.");
            return false;
        }
        if (location.AvailableMissions.Any(m => m.Prefab.Identifier == id))
        {
            return true;
        }
        if (campaign.Missions.Any(m => m.Prefab.Identifier == id))
        {
            return false;
        }
        if (!HasLocationSupport(location, prefab))
        {
            return false;
        }
        var unlocked = MissionAction.UnlockMission(
            campaign,
            location,
            id,
            Identifier.Empty,
            createMessageBox: false,
            markLocationAsDiscovered: true,
            createNetworkEvent: true);
        if (unlocked == null)
        {
            // 部分情况下 IsAllowed 与 UnlockMissionByIdentifier 的连接/槽位检查仍可能拒绝（例如存在 AllowOtherMissionsInLevel=false 的任务）。
            DebugConsole.AddWarning($"[DDA] Failed to dispatch mission '{missionId}' at location '{location.DisplayName}'.");
            return false;
        }
        return true;
    }

    internal static bool DispatchQuestMissions(CampaignMode campaign, Quest q, QuestState state, bool onlyUnfinished = true)
    {
        bool any = false;
        foreach (var o in q.Objectives)
        {
            if (o.Type != ObjectiveType.CompleteMission || !o.Dispatch) { continue; }
            if (o.DispatchAfterObjectives && !state.ArePriorObjectivesMet(q)) { continue; }
            if (onlyUnfinished && state.Progress(q, o) >= o.Count) { continue; }
            foreach (string targetId in QuestRules.SplitMissionTargets(o.Target))
            {
                if (TryDispatchMission(campaign, targetId)) { any = true; }
            }
        }
        return any;
    }

    internal static void DispatchMissingActive(CampaignMode campaign, QuestRules rules, QuestState state)
    {
        if (!IsAuthoritative) { return; }
        foreach (var questId in state.Active.Keys)
        {
            if (!rules.Quests.TryGetValue(questId, out var q)) { continue; }
            DispatchQuestMissions(campaign, q, state, onlyUnfinished: true);
        }
    }

    internal static void OnMissionEnded(Mission mission, CampaignMode.TransitionType transitionType)
    {
        if (!IsAuthoritative || mission == null) { return; }
        if (GameMain.GameSession?.Campaign == null) { return; }
        string missionId = mission.Prefab.Identifier.Value;
        if (mission.Completed)
        {
            QuestRuntime.Advance(ObjectiveType.CompleteMission,
                id => QuestRules.MatchesMissionTarget(id, missionId),
                contractScore: ContractRuntime.CurrentLockedScore);
            return;
        }
        if (transitionType is CampaignMode.TransitionType.ProgressToNextLocation
            or CampaignMode.TransitionType.ProgressToNextEmptyLocation
            or CampaignMode.TransitionType.ReturnToPreviousLocation
            or CampaignMode.TransitionType.ReturnToPreviousEmptyLocation)
        {
            QuestRuntime.FailMissionQuests(missionId);
        }
    }
}

[HarmonyPatch(typeof(Mission), nameof(Mission.End), [typeof(CampaignMode.TransitionType)])]
internal static class QuestMissionEndPatch
{
    private static void Postfix(Mission __instance, CampaignMode.TransitionType transitionType)
        => QuestMissionBridge.OnMissionEnded(__instance, transitionType);
}
