namespace DeepDivingArmory.Quests;

internal enum QuestNoticeTone : byte
{
    Green = 0,
    Cyan = 1,
    Orange = 2
}

[NetworkSerialize]
internal readonly record struct QuestRequest(byte Action, string Quest, ushort Speaker, string Round, int Revision, string ObjectiveId) : INetSerializableStruct;
[NetworkSerialize]
internal readonly record struct QuestSnapshot(string Round, int Revision, string State, bool Declined) : INetSerializableStruct;
[NetworkSerialize]
internal readonly record struct QuestNotice(string Key, byte Tone, string SoundTag, string Arg = "") : INetSerializableStruct;

public static partial class QuestRuntime
{
    internal static QuestRules Rules { get; private set; } = new();
    internal static QuestState State { get; private set; } = new();
    internal static string Round { get; private set; } = "";
    internal static int Revision { get; private set; }
    internal static bool DebugBypass { get; private set; }
    private static IDebugConsole? sharedConsole;
    private static CampaignMode? campaign;
    private static bool readable;
    private static float stockTimer;
    private static readonly Identifier MetadataKey = "dda.quest.state".ToIdentifier();
    private static readonly Identifier CombatZoneId = "deep_outpost_fight".ToIdentifier();
#if CLIENT
    private static bool Authority => GameMain.IsSingleplayer;
#else
    private const bool Authority = true;
#endif

    internal static void Register(ISimpleHookService hooks)
    {
        try { Rules = QuestRules.Load(Path.Combine(Plugin.Package.Dir, "Quests")); }
        catch (Exception e) { DebugConsole.ThrowError("[DDA] Quest rules: " + e.Message); }
        ContractRuntime.Register(hooks);
        hooks.RegisterHook<PluginRoundStartedDelegate>(StartRound);
        hooks.RegisterHook<PluginCampaignOnEnterOutpostDelegate>(EnterOutpost);
        hooks.RegisterHook<PluginOnPostUpdateDelegate>(Update);
        RegisterSharedCommands();
        RegisterSide(hooks);
    }

    private static void RegisterSharedCommands()
    {
        sharedConsole = PluginServiceProvider.GetService<IDebugConsole>();
        if (sharedConsole == null) { return; }
#if SERVER
        sharedConsole.RegisterCommand(
            "dda_quest_complete_all",
            "dda_quest_complete_all: 立即完成所有已接取的委托任务并发放奖励（无可用存活角色或无法发奖时仅拉满目标进度）。",
            CommandFlags.None,
            _ => sharedConsole.NewMessage(CompleteAllActiveCommand()),
            (client, _, _) =>
            {
                string result = CompleteAllActiveCommand(client?.Character);
                GameServer.Log($"{result} (by {client?.Name ?? "server"})", ServerLog.MessageType.ServerMessage);
                sharedConsole.NewMessage(result);
            });
#else
        sharedConsole.RegisterCommand(
            "dda_quest_complete_all",
            "dda_quest_complete_all: 立即完成所有已接取的委托任务并发放奖励（无可用存活角色或无法发奖时仅拉满目标进度）。",
            CommandFlags.None,
            _ => sharedConsole.NewMessage(CompleteAllActiveCommand()));
#endif
    }

    private static void StartRound(GameSession session)
    {
        QuestMissionBridge.ValidatePrefabsOnce(Rules);
        if (Authority && session.Campaign is { } mode && EnsureCampaign(mode))
        {
            bool changed = false;
            if (Level.Loaded?.Type == LevelData.LevelType.LocationConnection && State.LastPort >= 0)
            {
                State.LastPort = -1;
                changed = true;
            }
            else if (Level.Loaded?.Type == LevelData.LevelType.Outpost)
            {
                QuestMissionBridge.DispatchMissingActive(mode, Rules, State);
            }
            bool missionsChanged = QuestMissionBridge.RefreshStates(mode, Rules, State);
            bool gateChanged = RefreshMapGates(mode);
            if (changed || missionsChanged || gateChanged) { Changed(changed); }
        }
        StartSide();
        ContractRuntime.StartRound(session);
    }

    private static bool EnsureCampaign(CampaignMode mode)
    {
        if (ReferenceEquals(campaign, mode)) { return readable; }
        campaign = mode;
        readable = false;
        try { State = QuestState.Read(mode.CampaignMetadata.GetString(MetadataKey)); }
        catch (Exception e) { DebugConsole.ThrowError("[DDA] Cannot read quest state: " + e.Message); return false; }
        Round = Guid.NewGuid().ToString("N");
        Revision = 0;
        readable = true;
        RefreshMapGates(mode);
        return true;
    }

    private static bool RefreshMapGates(CampaignMode mode, Location? location = null)
    {
        var current = location ?? mode.Map?.CurrentLocation;
        float raw = current?.LevelData?.Difficulty
            ?? Level.Loaded?.Difficulty
            ?? 0f;
        int difficulty = Math.Clamp((int)MathF.Floor(raw), 0, 100);
        int zone = (mode.Map != null && current != null)
            ? Math.Clamp(mode.Map.GetZoneIndex(current.MapPosition.X), 0, 20)
            : 0;
        bool changed = State.LevelDifficulty != difficulty || State.MapZone != zone;
        State.LevelDifficulty = difficulty;
        State.MapZone = zone;
        return changed;
    }

    private static void EnterOutpost(CampaignMode mode, Location location, Submarine outpost)
    {
        if (!Authority || location == null || !EnsureCampaign(mode)) { return; }
        int port = mode.Map.Locations.IndexOf(location);
        if (port < 0 || port == State.LastPort) { return; }
        State.LastPort = port;
        RefreshMapGates(mode, location);
        State.Advance(Rules, ObjectiveType.ReachLocation, id => id == "*" || location.Type.Identifier == id || location.NameIdentifier == id);
        QuestMissionBridge.DispatchMissingActive(mode, Rules, State);
        QuestMissionBridge.RefreshStates(mode, Rules, State);
        Changed(true);
    }

    private static void Update(float deltaTime)
    {
        UpdateSide();
        ContractRuntime.Update(deltaTime);
        if (!Authority || GameMain.GameSession is not { IsRunning: true, Campaign: { } mode } || !EnsureCampaign(mode)) { return; }
        stockTimer -= deltaTime;
        if (stockTimer > 0) { return; }
        stockTimer = 1;
        bool stockChanged = RefreshStock();
        bool missionChanged = QuestMissionBridge.RefreshStates(mode, Rules, State);
        if (stockChanged || missionChanged) { Changed(false); }
    }

    internal static bool InReach(Character? actor, Character npc)
    {
        const float interactionDistance = 200f;
        return actor != null && Vector2.DistanceSquared(actor.WorldPosition, npc.WorldPosition) <=
            interactionDistance * interactionDistance && actor.CanInteractWith(npc, interactionDistance);
    }

    internal static Publisher? Match(Character? npc)
    {
        if (npc?.HumanPrefab is not { } prefab || npc.IsDead || npc.Removed || npc.IsOnPlayerTeam) { return null; }
        return Rules.Npcs.Values.FirstOrDefault(n => !n.RemoteOnly && (prefab.Identifier == n.Identifier || n.Tags.Any(tag => prefab.GetTags().Contains(tag.ToIdentifier()))));
    }

    /// <summary>Credits active custom objectives with this target on the authoritative game thread.</summary>
    public static void ReportCustom(string target, int amount = 1) => Advance(ObjectiveType.Custom, id => id == target, amount);

    internal static bool IsInCombatZone()
    {
        if (Level.Loaded is not { } level || level.Type != LevelData.LevelType.Outpost)
        {
            return false;
        }
        if (GameMain.GameSession?.Campaign is { } mode)
        {
            if (mode.Map?.CurrentLocation?.Type?.Identifier == CombatZoneId ||
                level.StartLocation?.Type?.Identifier == CombatZoneId)
            {
                return true;
            }
        }
        else if (level.StartLocation?.Type?.Identifier == CombatZoneId)
        {
            return true;
        }
        if (GameMain.GameSession?.Missions is { } missions)
        {
            foreach (Mission mission in missions)
            {
                if (mission?.Prefab?.Tags.Contains(CombatZoneId) == true)
                {
                    return true;
                }
            }
        }
        return false;
    }

    internal static void Advance(ObjectiveType type, Func<string, bool> matches, int amount = 1, bool inCombatZone = false, int contractScore = 0)
    {
        if (Authority && GameMain.GameSession?.Campaign is { } mode && EnsureCampaign(mode) &&
            State.Advance(Rules, type, matches, amount, inCombatZone, contractScore)) { Changed(true); }
    }

    internal static void FailMissionQuests(string missionId)
    {
        if (!Authority || GameMain.GameSession?.Campaign is not { } mode || !EnsureCampaign(mode)) { return; }
        var failedIds = new List<string>();
        foreach (var questId in State.Active.Keys.ToList())
        {
            if (!Rules.Quests.TryGetValue(questId, out var q)) { continue; }
            bool shouldFail = q.Objectives.Any(o =>
                o.Type == ObjectiveType.CompleteMission &&
                o.FailQuestOnMissionFail &&
                QuestRules.MatchesMissionTarget(o.Target, missionId) &&
                (!o.DispatchAfterObjectives || State.ArePriorObjectivesMet(q)) &&
                State.Progress(q, o) < o.Count);
            if (shouldFail)
            {
                State.Active.Remove(questId);
                failedIds.Add(questId);
            }
        }
        if (failedIds.Count == 0) { return; }
        Changed(true);
        foreach (string questId in failedIds)
        {
#if CLIENT
            string title = QuestPanel.Text.Title(questId);
            GUI.AddMessage(QuestPanel.Text.Ui("mission.failed_reset").Replace("[title]", title), GUIStyle.Orange);
#else
            GameServer.Log($"[DDA] Quest '{questId}' failed and reset because mission '{missionId}' was not completed.", ServerLog.MessageType.ServerMessage);
#endif
        }
    }

    private static void Changed(bool persist)
    {
        if (persist) { campaign!.CampaignMetadata.SetValue(MetadataKey, State.Write()); }
        Revision++;
        Publish();
    }

    internal static int ReadyAvailable(bool includeAll = false)
    {
        int ready = 0;
        foreach (var q in Rules.Quests.Values)
        {
            if (State.Completed.Contains(q.Id) && !q.Repeatable) { continue; }
            if (!includeAll && !State.Active.ContainsKey(q.Id) && State.Status(Rules, q) != QuestStatus.Available) { continue; }
            if (!State.Active.TryGetValue(q.Id, out var counts)) { State.Active[q.Id] = counts = new(); }
            foreach (var o in q.Objectives) { counts[o.Id] = o.Count; }
            ready++;
        }
        return ready;
    }

    internal static string DebugCommand(string[] args)
    {
        if (!Authority || !GameMain.IsSingleplayer) { return "[DDA] dda_quest_debug 仅支持单人战役调试。"; }
        string modeArg = args.Length > 0 ? args[0].Trim().ToLowerInvariant() : "on";
        if (modeArg == "off")
        {
            DebugBypass = false;
            Revision++;
            Publish();
            return "[DDA] 任务调试已关闭，恢复正常接取与提交限制。";
        }
        if (GameMain.GameSession?.Campaign is not { } mode || !EnsureCampaign(mode))
        { return "[DDA] 请先进入单人战役存档后再执行 dda_quest_debug。"; }
        if (modeArg == "reset")
        {
            DebugBypass = false;
            State = new();
            Changed(true);
            return "[DDA] 已重置当前存档全部任务进度并关闭调试模式。";
        }
        if (modeArg == "trust")
        {
            int target = args.Length > 1 && int.TryParse(args[1], out int parsed) ? Math.Clamp(parsed, 0, QuestState.MaxTrust) : 30;
            foreach (string npc in Rules.Npcs.Keys) { State.Trust[npc] = target; }
            int promoted = DebugBypass ? ReadyAvailable() : 0;
            Changed(true);
            return $"[DDA] 已将全部发布者信任度设为 {target}/{QuestState.MaxTrust}" + (promoted > 0 ? $"，当前可提交任务：{promoted}。" : "。");
        }
        bool all = modeArg is "all" or "unlockall";
        bool strict = modeArg == "strict";
        if (!all && !strict && modeArg != "on")
        { return "[DDA] 用法：dda_quest_debug [on|strict|all|trust <数值>|reset|off]"; }
        DebugBypass = true;
        if (!strict)
        {
            foreach (string npc in Rules.Npcs.Keys) { State.Trust[npc] = Math.Max(State.Trust.GetValueOrDefault(npc), 30); }
        }
        if (all) { State.Unlocked.UnionWith(Rules.Quests.Keys); }
        int count = ReadyAvailable(includeAll: all);
        Changed(true);
        return all
            ? $"[DDA] 任务调试（全解锁）已开启：全部 {count} 个任务已设为可提交，按 TAB 打开委托面板即可直接提交。"
            : $"[DDA] 任务调试已开启（{(strict ? "保留当前信任度" : "信任度已补至30")}）：当前 {count} 个任务已可提交，按 TAB 提交后会自动解锁并就绪下一环。";
    }

    internal static void PenalizeTrustOnKill(string npcId, int penalty)
    {
        if (!Authority || penalty <= 0 || GameMain.GameSession?.Campaign is not { } mode || !EnsureCampaign(mode)) { return; }
        int prev = State.Trust.GetValueOrDefault(npcId);
        int next = Math.Max(0, prev - penalty);
        if (next != prev)
        {
            State.Trust[npcId] = next;
            Changed(true);
        }
#if CLIENT
        string name = QuestPanel.Text.Npc(npcId, "name");
        GUI.AddMessage(QuestPanel.Text.Ui("trust_kill_penalty")
            .Replace("[npc]", name)
            .Replace("[loss]", (prev - next).ToString())
            .Replace("[trust]", next.ToString())
            .Replace("[max]", QuestState.MaxTrust.ToString()), GUIStyle.Orange);
#else
        if (GameMain.Server != null)
        {
            string msg = $"[DDA] {npcId} was killed by the player team. Trust -{prev - next} ({next}/{QuestState.MaxTrust}).";
            GameServer.Log(msg, ServerLog.MessageType.ServerMessage);
        }
#endif
    }

    internal static void ClearRound()
    {
        ClearSide();
        ContractRuntime.ClearRound();
        QuestRewardCalc.ClearScope();
        DebugBypass = false;
        campaign = null;
        readable = false;
        Round = "";
        Revision = 0;
        stockTimer = 0;
        State = new();
    }

    internal static void Dispose()
    {
        sharedConsole?.DeregisterCommand("dda_quest_complete_all");
        sharedConsole = null;
        DisposeSide();
        ContractRuntime.Dispose();
        QuestMissionBridge.ResetValidation();
        Rules = new();
    }

    static partial void RegisterSide(ISimpleHookService hooks);
    static partial void StartSide();
    static partial void UpdateSide();
    static partial void ClearSide();
    static partial void DisposeSide();
    static partial void Publish();
    static partial void NotifyUi(string key, QuestNoticeTone tone, Client? target, string arg = "");
    static partial void PlayQuestSound(string soundTag, Client? target);
}

[HarmonyPatch(typeof(Character), nameof(Character.RecordKill))]
internal static class QuestKill
{
    private static void Postfix(Character __instance, Character target)
    {
        if (__instance.IsOnPlayerTeam && !target.IsOnPlayerTeam)
        {
            QuestRuntime.Advance(ObjectiveType.KillTag, id => target.MatchesSpeciesNameOrGroup(id.ToIdentifier()) ||
            target.Params.HasTag(id.ToIdentifier()) || target.HumanPrefab?.GetTags().Contains(id.ToIdentifier()) == true,
            inCombatZone: QuestRuntime.IsInCombatZone());
        }
    }
}

[HarmonyPatch(typeof(Character), nameof(Character.Kill),
    [typeof(CauseOfDeathType), typeof(Affliction), typeof(bool), typeof(bool)])]
internal static class QuestPublisherKill
{
    private static void Prefix(Character __instance, out (bool WasAlive, Publisher? Publisher) __state)
    {
        __state = (!__instance.IsDead && !__instance.Removed, QuestRuntime.Match(__instance));
    }

    private static void Finalizer(Character __instance, (bool WasAlive, Publisher? Publisher) __state)
    {
        if (!__state.WasAlive || !__instance.IsDead || __state.Publisher is not { } publisher) { return; }
        bool byPlayerTeam = __instance.CauseOfDeath?.Killer is { IsOnPlayerTeam: true } killer && killer != __instance;
        if (!byPlayerTeam && __instance.CharacterHealth != null)
        {
            foreach (var aff in __instance.CharacterHealth.GetAllAfflictions())
            {
                if (aff.Strength > 0f && !aff.Prefab.IsBuff && aff.Source is { IsOnPlayerTeam: true } src && src != __instance)
                {
                    byPlayerTeam = true;
                    break;
                }
            }
        }
        if (byPlayerTeam)
        {
            QuestRuntime.PenalizeTrustOnKill(publisher.Id, QuestState.KillTrustPenalty);
        }
    }
}