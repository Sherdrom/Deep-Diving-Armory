using Barotrauma.Sounds;

namespace DeepDivingArmory.Quests;

internal readonly record struct ExtraEnemyEntry(
    string NpcId,
    string DisplayName,
    int Count,
    bool IsElite);

public static partial class ContractRuntime
{
    private static readonly ContractPresets presets = new(onWarning: msg => DebugConsole.AddWarning(msg));
    internal static ContractPresets Presets => presets;
    internal static readonly HashSet<string> DraftSelection = new(StringComparer.OrdinalIgnoreCase);
    private static GUIMessageBox? contractDialog;
    private static ContractPanel? contractDialogPanel;
    private static ushort activeTerminalId;
    private static bool lastSyncedHostAdminOnly = true;
    private static bool hasSyncedSetting;
    private static Sound? claimSound, confirmSound;
    private static bool soundsLoaded;
    private static bool? pendingSoundIsConfirm;
    private static readonly Dictionary<string, Sprite?> tierSprites = new(StringComparer.OrdinalIgnoreCase);
    private static IDebugConsole? contractConsole;

    static partial void RegisterSide(ISimpleHookService hooks)
    {
        presets.Load();
        Plugin.Network.RegisterHandler<NetworkHeader, ContractSnapshot>(NetworkHeader.ContractState, Receive);
        contractConsole = PluginServiceProvider.GetService<IDebugConsole>();
        contractConsole.RegisterCommand(
            "dda_contract_ui",
            "dda_contract_ui [groupId]",
            CommandFlags.DoNotRelayToServer,
            args => OpenContractDialog(args.Length > 0 ? args[0] : "", 0),
            () => [Rules.OrderedGroups.Select(g => g.Id).ToArray()]);
    }

    internal static string ContractUi(string key) =>
        TextManager.Get("dda.contract.ui." + key).Fallback(key).Value;

    internal static string ContractText(string key, string fallback = "") =>
        TextManager.Get("dda.contract." + key).Fallback(fallback).Value;

    internal static bool LocalCanSelectContracts()
    {
        if (!State.HostAdminOnly) { return true; }
        if (GameMain.IsSingleplayer) { return true; }
        var client = GameMain.Client;
        if (client == null) { return false; }
        return client.IsServerOwner ||
            client.HasPermission(ClientPermissions.ManageSettings) ||
            client.HasPermission(ClientPermissions.All);
    }

    internal static bool LocalCanManageExtraEnemies()
    {
        if (GameMain.IsSingleplayer) { return true; }
        var client = GameMain.Client;
        if (client == null) { return false; }
        return client.IsServerOwner ||
            client.HasPermission(ClientPermissions.ManageSettings) ||
            client.HasPermission(ClientPermissions.All);
    }

    internal static List<ExtraEnemyEntry> GetExtraEnemyEntries(string eventId, out int totalCount)
    {
        totalCount = 0;
        if (string.IsNullOrEmpty(eventId)) { return []; }
        var prefab = EventPrefab.FindEventPrefab(eventId.ToIdentifier(), Identifier.Empty);
        if (prefab?.ConfigElement is not { } config) { return []; }

        var counts = new Dictionary<string, (int Count, bool IsElite)>(StringComparer.OrdinalIgnoreCase);
        foreach (var el in config.Elements())
        {
            if (!el.Name.LocalName.Equals("SpawnAction", StringComparison.OrdinalIgnoreCase)) { continue; }
            string? npcId = ReadAttrIgnoreCase(el, "npcidentifier");
            if (string.IsNullOrEmpty(npcId)) { continue; }
            string npcSet = ReadAttrIgnoreCase(el, "npcsetidentifier") ?? "";
            bool isElite = npcId.Contains("elite", StringComparison.OrdinalIgnoreCase) ||
                           npcSet.Contains("elite", StringComparison.OrdinalIgnoreCase);
            int amount = 1;
            string? rawAmount = ReadAttrIgnoreCase(el, "amount");
            if (!string.IsNullOrEmpty(rawAmount) && int.TryParse(rawAmount, out int parsed) && parsed > 0)
            {
                amount = parsed;
            }
            totalCount += amount;
            if (counts.TryGetValue(npcId, out var existing))
            {
                counts[npcId] = (existing.Count + amount, existing.IsElite || isElite);
            }
            else
            {
                counts[npcId] = (amount, isElite);
            }
        }

        var list = new List<ExtraEnemyEntry>(counts.Count);
        foreach (var (npcId, info) in counts)
        {
            string displayName = TextManager.Get("charactername." + npcId).Fallback(npcId).Value;
            list.Add(new ExtraEnemyEntry(npcId, displayName, info.Count, info.IsElite));
        }
        return list
            .OrderByDescending(e => e.IsElite)
            .ThenByDescending(e => e.Count)
            .ThenBy(e => e.DisplayName, StringComparer.OrdinalIgnoreCase)
            .ToList();
    }

    private static void RestoreClientDrawACircleDoors()
    {
        foreach (var item in Item.ItemList)
        {
            if (item == null || item.Removed || item.IdFreed || item.Submarine == null) { continue; }
            if (item.Submarine.Info?.Type != SubmarineType.Outpost) { continue; }
            if (!IsDrawACircleDoorId(item.Prefab.Identifier)) { continue; }
            RestoreDrawACircleDoorFromPrefab(item);
        }
    }

    private static void Receive(ContractSnapshot snapshot)
    {
        if (string.IsNullOrEmpty(snapshot.Round)) { return; }
        if (Round == snapshot.Round && snapshot.Revision < Revision) { return; }

        bool wasLocked = Round == snapshot.Round && State.Locked;
        bool wasClaimed = Round == snapshot.Round && State.Claimed;
        bool wasCleared = Round == snapshot.Round && State.EffectsCleared;

        if (snapshot.Declined)
        {
            string msgKey = string.IsNullOrEmpty(snapshot.ReasonKey) ? "denied" : snapshot.ReasonKey;
            GUI.AddMessage(ContractUi(msgKey), GUIStyle.Orange);
        }

        bool newRound = Round != snapshot.Round;
        Round = snapshot.Round;
        Revision = snapshot.Revision;
        State = ContractState.Read(snapshot.State ?? string.Empty);
        ContractRestrictions.RebuildActive();
        ContractCrewEffects.RebuildActive();
        ContractEnemyEffects.RebuildActive();
        if (!snapshot.Declined && !wasCleared && State.EffectsCleared && State.Confirmed.Contains("draw_a_circle"))
        {
            RestoreClientDrawACircleDoors();
        }
        hostAdminOnlySetting = State.HostAdminOnly;
        State.Missions.Clear();
        if (!string.IsNullOrEmpty(snapshot.MissionIds))
        {
            foreach (string id in snapshot.MissionIds.Split(',', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries))
            {
                State.Missions.Add(id);
            }
        }
        if (newRound)
        {
            DraftSelection.Clear();
        }
        if (!snapshot.Declined && !wasLocked && State.Locked)
        {
            PlayContractSound(isConfirm: true);
        }
        else if (!snapshot.Declined && !wasClaimed && State.Claimed)
        {
            PlayContractSound(isConfirm: false);
        }
    }

    internal static void RequestConfirm(ushort terminalId)
    {
        string csv = string.Join(',', DraftSelection);
        var req = new ContractRequest((byte)ContractAction.Confirm, Round, Revision, terminalId, csv);
        if (GameMain.IsSingleplayer)
        {
            bool ok = Handle(req, Character.Controlled, out string reasonKey);
            if (!ok)
            {
                GUI.AddMessage(ContractUi(string.IsNullOrEmpty(reasonKey) ? "denied" : reasonKey), GUIStyle.Orange);
            }
            else
            {
                PlayContractSound(isConfirm: true);
            }
        }
        else if (GameMain.Client != null)
        {
            Plugin.Network.Send(NetworkHeader.ContractRequest, req);
        }
    }

    internal static void RequestClaim(ushort terminalId)
    {
        var req = new ContractRequest((byte)ContractAction.Claim, Round, Revision, terminalId, "");
        if (GameMain.IsSingleplayer)
        {
            bool ok = Handle(req, Character.Controlled, out string reasonKey);
            if (!ok)
            {
                GUI.AddMessage(ContractUi(string.IsNullOrEmpty(reasonKey) ? "denied" : reasonKey), GUIStyle.Orange);
            }
            else
            {
                PlayContractSound(isConfirm: false);
            }
        }
        else if (GameMain.Client != null)
        {
            Plugin.Network.Send(NetworkHeader.ContractRequest, req);
        }
    }

    internal static void RequestExtraAction(ContractAction action)
    {
        if (action is not (ContractAction.SummonExtra or ContractAction.AbandonExtra)) { return; }
        var req = new ContractRequest((byte)action, Round, Revision, 0, "");
        if (GameMain.IsSingleplayer)
        {
            bool ok = Handle(req, Character.Controlled, out string reasonKey);
            if (!ok)
            {
                GUI.AddMessage(ContractUi(string.IsNullOrEmpty(reasonKey) ? "denied" : reasonKey), GUIStyle.Orange);
            }
            else
            {
                PlayContractSound(isConfirm: action == ContractAction.SummonExtra);
            }
        }
        else if (GameMain.Client != null)
        {
            Plugin.Network.Send(NetworkHeader.ContractRequest, req);
        }
    }

    internal static void RequestSync()
    {
        if (GameMain.IsMultiplayer && GameMain.Client != null)
        {
            Plugin.Network.Send(NetworkHeader.ContractRequest,
                new ContractRequest((byte)ContractAction.Sync, Round, Revision, 0, ""));
        }
    }

    internal static void OpenForTerminal(Item terminal)
    {
        if (terminal == null || terminal.Removed) { return; }
        string groupId = Rules.TryGetGroupByTerminal(terminal.Prefab.Identifier.Value, out var group) && group != null
            ? group.Id
            : "";
        OpenContractDialog(groupId, terminal.ID);
    }

    internal static void OpenContractDialog(string initialGroup, ushort terminalId)
    {
        EnsureSoundsLoaded();
        CloseContractDialog();
        var windowSize = new Vector2(.86f, .82f);
        contractDialog = new GUIMessageBox("", "", Array.Empty<LocalizedString>(), relativeSize: windowSize);
        contractDialog.InnerFrame.ClearChildren();
        contractDialog.InnerFrame.RectTransform.Resize(windowSize);

        var header = new GUIFrame(new RectTransform(new Vector2(1f, .08f), contractDialog.InnerFrame.RectTransform), style: null)
        {
            Color = QuestStyle.Panel
        };
        int p = Math.Max(2, GUI.IntScale(9));
        var closeBtn = new GUIButton(
            new RectTransform(new Vector2(.11f, .72f), header.RectTransform, Anchor.CenterRight) { AbsoluteOffset = new Point(p, 0) },
            ContractUi("close"), style: null);
        QuestStyle.Paint(closeBtn, false, QuestStyle.Focus);
        closeBtn.TextColor = QuestStyle.Ink;
        closeBtn.OnClicked = (_, _) => { CloseContractDialog(); return true; };

        new GUITextBlock(
            new RectTransform(new Vector2(.75f, 1f), header.RectTransform, Anchor.CenterLeft) { AbsoluteOffset = new Point(p * 2, 0) },
            ContractUi("tab"), textColor: QuestStyle.Ink, font: GUIStyle.SubHeadingFont, textAlignment: Alignment.CenterLeft)
        {
            CanBeFocused = false
        };
        new GUIFrame(new RectTransform(new Vector2(1f, 0f), header.RectTransform, Anchor.BottomCenter) { MinSize = new Point(0, 1) }, style: null)
        {
            Color = QuestStyle.Focus, CanBeFocused = false
        };

        var area = new GUIFrame(new RectTransform(new Vector2(1f, .92f), contractDialog.InnerFrame.RectTransform, Anchor.BottomCenter), style: null);
        activeTerminalId = terminalId;
        contractDialogPanel = new ContractPanel(area, initialGroup, terminalId);
        if (GameMain.IsMultiplayer) { RequestSync(); }
    }

    internal static bool CloseActiveOverlay(ContractPanel? fallbackPanel = null)
    {
        if (contractDialogPanel?.TryCloseModal() == true) { return true; }
        if (fallbackPanel?.TryCloseModal() == true) { return true; }
        return false;
    }

    internal static void CloseContractDialog()
    {
        contractDialogPanel?.Close();
        contractDialogPanel = null;
        if (contractDialog != null)
        {
            contractDialog.InnerFrame.ClearChildren();
            contractDialog.Close();
            contractDialog.RectTransform.Parent = null;
            contractDialog = null;
        }
        activeTerminalId = 0;
    }

    internal static bool HandleContractEscape(ContractPanel? tabContract = null)
    {
        if (DebugConsole.IsOpen || GUI.PauseMenuOpen || GUI.SettingsMenuOpen) { return false; }
        if (CloseActiveOverlay(tabContract)) { return true; }
        if (contractDialog != null)
        {
            CloseContractDialog();
            return true;
        }
        return false;
    }

    static partial void StartSide()
    {
        hasSyncedSetting = false;
        DraftSelection.Clear();
        EnsureSoundsLoaded();
        if (GameMain.IsMultiplayer)
        {
            RequestSync();
        }
        SyncHostAdminOnlySetting();
    }

    static partial void UpdateSide()
    {
        if (pendingSoundIsConfirm is { } pending)
        {
            var pendingSound = pending ? confirmSound : claimSound;
            if (pendingSound is null || !pendingSound.Loading)
            {
                pendingSoundIsConfirm = null;
                PlayContractSound(pending);
            }
        }
        if (contractDialog != null)
        {
            bool invalid = contractDialog.Closed || !GUIMessageBox.MessageBoxes.Contains(contractDialog);
            if (!invalid && activeTerminalId != 0)
            {
                var terminal = Entity.FindEntityByID(activeTerminalId) as Item;
                if (Character.Controlled is not { IsDead: false, IsIncapacitated: false } || !InTerminalReach(Character.Controlled, terminal))
                {
                    invalid = true;
                }
            }
            if (invalid)
            {
                CloseContractDialog();
            }
            else if (!DebugConsole.IsOpen && !GUI.PauseMenuOpen && !GUI.SettingsMenuOpen &&
                     PlayerInput.SecondaryMouseButtonClicked())
            {
                if (contractDialogPanel?.TryCloseModal() != true)
                {
                    CloseContractDialog();
                }
            }
        }
        SyncHostAdminOnlySetting();
    }

    private static void SyncHostAdminOnlySetting()
    {
        if (!inRound || GameMain.GameSession?.IsRunning != true) { return; }
        bool current = PluginSettings.GetBool("ContractHostAdminOnly", true);
        if (hasSyncedSetting && current == lastSyncedHostAdminOnly) { return; }
        hasSyncedSetting = true;
        lastSyncedHostAdminOnly = current;
        if (GameMain.IsSingleplayer)
        {
            ApplyHostAdminOnlySetting(current);
        }
        else if (GameMain.Client is { } client &&
                 (client.IsServerOwner || client.HasPermission(ClientPermissions.ManageSettings) || client.HasPermission(ClientPermissions.All)))
        {
            Plugin.Network.Send(NetworkHeader.ContractSetting, new ContractSettingPacket(current));
        }
    }

    private static string? ResolveSoundPath(string dir, string fileName)
    {
        string exact = Path.Combine(dir, fileName);
        if (File.Exists(exact)) { return exact; }
        if (!Directory.Exists(dir)) { return null; }
        foreach (string path in Directory.EnumerateFiles(dir))
        {
            if (Path.GetFileName(path).Equals(fileName, StringComparison.OrdinalIgnoreCase))
            {
                return path;
            }
        }
        return null;
    }

    private static void EnsureSoundsLoaded()
    {
        try
        {
            if (soundsLoaded || GameMain.SoundManager == null) { return; }
            soundsLoaded = true;
            string claimDir = Path.Combine(Plugin.Package.Dir, "jobgear", "supplycrate");
            string confirmDir = Path.Combine(Plugin.Package.Dir, "electricity", "sound");
            if (ResolveSoundPath(claimDir, "open.ogg") is { } claimPath)
            {
                claimSound = GameMain.SoundManager.LoadSound(claimPath);
            }
            if (ResolveSoundPath(confirmDir, "contract_confirm.ogg") is { } confirmPath)
            {
                confirmSound = GameMain.SoundManager.LoadSound(confirmPath);
            }
        }
        catch
        {
            // Ignore audio loading errors in headless or muted environments.
        }
    }

    private static void PlayContractSound(bool isConfirm)
    {
        try
        {
            EnsureSoundsLoaded();
            var sound = isConfirm ? confirmSound : claimSound;
            if (sound != null)
            {
                if (sound.Loading)
                {
                    pendingSoundIsConfirm = isConfirm;
                    return;
                }
                sound.Play(null, 0.75f, 1.0f);
            }
            else
            {
                SoundPlayer.PlayUISound(GUISoundType.Select);
            }
        }
        catch
        {
            // Ignore audio playback errors in headless or muted environments.
        }
    }

    internal static Sprite? GetTierIcon(ContractTier tier)
    {
        if (tier.IconTexture.Length == 0) { return null; }
        string cacheKey = tier.IconTexture + "|" + tier.IconRect;
        if (tierSprites.TryGetValue(cacheKey, out var cached)) { return cached; }
        string path = ContentPath.FromRaw(Plugin.Package, tier.IconTexture).Value;
        Sprite? sprite = null;
        if (File.Exists(path))
        {
            Rectangle? rect = tier.IconRect.Length > 0 ? XMLExtensions.ParseRect(tier.IconRect, true) : null;
            sprite = new Sprite(path, rect);
        }
        tierSprites[cacheKey] = sprite;
        return sprite;
    }

    static partial void ClearSide()
    {
        CloseContractDialog();
        DraftSelection.Clear();
        hasSyncedSetting = false;
        pendingSoundIsConfirm = null;
    }

    static partial void DisposeSide()
    {
        ClearSide();
        BlitzkriegClockHud.DisposeGraphics();
        contractConsole?.DeregisterCommand("dda_contract_ui");
        contractConsole = null;
        claimSound?.Dispose();
        confirmSound?.Dispose();
        claimSound = null;
        confirmSound = null;
        soundsLoaded = false;
        foreach (var sprite in tierSprites.Values) { sprite?.Remove(); }
        tierSprites.Clear();
    }
}
