using System.Xml.Linq;
using Microsoft.Xna.Framework.Graphics;
using Microsoft.Xna.Framework.Input;

namespace DeepDivingArmory.Quests;

public static partial class QuestRuntime
{
    internal const TabMenu.InfoFrameTab QuestTab = (TabMenu.InfoFrameTab)0x4441;
    internal static string? Tracked;
    private static readonly Dictionary<string, Sprite?> portraits = [];
    private static Sprite? headsetIndicatorSprite;
    private static string? trackedCampaignKey;
    private static bool isDisposing;
    private static QuestPanel? tabPanel, dialoguePanel;
    private static ContractPanel? tabContractPanel;
    private static GUIFrame? tabHost, tabContent;
    private static GUIButton? questsSubTab, contractsSubTab;
    private static bool showContractsSubTab;
    private static GUIMessageBox? dialog;
    private static GUIButton? tabButton;
    private static (GUIMessageBox Box, ushort ActionId, Character Speaker, int[] OpenOptions)? conversation;
    private static TabMenu? menu;
    private static GUILayoutGroup? sidebar;
    private static Point originalSidebarMax;
    private static GUIFrame? readyBadge;
    private static GUITextBlock? readyNumber;
    private static UISprite? tabIcon;
    private static int badgeRevision = -1;
    private static string? badgeRound;
    private static GUIImage? questNotification;
    private static GUIButton? boundTabMenuButton;
    private static int notifRevision = -1;
    private static string? notifRound;
    private static bool hasReadyQuest;
    private static readonly System.Reflection.FieldInfo? TabMenuButtonField = AccessTools.Field(typeof(GameSession), "tabMenuButton");
    private static ushort dialogueSpeaker;
    private static IDebugConsole? console;
    private static readonly Color IndicatorGreen = new(98, 224, 126);
    private static readonly Action<Character, Character> DirectInteractHandler = OnDirectInteract;
    private static readonly Dictionary<string, LocalizedString> indicatorLabels = [];
    private static LocalizedString? directInteractPrompt;
    private static float bindInteractTimer;

    static partial void RegisterSide(ISimpleHookService hooks)
    {
        hooks.RegisterHook<PluginHandleEscapeKeyDelegate>(HandleEscape);
        Plugin.Network.RegisterHandler<NetworkHeader, QuestSnapshot>(NetworkHeader.QuestState, Receive);
        Plugin.Network.RegisterHandler<NetworkHeader, QuestNotice>(NetworkHeader.QuestNotice, ReceiveNotice);
        console = PluginServiceProvider.GetService<IDebugConsole>();
        console.RegisterCommand("dda_quest_ui", "dda_quest_ui", CommandFlags.DoNotRelayToServer, _ => OpenGlobal());
        console.RegisterCommand("dda_quest_npc", "dda_quest_npc <npcId>", CommandFlags.DoNotRelayToServer, args =>
        {
            if (args.Length == 1 && Rules.Npcs.TryGetValue(args[0], out var npc))
            { OpenDialogue(npc, 0, true); }
            else { console.NewMessage("dda_quest_npc <" + string.Join(" | ", Rules.Npcs.Keys) + ">"); }
        }, () => [Rules.Npcs.Keys.ToArray()]);
        console.RegisterCommand("dda_quest_debug", "dda_quest_debug [on|strict|all|trust <n>|reset|off]", CommandFlags.DoNotRelayToServer,
            args => console.NewMessage(DebugCommand(args)), () => [["on", "strict", "all", "trust", "reset", "off"]]);
    }

    internal static Sprite? HandshakeIcon()
        => TalentPrefab.TalentPrefabs.TryGet("peerlearning".ToIdentifier(), out var tp) ? tp.Icon : null;

    private static Sprite? HeadsetIndicatorIcon()
    {
        if (headsetIndicatorSprite == null)
        {
            headsetIndicatorSprite = new Sprite(new ContentXElement(Plugin.Package, new XElement("Sprite",
                new XAttribute("texture", "Content/UI/MainIconsAtlas.png"),
                new XAttribute("sourcerect", "386,130,124,124"),
                new XAttribute("origin", "0.5,0.5"))));
        }
        headsetIndicatorSprite.EnsureLazyLoaded();
        if (headsetIndicatorSprite.Texture is not { IsDisposed: false })
        {
            headsetIndicatorSprite.Remove();
            headsetIndicatorSprite = null;
        }
        return headsetIndicatorSprite;
    }

    private static string? CurrentCampaignKey()
    {
        if (GameMain.GameSession?.Campaign == null) { return null; }
        return GameMain.IsSingleplayer
            ? "sp:" + (GameMain.GameSession.DataPath.SavePath ?? "")
            : "mp:" + (GameMain.Client?.ServerName ?? "");
    }

    internal static Sprite? Portrait(Publisher npc)
    {
        if (portraits.TryGetValue(npc.Id, out var sprite)) { return sprite; }
        string path = ContentPath.FromRaw(Plugin.Package, npc.Texture).Value;
        if (npc.Texture.Length > 0 && File.Exists(path))
        { sprite = new Sprite(path, npc.SourceRect.Length > 0 ? XMLExtensions.ParseRect(npc.SourceRect, true) : (Rectangle?)null); }
        portraits[npc.Id] = sprite;
        return sprite;
    }

    private static void Receive(QuestSnapshot snapshot)
    {
        if (GameMain.GameSession?.Campaign == null || string.IsNullOrEmpty(snapshot.Round) ||
            (Round == snapshot.Round && snapshot.Revision < Revision)) { return; }
        if (snapshot.Declined) { Declined(); }
        string? campaignKey = CurrentCampaignKey();
        if (campaignKey != null && trackedCampaignKey != null && !string.Equals(trackedCampaignKey, campaignKey, StringComparison.Ordinal))
        {
            Tracked = null;
        }
        trackedCampaignKey = campaignKey;
        State = QuestState.Read(snapshot.State);
        Round = snapshot.Round;
        Revision = snapshot.Revision;
        if (Tracked != null && !State.Active.ContainsKey(Tracked)) { Tracked = null; }
    }

    internal static void Request(QuestAction action, string quest, ushort speaker, bool preview, string objectiveId = "")
    {
        var req = new QuestRequest((byte)action, quest, speaker, Round, Revision, objectiveId);
        if (GameMain.IsSingleplayer)
        {
            if (!Handle(req, Character.Controlled, preview)) { Declined(); }
        }
        else if (GameMain.Client != null) { Plugin.Network.Send(NetworkHeader.QuestRequest, req); }
    }

    private static void Declined() => GUI.AddMessage(QuestPanel.Text.Ui("denied"), GUIStyle.Orange);

    private static void ReceiveNotice(QuestNotice notice)
    {
        if (GameMain.GameSession?.Campaign == null) { return; }
        if (!string.IsNullOrEmpty(notice.Key))
        {
            Color color = (QuestNoticeTone)notice.Tone switch
            {
                QuestNoticeTone.Cyan => QuestStyle.Cyan,
                QuestNoticeTone.Orange => GUIStyle.Orange,
                _ => GUIStyle.Green
            };
            string message = QuestPanel.Text.Ui(notice.Key);
            if (!string.IsNullOrEmpty(notice.Arg))
            {
                message = message.Replace("[npc]", QuestPanel.Text.Npc(notice.Arg, "name"));
            }
            GUI.AddMessage(message, color);
        }
        if (!string.IsNullOrEmpty(notice.SoundTag))
        {
            SoundPlayer.GetSound(notice.SoundTag)?.Play();
        }
    }

    static partial void NotifyUi(string key, QuestNoticeTone tone, Client? target, string arg)
    {
        if (string.IsNullOrEmpty(key)) { return; }
        ReceiveNotice(new QuestNotice(key, (byte)tone, string.Empty, arg));
    }

    static partial void PlayQuestSound(string soundTag, Client? target)
    {
        if (string.IsNullOrEmpty(soundTag)) { return; }
        ReceiveNotice(new QuestNotice(string.Empty, 0, soundTag));
    }

    static partial void StartSide()
    {
        string? campaignKey = CurrentCampaignKey();
        if (campaignKey == null || (trackedCampaignKey != null && !string.Equals(trackedCampaignKey, campaignKey, StringComparison.Ordinal)))
        {
            Tracked = null;
        }
        trackedCampaignKey = campaignKey;
        if (GameMain.IsMultiplayer) { Request(QuestAction.Sync, "", 0, false); }
    }

    static partial void Publish()
    {
        if (Tracked != null && !State.Active.ContainsKey(Tracked)) { Tracked = null; }
    }

    static partial void UpdateSide()
    {
        if (Screen.Selected == GameMain.MainMenuScreen || Screen.Selected == GameMain.NetLobbyScreen)
        {
            Tracked = null;
            trackedCampaignKey = null;
        }
        if (Screen.Selected == GameMain.GameScreen && GameMain.GameSession?.Campaign != null)
        {
            bindInteractTimer -= (float)Timing.Step;
            if (bindInteractTimer <= 0f)
            {
                bindInteractTimer = 0.25f;
                BindDirectInteract();
            }
            UpdateTabNotification();
        }
        else if (questNotification != null)
        {
            questNotification.Visible = false;
        }
        if (dialog != null && (dialog.Closed || !GUIMessageBox.MessageBoxes.Contains(dialog) ||
            (dialogueSpeaker != 0 && (Entity.FindEntityByID(dialogueSpeaker) is not Character npc ||
                npc.IsDead || !InReach(Character.Controlled, npc))))) { CloseDialogue(); }
        if (conversation is { } c && (c.Box.Closed || !GUIMessageBox.MessageBoxes.Contains(c.Box))) { conversation = null; }
        if (!DebugConsole.IsOpen && !GUI.PauseMenuOpen && !GUI.SettingsMenuOpen && PlayerInput.SecondaryMouseButtonClicked())
        {
            if (tabContractPanel != null && GameSession.IsTabMenuOpen && TabMenu.SelectedTab == QuestTab)
            {
                tabContractPanel.TryCloseModal();
            }
        }
        if (Screen.Selected == GameMain.GameScreen && GameMain.GameSession != null && !DebugConsole.IsOpen &&
            GUI.KeyboardDispatcher?.Subscriber is not GUITextBox && !GUI.PauseMenuOpen &&
            PluginSettings.GetKey("QuestMenu", Keys.J).IsHit())
        {
            if (dialog != null) { CloseDialogue(); }
            else if (GameSession.IsTabMenuOpen && TabMenu.SelectedTab == QuestTab) { GameMain.GameSession.ToggleTabMenu(); }
            else if (!GUI.InputBlockingMenuOpen || GameSession.IsTabMenuOpen) { OpenGlobal(); }
        }
    }

    private static void OpenGlobal()
    {
        if (GameMain.GameSession is not { } session) { return; }
        CloseDialogue();
        if (!GameSession.IsTabMenuOpen) { session.ToggleTabMenu(); }
        if (GameSession.TabMenuInstance is { } tabs) { tabs.SelectInfoFrameTab(QuestTab); }
        else { OpenDialogue(null, 0, false); }
    }

    private static bool HandleEscape()
    {
        if (ContractRuntime.HandleContractEscape(tabContractPanel)) { return true; }
        if (dialog == null || DebugConsole.IsOpen || GUI.PauseMenuOpen || GUI.SettingsMenuOpen) { return false; }
        CloseDialogue();
        return true;
    }

    private static void OpenDialogue(Publisher? npc, ushort entity, bool preview)
    {
        CloseDialogue();
        var windowSize = new Vector2(.84f, .80f);
        dialog = new GUIMessageBox("", "", Array.Empty<LocalizedString>(), relativeSize: windowSize);
        dialog.InnerFrame.ClearChildren();
        dialog.InnerFrame.RectTransform.Resize(windowSize);
        var area = new GUIFrame(new RectTransform(new Vector2(1f, .915f), dialog.InnerFrame.RectTransform, Anchor.BottomCenter), style: null);
        new QuestDialogueHeader(new RectTransform(new Vector2(1f, .085f), dialog.InnerFrame.RectTransform), npc, CloseDialogue);
        dialogueSpeaker = entity;
        dialoguePanel = new QuestPanel(area, npc, entity, preview);
        if (GameMain.IsMultiplayer) { Request(QuestAction.Sync, "", 0, false); }
    }

    private static void CloseDialogue()
    {
        dialoguePanel?.Close();
        dialoguePanel = null;
        if (dialog != null)
        {
            dialog.InnerFrame.ClearChildren();
            dialog.Close();
            dialog.RectTransform.Parent = null;
            dialog = null;
        }
        dialogueSpeaker = 0;
    }

    internal static void AddTab(TabMenu tabs, TabMenu.InfoFrameTab selected)
    {
        var bar = tabs.tabButtons.FirstOrDefault()?.Parent as GUILayoutGroup;
        // Keep the outgoing tab button intact for the current frame's draw when CreateInfoFrame replaces the sidebar.
        ReleaseTab(detach: bar != null && ReferenceEquals(sidebar, bar));
        menu = tabs;
        if (selected == QuestTab)
        {
            int vanillaWidth = bar == null ? 0 : Math.Min(bar.Rect.Width,
                QuestLayout.SidebarLimit(bar.Rect.Height, bar.CountChildren + 1, bar.AbsoluteSpacing));
            var horizontal = bar?.Parent as GUILayoutGroup;
            var innerHost = tabs.infoFrameHolder.Parent as GUILayoutGroup;
            int vanillaGap = bar != null && innerHost != null ? Math.Max(0, innerHost.Rect.Left - bar.Rect.Right) : 0;
            int vanillaMarginX = horizontal == null ? 0 : Math.Max(0, horizontal.Rect.Left - tabs.contentFrame.Rect.Left);
            int vanillaMarginY = horizontal == null ? 0 : Math.Max(0, horizontal.Rect.Top - tabs.contentFrame.Rect.Top);
            tabs.contentFrame.RectTransform.Resize(new Vector2(.85f, .79f));
            if (bar != null && vanillaWidth > 0 && horizontal != null)
            {
                int cw = Math.Max(1, tabs.contentFrame.Rect.Width), ch = Math.Max(1, tabs.contentFrame.Rect.Height);
                horizontal.RectTransform.RelativeSize = new Vector2(
                    Math.Clamp((cw - 2 * vanillaMarginX) / (float)cw, 0.5f, 1f),
                    Math.Clamp((ch - 2 * vanillaMarginY) / (float)ch, 0.5f, 1f));
                // Keep outer margins and sidebar-to-list gap consistent with vanilla tabs despite the wider frame.
                horizontal.RelativeSpacing = 0f;
                horizontal.AbsoluteSpacing = Math.Max(2, vanillaGap / 2);
                int width = Math.Max(1, horizontal.Rect.Width);
                bar.RectTransform.RelativeSize = new Vector2((float)vanillaWidth / width, bar.RectTransform.RelativeSize.Y);
                bar.RectTransform.MinSize = new Point(vanillaWidth, bar.RectTransform.MinSize.Y);
                bar.RectTransform.MaxSize = new Point(vanillaWidth, bar.RectTransform.MaxSize.Y);
                if (innerHost != null)
                {
                    innerHost.RectTransform.RelativeSize = new Vector2(
                        Math.Max(0.1f, (width - vanillaWidth - horizontal.AbsoluteSpacing) / (float)width),
                        innerHost.RectTransform.RelativeSize.Y);
                }
                horizontal.Recalculate();
            }
            if (innerHost != null)
            {
                foreach (var sibling in innerHost.Children.Where(c => c != tabs.infoFrameHolder))
                {
                    sibling.Visible = false;
                    sibling.IgnoreLayoutGroups = true;
                }
                tabs.infoFrameHolder.RectTransform.RelativeSize = Vector2.One;
                tabs.infoFrameHolder.RectTransform.Resize(innerHost.Rect.Size);
                innerHost.Recalculate();
            }
            else
            {
                tabs.infoFrameHolder.RectTransform.Resize(new Point(tabs.infoFrameHolder.Parent.Rect.Width, tabs.infoFrameHolder.Rect.Height));
            }
        }
        if (bar == null) { return; }
        tabIcon ??= new UISprite(new ContentXElement(Plugin.Package, new XElement("Sprite",
            new XAttribute("texture", "%ModDir%/Quests/quest-tab.png"),
            new XAttribute("sourcerect", "0,0,65,65"), new XAttribute("origin", "0.5,0.5"),
            new XAttribute("maintainaspectratio", true), new XAttribute("tile", false))));
        AttachSidebar(bar, selected == QuestTab, () => tabs.SelectInfoFrameTab(QuestTab), tabIcon);
        tabs.tabButtons.Add(tabButton!);
    }

    private static void AttachSidebar(GUILayoutGroup bar, bool selected, Action click, UISprite? icon)
    {
        sidebar = bar;
        originalSidebarMax = bar.RectTransform.MaxSize;
        tabButton = new GUIButton(new RectTransform(Vector2.One, bar.RectTransform, scaleBasis: ScaleBasis.BothWidth),
            style: "InfoFrameTabButton.Mission")
        {
            UserData = QuestTab, ToolTip = QuestPanel.Text.Ui("tab"), Selected = selected,
            OnClicked = (_, _) => { click(); return true; }
        };
        if (icon != null) { tabButton.Frame.sprites = new() { [GUIComponent.ComponentState.None] = [icon] }; }
        readyBadge = new GUIFrame(new RectTransform(new Vector2(.39f, .33f), tabButton.RectTransform, Anchor.TopRight), style: null)
            { Color = QuestStyle.Green, HoverColor = QuestStyle.Green, SelectedColor = QuestStyle.Green,
              PressedColor = QuestStyle.Green, OutlineColor = QuestStyle.Deep, OutlineThickness = 1, CanBeFocused = false };
        readyNumber = new GUITextBlock(new RectTransform(Vector2.One, readyBadge.RectTransform), "",
            textColor: QuestStyle.Deep, font: GUIStyle.SmallFont, textAlignment: Alignment.Center)
            { Padding = Vector4.Zero, AutoScaleHorizontal = true, AutoScaleVertical = true, CanBeFocused = false };
        tabButton.OnAddedToGUIUpdateList += RefreshSidebar;
        bar.Recalculate();
        RefreshSidebar(tabButton);
    }

    private static void RefreshSidebar(GUIComponent button)
    {
        if (sidebar == null) { return; }
        int limit = QuestLayout.SidebarLimit(sidebar.Rect.Height, sidebar.CountChildren, sidebar.AbsoluteSpacing);
        var max = new Point(Math.Min(originalSidebarMax.X, limit), originalSidebarMax.Y);
        if (sidebar.RectTransform.MaxSize != max)
        {
            sidebar.RectTransform.MaxSize = max;
            sidebar.Recalculate();
        }
        if (badgeRevision == Revision && badgeRound == Round) { return; }
        badgeRevision = Revision;
        badgeRound = Round;
        int ready = Rules.Quests.Values.Count(q => State.Status(Rules, q) == QuestStatus.Ready);
        readyNumber!.Text = ready.ToString();
        readyBadge!.Visible = ready > 0;
    }

    internal static void ShowTab(TabMenu tabs, TabMenu.InfoFrameTab selected)
    {
        if (selected != QuestTab) { return; }
        tabHost = new GUIFrame(new RectTransform(Vector2.One, tabs.infoFrameHolder.RectTransform), style: null)
        {
            Color = QuestStyle.Deep
        };
        int hostW = Math.Max(1, tabs.infoFrameHolder.Rect.Width);
        int hostH = Math.Max(1, tabs.infoFrameHolder.Rect.Height);
        int barH = Math.Clamp(GUI.IntScale(34), 24, Math.Max(24, hostH / 10));
        int p = Math.Max(4, GUI.IntScale(8));
        var switchBar = new GUIFrame(
            new RectTransform(new Point(hostW, barH), tabHost.RectTransform, isFixedSize: true), style: null)
        {
            Color = QuestStyle.Panel, OutlineColor = QuestStyle.Edge, OutlineThickness = 1
        };
        int btnW = Math.Clamp(GUI.IntScale(150), 90, Math.Max(90, hostW / 3));
        questsSubTab = QuestStyle.Button(switchBar, new(p, 3, btnW, Math.Max(18, barH - 6)),
            ContractRuntime.ContractUi("quests_tab"), () => SwitchSubTab(false));
        contractsSubTab = QuestStyle.Button(switchBar, new(p * 2 + btnW, 3, btnW, Math.Max(18, barH - 6)),
            ContractRuntime.ContractUi("tab"), () => SwitchSubTab(true));

        tabContent = new GUIFrame(
            new RectTransform(new Point(hostW, Math.Max(1, hostH - barH)), tabHost.RectTransform, isFixedSize: true)
            {
                AbsoluteOffset = new Point(0, barH)
            }, style: null)
        {
            Color = QuestStyle.Deep
        };
        SwitchSubTab(showContractsSubTab);
        if (GameMain.IsMultiplayer)
        {
            Request(QuestAction.Sync, "", 0, false);
            ContractRuntime.RequestSync();
        }
    }

    internal static void SwitchSubTab(bool contracts)
    {
        showContractsSubTab = contracts;
        if (tabContent == null) { return; }
        tabPanel?.Close();
        tabPanel = null;
        tabContractPanel?.Close();
        tabContractPanel = null;
        tabContent.ClearChildren();
        if (questsSubTab != null) { QuestStyle.Paint(questsSubTab, !contracts, !contracts ? QuestStyle.Cyan : QuestStyle.Focus, !contracts); }
        if (contractsSubTab != null) { QuestStyle.Paint(contractsSubTab, contracts, contracts ? QuestStyle.Amber : QuestStyle.Focus, contracts); }
        if (contracts)
        {
            tabContractPanel = new ContractPanel(tabContent);
        }
        else
        {
            tabPanel = new QuestPanel(tabContent);
        }
    }

    internal static void ReleaseTab(bool detach = true)
    {
        tabPanel?.Close();
        tabPanel = null;
        tabContractPanel?.Close();
        tabContractPanel = null;
        questsSubTab = null;
        contractsSubTab = null;
        tabContent = null;
        if (tabHost != null)
        {
            tabHost.ClearChildren();
            tabHost.RectTransform.Parent = null;
            tabHost = null;
        }
        if (tabButton != null)
        {
            tabButton.OnAddedToGUIUpdateList -= RefreshSidebar;
            tabButton.OnClicked = null;
            if (detach)
            {
                menu?.tabButtons.Remove(tabButton);
                tabButton.Frame.sprites = null;
                Detach(ref tabButton);
            }
            else { tabButton = null; }
        }
        if (detach && sidebar != null)
        {
            sidebar.RectTransform.MaxSize = originalSidebarMax;
            sidebar.Recalculate();
        }
        sidebar = null;
        readyBadge = null;
        readyNumber = null;
        badgeRevision = -1;
        badgeRound = null;
        menu = null;
    }

    private static void Detach(ref GUIButton? button)
    {
        if (button == null) { return; }
        button.OnClicked = null;
        button.RemoveFromGUIUpdateList();
        button.RectTransform.Parent = null;
        button = null;
    }

    private static ushort? ConversationId(GUIMessageBox box) => box.UserData switch
    {
        Pair<string, ushort> { First: "ConversationAction" } data => data.Second,
        "ConversationAction" => ConversationAction.lastActiveAction?.Identifier,
        _ => null
    };

    internal static void TrackConversation(Character speaker, IEnumerable<string> options, int[] closingOptions,
        ConversationAction? actionInstance, ushort? actionId)
    {
        if (ConversationAction.lastMessageBox is not { Closed: false } box ||
            (actionId ?? actionInstance?.Identifier) is not ushort id || ConversationId(box) != id) { return; }
        if (conversation is { } previous && previous.Box == box && previous.ActionId == id) { return; }
        conversation = null;
        if (Match(speaker) == null) { return; }
        var keys = options.ToArray();
        var indices = closingOptions.Where(i => i >= 0 && i < keys.Length && keys[i] == "dda.quest.dialog.open_contracts").ToArray();
        if (indices.Length > 0) { conversation = (box, id, speaker, indices); }
    }

    internal static void OnOptionClosed(GUIMessageBox box, object option)
    {
        if (conversation is not { } c || c.Box != box) { return; }
        conversation = null;
        if (ConversationId(box) == c.ActionId && option is int index && c.OpenOptions.Contains(index) && Match(c.Speaker) is { } npc)
        { OpenDialogue(npc, c.Speaker.ID, false); }
    }

    private static void OnDirectInteract(Character npc, Character interactor)
    {
        if (interactor != Character.Controlled || interactor.IsDead || interactor.IsIncapacitated ||
            GameMain.GameSession?.Campaign == null || GUI.PauseMenuOpen || DebugConsole.IsOpen)
        {
            return;
        }
        if (Match(npc) is { } publisher && InReach(interactor, npc))
        {
            OpenDialogue(publisher, npc.ID, false);
        }
    }

    private static LocalizedString GetDirectInteractPrompt() =>
        directInteractPrompt ??= TextManager.ParseInputTypes(TextManager.Get("dda.quest.ui.interact").Fallback("[use] 查看委托"));

    private static void BindDirectInteract()
    {
        var prompt = GetDirectInteractPrompt();
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var npc = list[i];
            if (Match(npc) == null) { continue; }
            if (npc.onCustomInteract != DirectInteractHandler)
            {
                npc.SetCustomInteract(DirectInteractHandler, prompt);
            }
        }
    }

    internal static void BindTabNotification(GameSession? session)
    {
        if (session == null || TabMenuButtonField?.GetValue(session) is not GUIButton btn)
        {
            ReleaseTabNotification();
            return;
        }
        if (ReferenceEquals(boundTabMenuButton, btn) && questNotification != null) { return; }
        ReleaseTabNotification();
        boundTabMenuButton = btn;
        questNotification = GameSession.CreateNotificationIcon(btn);
        questNotification.Visible = false;
        notifRevision = -1;
        notifRound = null;
        UpdateTabNotification();
    }

    private static void UpdateTabNotification()
    {
        if (GameMain.GameSession is not { Campaign: not null } session)
        {
            if (questNotification != null) { questNotification.Visible = false; }
            return;
        }
        if (boundTabMenuButton == null || questNotification == null)
        {
            if (TabMenuButtonField?.GetValue(session) is GUIButton btn)
            {
                boundTabMenuButton = btn;
                questNotification = GameSession.CreateNotificationIcon(btn);
                questNotification.Visible = false;
                notifRevision = -1;
                notifRound = null;
            }
            else { return; }
        }
        if (notifRevision != Revision || notifRound != Round)
        {
            notifRevision = Revision;
            notifRound = Round;
            hasReadyQuest = Rules.Quests.Values.Any(q => State.Status(Rules, q) == QuestStatus.Ready);
        }
        bool show = hasReadyQuest && !GUI.DisableHUD;
        if (show && !questNotification.Visible)
        {
            questNotification.Pulsate(Vector2.One, Vector2.One * 2f, 1.0f);
        }
        questNotification.Visible = show;
    }

    private static void ReleaseTabNotification()
    {
        if (questNotification != null)
        {
            questNotification.Visible = false;
            questNotification.RemoveFromGUIUpdateList();
            questNotification.RectTransform.Parent = null;
            questNotification = null;
        }
        boundTabMenuButton = null;
        notifRevision = -1;
        notifRound = null;
        hasReadyQuest = false;
    }

    internal static void DrawPublisherIndicators(SpriteBatch spriteBatch, Character character, Camera cam)
    {
        if (GUI.DisableHUD || character != Character.Controlled || GameMain.GameSession?.Campaign == null ||
            Screen.Selected != GameMain.GameScreen || GUI.PauseMenuOpen || GameSession.IsTabMenuOpen ||
            dialog != null || CharacterHUD.IsCampaignInterfaceOpen)
        {
            return;
        }

        if (HeadsetIndicatorIcon() is not { } headset) { return; }
        var prompt = GetDirectInteractPrompt();
        var list = Character.CharacterList;
        for (int i = 0; i < list.Count; i++)
        {
            var npc = list[i];
            if (Match(npc) is not { } publisher || npc.IsIncapacitated) { continue; }
            if (npc.onCustomInteract != DirectInteractHandler)
            {
                npc.SetCustomInteract(DirectInteractHandler, prompt);
            }
            // 原版已有头顶/追踪图标时不重复绘制。
            if (npc.CampaignInteractionType != CampaignMode.InteractionType.None) { continue; }

            float hideDist = npc.CurrentHull == character.CurrentHull ? 500.0f : 100.0f;
            float dist = Vector2.Distance(character.WorldPosition, npc.WorldPosition);
            if (dist < hideDist)
            {
                if (cam.Zoom > 0.4f)
                {
                    Vector2 headPos = npc.AnimController?.GetLimb(LimbType.Head)?.body?.DrawPosition
                        ?? (npc.DrawPosition + Vector2.UnitY * 100.0f);
                    Vector2 screenPos = cam.WorldToScreen(headPos);
                    float iconSize = 34.0f * GUI.Scale;
                    float iconScale = iconSize / MathF.Max(1f, headset.size.X);
                    Vector2 drawPos = screenPos + new Vector2(-28.0f, -46.0f) * GUI.Scale;
                    headset.Draw(spriteBatch, drawPos + Vector2.One, Color.Black * 0.65f, scale: iconScale);
                    headset.Draw(spriteBatch, drawPos, IndicatorGreen, scale: iconScale);
                }
            }
            else
            {
                if (!indicatorLabels.TryGetValue(publisher.Id, out var label))
                {
                    label = QuestPanel.Text.Npc(publisher.Id, "name");
                    indicatorLabels[publisher.Id] = label;
                }
                float distFactor = 1.0f - MathUtils.InverseLerp(1000.0f, 3000.0f, dist);
                float alpha = MathHelper.Lerp(0.45f, 1.0f, distFactor);
                GUI.DrawIndicator(
                    spriteBatch,
                    npc.DrawPosition,
                    cam,
                    new Range<float>(hideDist, float.PositiveInfinity),
                    headset,
                    IndicatorGreen * alpha,
                    scaleMultiplier: 0.56f,
                    label: label);
            }
        }
    }

    static partial void ClearSide()
    {
        ReleaseTabNotification();
        directInteractPrompt = null;
        indicatorLabels.Clear();
        bindInteractTimer = 0f;
        ReleaseTrackedHud();
        CloseDialogue();
        ReleaseTab();
        if (TabMenu.SelectedTab == QuestTab)
        {
            if (GameSession.IsTabMenuOpen && GameSession.TabMenuInstance is { } tabs)
            {
                tabs.SelectInfoFrameTab(TabMenu.InfoFrameTab.Crew);
                ReleaseTab();
            }
            else { TabMenu.SelectedTab = TabMenu.InfoFrameTab.Crew; }
        }
        conversation = null;
        foreach (var sprite in portraits.Values) { sprite?.Remove(); }
        portraits.Clear();
        headsetIndicatorSprite?.Remove();
        headsetIndicatorSprite = null;
        tabIcon?.Sprite.Remove();
        tabIcon = null;
        // 跨巡回进入下一关时保留当前战役的追踪委托；仅在回主菜单/大厅、切存档、提交/放弃或插件卸载时清空。
        if (isDisposing || Screen.Selected == GameMain.MainMenuScreen || Screen.Selected == GameMain.NetLobbyScreen)
        {
            Tracked = null;
            trackedCampaignKey = null;
        }
    }

    static partial void DisposeSide()
    {
        isDisposing = true;
        ClearSide();
        isDisposing = false;
        console?.DeregisterCommand("dda_quest_ui");
        console?.DeregisterCommand("dda_quest_npc");
        console?.DeregisterCommand("dda_quest_debug");
        console = null;
    }
}

[HarmonyPatch]
internal static class QuestEntrances
{
    [HarmonyPostfix, HarmonyPatch(typeof(GameScreen), nameof(GameScreen.AddToGUIUpdateList))]
    private static void Hud() => QuestRuntime.CollectTrackedHud();
    [HarmonyPostfix, HarmonyPatch(typeof(CharacterHUD), nameof(CharacterHUD.Draw))]
    private static void PublisherIndicators(SpriteBatch spriteBatch, Character character, Camera cam)
        => QuestRuntime.DrawPublisherIndicators(spriteBatch, character, cam);
    [HarmonyPostfix, HarmonyPatch(typeof(GameSession), "CreateTopLeftButtons")]
    private static void TopLeftButtons(GameSession __instance) => QuestRuntime.BindTabNotification(__instance);
    // Elevate the quest tab above order-0 HUD elements such as the bottom-right health bar.
    [HarmonyPrefix, HarmonyPatch(typeof(TabMenu), nameof(TabMenu.AddToGUIUpdateList))]
    private static bool TabLayer(TabMenu __instance)
    {
        if (TabMenu.SelectedTab != QuestRuntime.QuestTab) { return true; }
        __instance.infoFrame?.AddToGUIUpdateList(order: 1);
        NetLobbyScreen.JobInfoFrame?.AddToGUIUpdateList(order: 1);
        return false;
    }
    [HarmonyPostfix, HarmonyPatch(typeof(TabMenu), nameof(TabMenu.CreateInfoFrame))]
    private static void Added(TabMenu __instance, TabMenu.InfoFrameTab selectedTab) => QuestRuntime.AddTab(__instance, selectedTab);
    [HarmonyPostfix, HarmonyPatch(typeof(TabMenu), nameof(TabMenu.SelectInfoFrameTab))]
    private static void Selected(TabMenu __instance, TabMenu.InfoFrameTab selectedTab) => QuestRuntime.ShowTab(__instance, selectedTab);
    // The sidebar is already queued for this frame; let its icon disappear with the native buttons.
    [HarmonyPrefix, HarmonyPatch(typeof(TabMenu), nameof(TabMenu.OnClose))]
    private static void Closed() => QuestRuntime.ReleaseTab(detach: false);
    [HarmonyPostfix, HarmonyPatch(typeof(ConversationAction), nameof(ConversationAction.CreateDialog),
        [typeof(LocalizedString), typeof(Character), typeof(IEnumerable<string>), typeof(int[]), typeof(string),
         typeof(ConversationAction), typeof(ushort?), typeof(bool), typeof(ConversationAction.DialogTypes), typeof(bool), typeof(bool)])]
    private static void Conversation(Character speaker, IEnumerable<string> options, int[] closingOptions, ConversationAction? actionInstance, ushort? actionId)
        => QuestRuntime.TrackConversation(speaker, options, closingOptions, actionInstance, actionId);
    // Vanilla binds this overload to closing options after selecting locally or sending the network response.
    [HarmonyPostfix, HarmonyPatch(typeof(GUIMessageBox), nameof(GUIMessageBox.Close), [typeof(GUIButton), typeof(object)])]
    private static void OptionClosed(GUIMessageBox __instance, object obj) => QuestRuntime.OnOptionClosed(__instance, obj);
}
