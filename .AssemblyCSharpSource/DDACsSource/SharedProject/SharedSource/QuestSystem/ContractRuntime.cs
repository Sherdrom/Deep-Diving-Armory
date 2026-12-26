using Barotrauma.Items.Components;

namespace DeepDivingArmory.Quests;

internal enum ContractAction : byte { Sync, Confirm, Claim, SummonExtra, AbandonExtra }

[NetworkSerialize]
internal readonly record struct ContractRequest(
    byte Action,
    string Round,
    int Revision,
    ushort TerminalId,
    string SelectedCsv) : INetSerializableStruct;

[NetworkSerialize]
internal readonly record struct ContractSnapshot(
    string Round,
    int Revision,
    string State,
    string MissionIds,
    bool Declined,
    string ReasonKey) : INetSerializableStruct;

[NetworkSerialize]
internal readonly record struct ContractSettingPacket(bool HostAdminOnly) : INetSerializableStruct;

public sealed class DeepContractTerminal : ItemComponent
{
    public DeepContractTerminal(Item item, ContentXElement element) : base(item, element)
    {
        CanBeSelected = element.GetAttributeBool("canbeselected", true);
        CanBePicked = false;
        SelectKey = InputType.Use;
        PickKey = InputType.Use;
        Msg = element.GetAttributeString("msg", "itemmsginteractcontract");
    }

    public override bool Select(Character character)
    {
#if CLIENT
        if (character != null && character == Character.Controlled && !character.IsIncapacitated && !character.IsDead)
        {
            ContractRuntime.OpenForTerminal(item);
        }
#endif
        return false;
    }
}

public static partial class ContractRuntime
{
    internal const string KeycardIdentifier = "deep_white_keycard";
    internal const string BlitzkriegContractId = "blitzkrieg";
    internal const float BlitzkriegDurationSeconds = 720f;
    internal const float BlitzkriegOvertimeSeconds = 10f;
    internal const float InteractionDistance = 200f;
    private const string BlitzkriegOvertimeKey = "dda.contract.blitzkrieg.overtime";
    private const string BlitzkriegOvertimeSecondsText = "10";
    internal static ContractRules Rules { get; private set; } = new();
    internal static ContractState State { get; private set; } = new();
    internal static string Round { get; private set; } = "";
    internal static int Revision { get; private set; }
    private static bool hostAdminOnlySetting = true;
    private static float keycardTimer;
    private static bool inRound;
    private static bool cleanedLegacyCards;
    private static bool blitzkriegOvertimeAnnounced;
    private static bool blitzkriegRestartRequested;
    private static float extraPollTimer;
    private static int lastRoundLockedScore;
#if SERVER
    private static readonly MethodInfo? LoadInitialLevelMethod =
        AccessTools.DeclaredMethod(typeof(MultiPlayerCampaign), "LoadInitialLevel");
#endif

#if CLIENT
    private static bool Authority => GameMain.IsSingleplayer;
#else
    private const bool Authority = true;
#endif

    internal static bool HostAdminOnlySetting
    {
        get => hostAdminOnlySetting;
        set
        {
            hostAdminOnlySetting = value;
            State.HostAdminOnly = value;
        }
    }

    internal static void Register(ISimpleHookService hooks)
    {
        try { Rules = ContractRules.Load(Path.Combine(Plugin.Package.Dir, "Quests")); }
        catch (Exception e) { DebugConsole.ThrowError("[DDA] Contract rules: " + e.Message); }
        RegisterSide(hooks);
    }

    internal static bool IsContractActive(string contractId) =>
        inRound && State.Locked && !State.EffectsCleared && State.Confirmed.Contains(contractId);

    internal static int CurrentLockedScore =>
        inRound && State.Locked ? Rules.TotalScore(State.Confirmed) : lastRoundLockedScore;

    internal static string GetExtraReinforceEventId() =>
        inRound ? State.ExtraEventId : "";

    internal static int CountExtraSpawnActions(string eventId)
    {
        if (string.IsNullOrEmpty(eventId)) { return 0; }
        var prefab = EventPrefab.FindEventPrefab(eventId.ToIdentifier(), Identifier.Empty);
        if (prefab?.ConfigElement is not { } config) { return 0; }
        int total = 0;
        foreach (var el in config.Elements())
        {
            if (!el.Name.LocalName.Equals("SpawnAction", StringComparison.OrdinalIgnoreCase)) { continue; }
            string? npcId = ReadAttrIgnoreCase(el, "npcidentifier");
            if (string.IsNullOrEmpty(npcId)) { continue; }
            int amount = 1;
            string? rawAmount = ReadAttrIgnoreCase(el, "amount");
            if (!string.IsNullOrEmpty(rawAmount) && int.TryParse(rawAmount, out int parsed) && parsed > 0)
            {
                amount = parsed;
            }
            total += amount;
        }
        return total;
    }

    internal static string? ReadAttrIgnoreCase(System.Xml.Linq.XElement element, string name)
    {
        foreach (var attr in element.Attributes())
        {
            if (attr.Name.LocalName.Equals(name, StringComparison.OrdinalIgnoreCase))
            {
                return attr.Value;
            }
        }
        return null;
    }

    internal static bool IsDrawACircleDoorId(Identifier id) =>
        id == "door" || id == "windoweddoor" || id == "doorwbuttons" ||
        id == "windoweddoorwbuttons" || id == "hatch" || id == "hatchwbuttons";

    internal static void RestoreDrawACircleDoorFromPrefab(Item item)
    {
        item.InvulnerableToDamage = item.Prefab.ConfigElement?.GetAttributeBool("invulnerabletodamage", false) ?? false;
        if (item.GetComponent<Door>() is not { } door) { return; }
        Rectangle defaultWindow = Rectangle.Empty;
        if (item.Prefab.ConfigElement is { } itemElem)
        {
            foreach (var child in itemElem.Elements())
            {
                if (child.Name.LocalName.Equals("Door", StringComparison.OrdinalIgnoreCase))
                {
                    defaultWindow = child.GetAttributeRect("window", Rectangle.Empty);
                    break;
                }
            }
        }
        door.Window = defaultWindow;
        if (door.LinkedGap != null)
        {
            door.LinkedGap.PassAmbientLight = defaultWindow != Rectangle.Empty;
        }
    }

    internal static void StartRound(GameSession session)
    {
        inRound = true;
        lastRoundLockedScore = 0;
        if (Authority)
        {
            Round = Guid.NewGuid().ToString("N");
            Revision = 0;
            bool setting = ReadLocalHostAdminOnly();
            hostAdminOnlySetting = setting;
            State.Reset(setting);
            blitzkriegOvertimeAnnounced = false;
            blitzkriegRestartRequested = false;
            ContractRestrictions.RebuildActive();
            ContractCrewEffects.RebuildActive();
            ContractEnemyEffects.RebuildActive();
            CollectActiveMissions(session, State.Missions);
            InitExtraReinforceState();
            cleanedLegacyCards = false;
            TryRemoveLegacyContractCards();
            RefreshKeycardState();
            keycardTimer = 0.75f;
            extraPollTimer = 0.25f;
        }
        StartSide();
    }

    internal static void Update(float deltaTime)
    {
        UpdateSide();
        if (!Authority || !inRound || GameMain.GameSession is not { IsRunning: true } session) { return; }
        if (!cleanedLegacyCards) { TryRemoveLegacyContractCards(); }
        UpdateBlitzkrieg(session);
        extraPollTimer -= deltaTime;
        if (extraPollTimer <= 0f)
        {
            extraPollTimer = 0.25f;
            if (UpdateExtraReinforcements(session))
            {
                Revision++;
                Publish();
            }
        }
        keycardTimer -= deltaTime;
        if (keycardTimer > 0f) { return; }
        keycardTimer = 0.75f;
        bool changed = RefreshKeycardState();
        if (TryUnlockExtraReinforcements(session)) { changed = true; }
        if (changed)
        {
            Revision++;
            Publish();
        }
    }

    private static void UpdateBlitzkrieg(GameSession session)
    {
        if (blitzkriegRestartRequested || session.RoundEnding) { return; }
        if (!IsContractActive(BlitzkriegContractId) || State.BlitzkriegDeadline < 0f) { return; }

        float remaining = State.BlitzkriegDeadline - session.RoundDuration;
        if (remaining > 0f) { return; }

        if (!blitzkriegOvertimeAnnounced)
        {
            blitzkriegOvertimeAnnounced = true;
            BroadcastRoundAlert(BlitzkriegOvertimeKey, showScreenAlert: false, ("[seconds]", BlitzkriegOvertimeSecondsText));
        }

        if (remaining <= -BlitzkriegOvertimeSeconds && !CoroutineManager.IsCoroutineRunning("LevelTransition"))
        {
            blitzkriegRestartRequested = true;
            RestartCurrentRound();
        }
    }

    internal static void BroadcastRoundAlert(string textKey, params (string Key, string Value)[] replacements)
        => BroadcastRoundAlert(textKey, showScreenAlert: true, replacements);

    internal static void BroadcastRoundAlert(string textKey, bool showScreenAlert, params (string Key, string Value)[] replacements)
    {
#if SERVER
        if (GameMain.Server is not { } server) { return; }
        var sb = new System.Text.StringBuilder(textKey);
        foreach (var (key, value) in replacements)
        {
            string safe = (value ?? string.Empty).Replace("~", " ").Replace("=", " ").Replace("[", "(").Replace("]", ")");
            sb.Append('~').Append(key).Append('=').Append(safe);
        }
        string serverMsg = sb.ToString();
        if (showScreenAlert)
        {
            server.SendChatMessage(serverMsg, ChatMessageType.ServerMessageBoxInGame);
        }
        server.SendChatMessage(serverMsg, ChatMessageType.Server);
#else
        LocalizedString localized = TextManager.GetWithVariables(textKey, replacements);
        string text = localized.Value;
        if (showScreenAlert)
        {
            GUI.AddMessage(text, GUIStyle.Red, lifeTime: 10f, playSound: true);
        }
        GameMain.GameSession?.CrewManager?.AddSinglePlayerChatMessage("", text, ChatMessageType.Server, sender: null);
#endif
    }

    internal static void RestartCurrentRound()
    {
        if (GameMain.GameSession is not { } session) { return; }
#if SERVER
        if (GameMain.Server is not { } server) { return; }
        if (session.GameMode is MultiPlayerCampaign)
        {
            CampaignDataPath dataPath = session.DataPath;
            server.EndGame(CampaignMode.TransitionType.None, wasSaved: false);
            if (!string.IsNullOrEmpty(dataPath.LoadPath))
            {
                MultiPlayerCampaign.LoadCampaign(dataPath, client: null);
                if (GameMain.GameSession?.GameMode is MultiPlayerCampaign reloaded && reloaded.Map?.CurrentLocation != null)
                {
                    if (LoadInitialLevelMethod is not null)
                    {
                        LoadInitialLevelMethod.Invoke(reloaded, null);
                    }
                    else
                    {
                        DebugConsole.ThrowError("[DDA] MultiPlayerCampaign.LoadInitialLevel not found; campaign returned to lobby.");
                    }
                }
            }
        }
        else
        {
            server.EndGame(CampaignMode.TransitionType.None, wasSaved: false);
        }
#else
        if (session.GameMode is SinglePlayerCampaign)
        {
            session.LoadPreviousSave();
        }
        else
        {
            session.EndRound("");
        }
#endif
    }

    private static bool ReadLocalHostAdminOnly()
    {
#if CLIENT
        return PluginSettings.GetBool("ContractHostAdminOnly", true);
#else
        return hostAdminOnlySetting;
#endif
    }

    private static void CollectActiveMissions(GameSession session, HashSet<string> target)
    {
        target.Clear();
        if (session?.Missions == null) { return; }
        foreach (var mission in session.Missions)
        {
            if (mission?.Prefab?.Identifier.Value is { Length: > 0 } id)
            {
                target.Add(id);
            }
        }
    }

    internal static bool InTerminalReach(Character? actor, Item? terminal)
    {
        if (actor == null || terminal == null || terminal.Removed || terminal.IdFreed) { return false; }
        if (!Rules.IsTerminal(terminal.Prefab.Identifier.Value)) { return false; }
        return Vector2.DistanceSquared(actor.WorldPosition, terminal.WorldPosition) <= InteractionDistance * InteractionDistance;
    }

    internal static void ClearRound()
    {
        // EndRound 会在 Mission.End 之前触发 ClearRound（GameSession.cs:1449 vs 1460），这里先快照本回合已锁定总分。
        lastRoundLockedScore = inRound && State.Locked ? Rules.TotalScore(State.Confirmed) : 0;
        inRound = false;
        cleanedLegacyCards = false;
        blitzkriegOvertimeAnnounced = false;
        blitzkriegRestartRequested = false;
        extraPollTimer = 0f;
        ClearSide();
        ClearAuthorityState();
        Round = "";
        Revision = 0;
        keycardTimer = 0f;
        State.Reset(hostAdminOnlySetting);
        ContractRestrictions.ClearRound();
        ContractCrewEffects.ClearRound();
        ContractEnemyEffects.ClearRound();
    }

    internal static void Dispose()
    {
        lastRoundLockedScore = 0;
        DisposeSide();
        ClearAuthorityState();
        Rules = new();
    }

    private static void InitExtraReinforceState()
    {
        if (Rules.TryFindExtraReinforcement(State.Missions, out var reinforce) && reinforce != null)
        {
            State.ExtraState = ExtraReinforceState.Locked;
            State.ExtraEventId = reinforce.Event;
            State.ExtraTotal = CountExtraSpawnActions(reinforce.Event);
        }
    }

    static partial void RegisterSide(ISimpleHookService hooks);
    static partial void StartSide();
    static partial void UpdateSide();
    static partial void ClearSide();
    static partial void DisposeSide();
    static partial void Publish();
    static partial void ClearAuthorityState();
}
