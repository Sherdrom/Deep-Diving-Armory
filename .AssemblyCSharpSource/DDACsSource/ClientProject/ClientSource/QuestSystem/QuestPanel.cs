using Microsoft.Xna.Framework.Graphics;
using static DeepDivingArmory.Quests.QuestStyle;

namespace DeepDivingArmory.Quests;

internal sealed partial class QuestPanel : GUIFrame
{
    internal static readonly QuestText Text = new(key => TextManager.Get(key).Fallback("").Value,
        id => ItemPrefab.FindByIdentifier(id.ToIdentifier())?.Name.Value ?? id,
        id => MissionPrefab.Prefabs.TryGet(id.ToIdentifier(), out var prefab) && prefab != null ? prefab.Name.Value : id);
    private readonly Publisher? publisher;
    private readonly ushort speaker;
    private readonly bool preview;
    private QuestLayout layout = null!;
    private GUIFrame header = null!, actions = null!, publisherRow = null!;
    private GUIListBox list = null!, body = null!;
    private GUITextBlock summary = null!, readySummary = null!;
    private static readonly string[] StatusKeys = ["all", "ready", "archived"];
    private static readonly string[] CatKeys = ["cat_all", "cat_main", "cat_side", "cat_repeat"];
    private static readonly Color[] StatusAccents = [Focus, Green, Sub];
    private static readonly Color[] CatAccents = [Focus, Amber, Cyan, Copper];
    private GUIButton[] statusTabs = [];
    private GUITextBlock[] statusLabels = [], statusCountLabels = [];
    private GUIFrame[] statusCountBgs = [], statusBars = [];
    private GUIButton catTrigger = null!, catOverlay = null!;
    private GUIFrame catMenu = null!, catBar = null!, catCountBg = null!;
    private GUITextBlock catLabel = null!, catCountLabel = null!;
    private GUIButton[] catItems = [];
    private GUITextBlock[] catItemLabels = [], catItemCounts = [];
    private GUIFrame[] catItemCountBgs = [];
    private bool catOpen;
    private string? selected, npcFilter, lastRound, lastTracked;
    private int statusFilter, catFilter, publisherPage, cardWidth, sectionWidth, revision = -1;
    private long lastMarks = -1;
    private bool listDirty = true, detailDirty = true, canAct;
    private Point size;
    private float scale;

    internal QuestPanel(GUIComponent parent, Publisher? publisher = null, ushort speaker = 0, bool preview = false)
        : base(new RectTransform(Vector2.One, parent.RectTransform), style: null)
    {
        selected = QuestRuntime.Tracked;
        this.publisher = publisher;
        this.speaker = speaker;
        this.preview = preview;
        Color = Deep;
        Refresh();
    }

    private static GUIListBox Scroll(GUIComponent parent, Box box)
    {
        var scroll = new GUIListBox(At(parent, box), style: null)
        {
            AutoHideScrollBar = true, KeepSpaceForScrollBar = false, ScrollBarVisible = false,
            Spacing = Math.Max(2, GUI.IntScale(6)), CurrentSelectMode = GUIListBox.SelectMode.None
        };
        scroll.ContentBackground.Color = Deep;
        scroll.Padding = Vector4.Zero;
        scroll.UpdateDimensions();
        return scroll;
    }

    private static void FillScroll(GUIListBox scroll, Action populate)
    {
        float position = scroll.BarScroll;
        // Measure at full width first: a wrapped paragraph can otherwise keep an unnecessary scrollbar visible.
        scroll.ScrollBarVisible = false;
        scroll.UpdateDimensions();
        scroll.Content.ClearChildren();
        populate();
        scroll.UpdateScrollBarSize();
        if (scroll.BarSize < 1)
        {
            scroll.ScrollBarVisible = true;
            scroll.UpdateDimensions();
            scroll.Content.ClearChildren();
            populate();
            scroll.UpdateScrollBarSize();
        }
        scroll.ScrollBar.Enabled = scroll.ScrollBarVisible;
        scroll.BarScroll = scroll.ScrollBarVisible ? position : 0;
    }

    public override void AddToGUIUpdateList(bool ignoreChildren = false, int order = 0)
    {
        Refresh();
        base.AddToGUIUpdateList(ignoreChildren, order);
    }

    internal void Refresh()
    {
        if (size != Rect.Size || scale != GUI.Scale)
        {
            size = Rect.Size;
            scale = GUI.Scale;
            layout = new QuestLayout(size.X, size.Y, scale);
            ClearChildren();
            Surface(this, layout.Left, Panel, Edge, inner: true);
            Surface(this, layout.Right, Panel, Edge, inner: true);
            publisherRow = Surface(this, layout.Publisher, Panel);
            list = Scroll(this, layout.List);
            var foot = Surface(this, layout.Summary, Tile, Edge);
            int p = layout.Padding, half = foot.Rect.Width / 2;
            summary = Label(foot, new(p, 0, half - p, foot.Rect.Height), "", Sub);
            readySummary = Label(foot, new(half, 0, foot.Rect.Width - half - p, foot.Rect.Height), "", Dim, align: Alignment.CenterRight);
            header = Surface(this, layout.Header, Tile, Edge, inner: true);
            body = Scroll(this, layout.Body);
            actions = Surface(this, layout.Actions, Panel);
            catOpen = false;
            BuildFilters();
            listDirty = true;
        }
        if (revision != QuestRuntime.Revision || lastRound != QuestRuntime.Round || lastTracked != QuestRuntime.Tracked)
        {
            revision = QuestRuntime.Revision;
            lastRound = QuestRuntime.Round;
            lastTracked = QuestRuntime.Tracked;
            listDirty = true;
        }
        if (listDirty || cardWidth != list.Content.Rect.Width)
        {
            detailDirty |= listDirty;
            RefreshList();
            cardWidth = list.Content.Rect.Width;
            listDirty = false;
        }
        bool allowed = QuestRuntime.Round.Length > 0 && Character.Controlled is { IsDead: false, IsIncapacitated: false } &&
            (!preview || GameMain.IsSingleplayer);
        if (canAct != allowed) { canAct = allowed; detailDirty = true; }
        if (selected != null && QuestRuntime.State.Active.ContainsKey(selected) &&
            QuestRuntime.Rules.Quests.TryGetValue(selected, out var selQ) &&
            selQ.Objectives.Any(o => o.Type == ObjectiveType.DeliverMarks) &&
            GameMain.GameSession?.Campaign is { } camp)
        {
            long marks = QuestRuntime.GetAvailableMarks(camp, Character.Controlled);
            if (marks != lastMarks)
            {
                lastMarks = marks;
                detailDirty = true;
            }
        }
        if (detailDirty || sectionWidth != body.Content.Rect.Width)
        {
            RefreshDetail();
            sectionWidth = body.Content.Rect.Width;
            detailDirty = false;
        }
    }

    private static QuestStatus Status(Quest q) => QuestRuntime.State.Status(QuestRuntime.Rules, q);
    private static string StatusText(QuestStatus s) => Text.Ui(s.ToString().ToLowerInvariant());
    private static string Title(string id) => (QuestRuntime.Tracked == id ? "★ " : "") + Text.Title(id);
    private static string Fit(string value, GUIFont font, int width)
    {
        string plain = QuestRichText.Plain(value);
        if (Measure(plain, font) <= width) { return value; }
        string limited = ToolBox.LimitString(plain, font, width).Value;
        if (value.IndexOf('‖') < 0) { return limited; }
        bool ellipsis = limited.EndsWith("...", StringComparison.Ordinal);
        int keep = Math.Max(0, limited.Length - (ellipsis ? 3 : 0));
        return QuestRichText.Truncate(value, keep, ellipsis);
    }

    private static bool IsTrustGatedLocked(Quest q, QuestStatus status)
    {
        if (status != QuestStatus.Locked) { return false; }
        var state = QuestRuntime.State;
        if (!q.Trust.Any(t => state.Trust.GetValueOrDefault(t.Npc) < t.Count)) { return false; }
        return state.IsUnlocked(QuestRuntime.Rules, q) && q.Requires.All(state.Completed.Contains);
    }

    private static bool IsVisibleLocked(Quest q, QuestStatus status)
        => IsTrustGatedLocked(q, status) || IsMapGatedLocked(q, status);

    private static TrustRequirement? FirstMissingTrust(Quest q)
        => q.Trust.FirstOrDefault(t => QuestRuntime.State.Trust.GetValueOrDefault(t.Npc) < t.Count);

    private static bool IsMapGatedLocked(Quest q, QuestStatus status)
    {
        if (status != QuestStatus.Locked) { return false; }
        var state = QuestRuntime.State;
        bool zoneMissing = q.MinZone > 0 && state.MapZone < q.MinZone;
        bool diffMissing = q.MinDifficulty > 0 && state.LevelDifficulty < q.MinDifficulty;
        if (!zoneMissing && !diffMissing) { return false; }
        return state.IsUnlocked(QuestRuntime.Rules, q) &&
            q.Requires.All(state.Completed.Contains) &&
            q.Trust.All(t => state.Trust.GetValueOrDefault(t.Npc) >= t.Count);
    }

    internal static string ZoneName(int zone)
    {
        var text = TextManager.Get("dda.quest.zone." + zone);
        if (text.Loaded) { return text.Value; }
        return Text.Ui("zone_fallback").Replace("[value]", zone.ToString());
    }

    private void RefreshList()
    {
        var rules = QuestRuntime.Rules;
        var entries = rules.Quests.Values
            .Where(q => QuestRuntime.State.IsNpcUnlocked(rules, q.Npc))
            .Select(q => (Quest: q, Status: Status(q))).ToArray();
        Publishers(entries.Where(e => e.Status == QuestStatus.Ready).Select(e => e.Quest.Npc).ToHashSet());
        string? owner = publisher?.Id ?? npcFilter;
        bool viewingLockedNpc = owner != null && !QuestRuntime.State.IsNpcUnlocked(rules, owner);
        var scoped = viewingLockedNpc ? [] : entries.Where(e => owner == null || e.Quest.Npc == owner).ToArray();
        bool InAll(Quest q, QuestStatus status) => status is QuestStatus.Active or QuestStatus.Ready ||
            ((publisher != null || rules.IsRemoteOnly(q.Npc)) && (status == QuestStatus.Available || IsVisibleLocked(q, status)));
        bool MatchesStatus(Quest q, QuestStatus status, int s) => s switch
        {
            0 => InAll(q, status),
            1 => status == QuestStatus.Ready,
            2 => status == QuestStatus.Completed,
            _ => InAll(q, status)
        };
        bool MatchesCat(Quest q, int c) => c switch
        {
            1 => q.Category == "main",
            2 => q.Category is "side" or "chain",
            3 => q.Category is "repeat" or "bounty",
            _ => true
        };
        int[] statusCounts = Enumerable.Range(0, 3).Select(s => scoped.Count(e => MatchesStatus(e.Quest, e.Status, s) && MatchesCat(e.Quest, catFilter))).ToArray();
        int[] catCounts = Enumerable.Range(0, 4).Select(c => scoped.Count(e => MatchesStatus(e.Quest, e.Status, statusFilter) && MatchesCat(e.Quest, c))).ToArray();
        UpdateFilters(statusCounts, catCounts);
        if (viewingLockedNpc && rules.Npcs.TryGetValue(owner!, out var lockedNpc))
        {
            selected = null;
            body.BarScroll = 0;
            FillScroll(list, () => AddLockedNpcCard(lockedNpc));
            summary.Text = Text.Ui("accepted") + "  0";
            readySummary.Text = Text.Ui("ready") + "  0";
            readySummary.TextColor = Dim;
            return;
        }
        var visible = scoped
            .Where(e => MatchesStatus(e.Quest, e.Status, statusFilter) && MatchesCat(e.Quest, catFilter))
            .OrderBy(e => e.Status == QuestStatus.Locked ? 1 : 0)
            .ToArray();
        if (!visible.Any(e => e.Quest.Id == selected)) { selected = visible.FirstOrDefault().Quest?.Id; body.BarScroll = 0; }
        FillScroll(list, () =>
        {
            foreach (var (quest, status) in visible) { AddCard(quest, status); }
        });
        int activeTotal = scoped.Count(e => e.Status == QuestStatus.Active);
        int readyTotal = scoped.Count(e => e.Status == QuestStatus.Ready);
        summary.Text = Text.Ui("accepted") + "  " + (activeTotal + readyTotal);
        readySummary.Text = Text.Ui("ready") + "  " + readyTotal;
        readySummary.TextColor = readyTotal > 0 ? Green : Dim;
    }

    private static string LockedNpcHint(Publisher npc)
    {
        if (npc.UnlockQuest.Length > 0 && QuestRuntime.Rules.Quests.TryGetValue(npc.UnlockQuest, out var reqQuest))
        {
            return Text.Ui("npc_locked_tip")
                .Replace("[owner]", Text.Npc(reqQuest.Npc, "name"))
                .Replace("[quest]", Text.Title(reqQuest.Id));
        }
        return Text.Ui("locked");
    }

    private bool CanJumpToQuest(Quest q)
    {
        var status = Status(q);
        return status is QuestStatus.Active or QuestStatus.Ready or QuestStatus.Completed ||
            ((publisher != null || QuestRuntime.Rules.IsRemoteOnly(q.Npc)) && (status == QuestStatus.Available || IsVisibleLocked(q, status)));
    }

    private void JumpToQuest(Quest q)
    {
        var status = Status(q);
        statusFilter = status switch
        {
            QuestStatus.Ready => 1,
            QuestStatus.Completed => 2,
            _ => 0
        };
        catFilter = 0;
        SetCatOpen(false);
        npcFilter = q.Npc;
        selected = q.Id;
        body.BarScroll = 0;
        listDirty = true;
    }

    private void BuildFilters()
    {
        int p = layout.Padding;
        // Row 1: 极简下划线标签栏（全部 / 可交付 / 已归档）
        var fBox = layout.Filters;
        Surface(this, new(fBox.X, fBox.Bottom - 1, fBox.Width, 1), Color.Lerp(Panel, Edge, .75f));
        statusTabs = new GUIButton[3];
        statusLabels = new GUITextBlock[3];
        statusCountLabels = new GUITextBlock[3];
        statusCountBgs = new GUIFrame[3];
        statusBars = new GUIFrame[3];
        for (int i = 0; i < 3; i++)
        {
            int idx = i;
            var cell = fBox.Cell(i, 3, Math.Max(2, p / 2));
            var btn = new GUIButton(At(this, cell), "", style: null)
            {
                Color = Color.Transparent,
                HoverColor = Color.Lerp(Color.Transparent, Hover, .45f),
                SelectedColor = Color.Transparent,
                PressedColor = Color.Lerp(Color.Transparent, QuestStyle.Selected, .35f),
                OutlineThickness = 0,
                OnClicked = (_, _) =>
                {
                    statusFilter = idx;
                    SetCatOpen(false);
                    listDirty = true;
                    return true;
                }
            };
            btn.Frame.OutlineThickness = 0;
            btn.TextBlock.Visible = false;
            statusTabs[i] = btn;
            statusLabels[i] = Label(btn, new(0, 0, cell.Width, cell.Height - 2), Text.Ui(StatusKeys[i]), Sub, align: Alignment.Center);
            int badgeH = Math.Max(14, cell.Height - Math.Max(10, p + 4));
            statusCountBgs[i] = Surface(btn, new(0, (cell.Height - badgeH) / 2, Math.Max(18, GUI.IntScale(20)), badgeH), Color.Transparent);
            statusCountLabels[i] = Label(statusCountBgs[i], new(0, 0, statusCountBgs[i].Rect.Width, badgeH), "0", Dim, align: Alignment.Center);
            int barW = Math.Max(20, (int)(cell.Width * .68f));
            statusBars[i] = Surface(btn, new((cell.Width - barW) / 2, cell.Height - 2, barW, 2), StatusAccents[i]);
        }

        // Row 2: 紧凑原版风分类下拉框
        var cBox = layout.FiltersRow2;
        string catTitle = Text.Ui("cat_label");
        int titleW = Math.Min(cBox.Width / 3, Measure(catTitle) + p + 2);
        Label(this, new(cBox.X, cBox.Y, titleW, cBox.Height), catTitle, Sub);
        int maxCatTextW = CatKeys.Max(k => Measure(Text.Ui(k)));
        int arrowReserve = Math.Max(18, cBox.Height - 4);
        int maxBadgeReserve = Math.Max(Math.Max(20, GUI.IntScale(22)), Measure("99") + Math.Max(6, p));
        int idealDdW = Math.Max(8, p + 1) + maxCatTextW + Math.Max(10, p + 4) + maxBadgeReserve + arrowReserve + 6;
        int maxDdW = Math.Max(40, cBox.Width - titleW - Math.Max(4, p / 2));
        int ddW = Math.Min(maxDdW, Math.Max(GUI.IntScale(136), idealDdW));
        var ddBox = new Box(cBox.X + titleW + Math.Max(4, p / 2), cBox.Y, ddW, cBox.Height);
        catTrigger = new GUIButton(At(this, ddBox), "", style: null)
        {
            Color = Tile,
            HoverColor = Color.Lerp(Tile, Hover, .85f),
            SelectedColor = Color.Lerp(Tile, QuestStyle.Selected, .9f),
            PressedColor = QuestStyle.Selected,
            OutlineColor = Edge,
            OutlineThickness = 1,
            OnClicked = (_, _) => { SetCatOpen(!catOpen); return true; }
        };
        catTrigger.Frame.OutlineThickness = 1;
        catTrigger.TextBlock.Visible = false;
        catBar = Surface(catTrigger, new(0, 0, 2, ddBox.Height), CatAccents[catFilter]);
        int arrowBoxW = Math.Max(18, ddBox.Height - 4);
        int badgeHeight = Math.Max(14, ddBox.Height - Math.Max(8, p + 2));
        catCountBg = Surface(catTrigger, new(ddBox.Width - arrowBoxW - 26, (ddBox.Height - badgeHeight) / 2, 22, badgeHeight), Color.Transparent);
        catCountLabel = Label(catCountBg, new(0, 0, 22, badgeHeight), "0", Dim, align: Alignment.Center);
        catLabel = Label(catTrigger, new(Math.Max(8, p + 1), 0, Math.Max(16, ddBox.Width - arrowBoxW - 40), ddBox.Height), Text.Ui(CatKeys[catFilter]), Ink);
        var chevron = new GUICustomComponent(At(catTrigger, new(ddBox.Width - arrowBoxW, 0, arrowBoxW, ddBox.Height)), (sb, comp) =>
        {
            DrawChevron(sb, comp.Rect, catOpen ? Ink : Sub, catOpen);
        }) { CanBeFocused = false };
        _ = chevron;

        // 点击面板其他区域自动关闭下拉菜单（位于任务列表之上、下拉菜单之下）
        catOverlay = new GUIButton(new RectTransform(Vector2.One, RectTransform), "", style: null)
        {
            Color = Color.Transparent,
            HoverColor = Color.Transparent,
            SelectedColor = Color.Transparent,
            PressedColor = Color.Transparent,
            OutlineThickness = 0,
            Visible = false,
            OnClicked = (_, _) => { SetCatOpen(false); return true; }
        };
        catOverlay.Frame.OutlineThickness = 0;
        catOverlay.TextBlock.Visible = false;

        // 下拉菜单本体（最后添加到 QuestPanel，确保始终盖在任务列表之上）
        int itemH = Math.Max(22, ddBox.Height);
        int menuH = itemH * 4 + 2;
        catMenu = Surface(this, new(ddBox.X, ddBox.Bottom + 2, ddBox.Width, menuH), Panel, Focus);
        catMenu.Visible = false;
        catItems = new GUIButton[4];
        catItemLabels = new GUITextBlock[4];
        catItemCounts = new GUITextBlock[4];
        catItemCountBgs = new GUIFrame[4];
        for (int i = 0; i < 4; i++)
        {
            int idx = i;
            var rowBox = new Box(1, 1 + i * itemH, ddBox.Width - 2, itemH);
            var itemBtn = new GUIButton(At(catMenu, rowBox), "", style: null)
            {
                Color = Panel,
                HoverColor = Color.Lerp(Hover, CatAccents[i], .18f),
                SelectedColor = Tint(CatAccents[i]),
                PressedColor = Tint(CatAccents[i]),
                OutlineThickness = 0,
                OnClicked = (_, _) =>
                {
                    catFilter = idx;
                    SetCatOpen(false);
                    listDirty = true;
                    return true;
                }
            };
            itemBtn.Frame.OutlineThickness = 0;
            itemBtn.TextBlock.Visible = false;
            Surface(itemBtn, new(0, 0, 2, itemH), CatAccents[i]);
            int cBadgeH = Math.Max(14, itemH - Math.Max(8, p + 2));
            catItemCountBgs[i] = Surface(itemBtn, new(rowBox.Width - 30, (itemH - cBadgeH) / 2, 22, cBadgeH), Color.Transparent);
            catItemCounts[i] = Label(catItemCountBgs[i], new(0, 0, 22, cBadgeH), "0", Dim, align: Alignment.Center);
            catItemLabels[i] = Label(itemBtn, new(Math.Max(9, p + 2), 0, Math.Max(16, rowBox.Width - 44), itemH), Text.Ui(CatKeys[i]), Ink);
            catItems[i] = itemBtn;
        }
    }

    private void SetCatOpen(bool open)
    {
        catOpen = open;
        if (catOverlay != null) { catOverlay.Visible = open; }
        if (catMenu != null) { catMenu.Visible = open; }
        if (catTrigger != null)
        {
            catTrigger.OutlineColor = open ? Focus : Edge;
            catTrigger.Color = open ? Color.Lerp(Tile, QuestStyle.Selected, .6f) : Tile;
        }
    }

    private void UpdateFilters(int[] statusCounts, int[] catCounts)
    {
        int p = layout.Padding;
        for (int i = 0; i < 3; i++)
        {
            bool active = statusFilter == i;
            bool isReadyAlert = i == 1 && statusCounts[i] > 0;
            Color accent = StatusAccents[i];
            string label = Text.Ui(StatusKeys[i]);
            string countStr = statusCounts[i].ToString();
            int cellW = statusTabs[i].Rect.Width, cellH = statusTabs[i].Rect.Height;
            int gap = Math.Max(4, p / 2 + 1);
            int labelW = Measure(label);
            int badgeW = Math.Max(Math.Max(16, GUI.IntScale(18)), Measure(countStr) + Math.Max(6, p));
            int totalW = Math.Min(cellW - 4, labelW + gap + badgeW);
            int startX = Math.Max(2, (cellW - totalW) / 2);
            int actualLabelW = Math.Max(12, totalW - gap - badgeW);

            statusLabels[i].Text = label;
            statusLabels[i].TextColor = active ? Ink : isReadyAlert ? Green : Sub;
            PlaceBox(statusLabels[i], startX, 0, actualLabelW, cellH - 2);

            int badgeH = statusCountBgs[i].Rect.Height;
            PlaceBox(statusCountBgs[i], startX + actualLabelW + gap, (cellH - 2 - badgeH) / 2, badgeW, badgeH);
            Color badgeFill = statusCounts[i] == 0 ? Color.Transparent
                : active ? Color.Lerp(Tile, accent, .24f)
                : isReadyAlert ? Color.Lerp(Tile, Green, .22f)
                : Color.Lerp(Panel, Edge, .55f);
            statusCountBgs[i].Color = badgeFill;
            statusCountBgs[i].HoverColor = badgeFill;
            statusCountBgs[i].SelectedColor = badgeFill;
            statusCountBgs[i].PressedColor = badgeFill;
            statusCountBgs[i].OutlineThickness = 0;

            PlaceBox(statusCountLabels[i], 0, 0, badgeW, badgeH);
            statusCountLabels[i].Text = countStr;
            statusCountLabels[i].TextColor = statusCounts[i] == 0 ? Color.Lerp(Dim, Deep, .2f)
                : isReadyAlert ? Green
                : active ? Color.Lerp(accent, Ink, .55f)
                : Sub;

            statusBars[i].Visible = active;
            statusBars[i].Color = accent;
        }

        // 更新下拉触发框
        Color catAccent = CatAccents[catFilter];
        string curLabel = Text.Ui(CatKeys[catFilter]);
        string curCount = catCounts[catFilter].ToString();
        int ddW = catTrigger.Rect.Width, ddH = catTrigger.Rect.Height;
        int arrowBoxW = Math.Max(18, ddH - 4);
        int curBadgeW = Math.Max(Math.Max(18, GUI.IntScale(20)), Measure(curCount) + Math.Max(6, p));
        int curBadgeH = catCountBg.Rect.Height;
        catBar.Color = catAccent;
        catLabel.Text = curLabel;
        catLabel.TextColor = catFilter == 0 ? Ink : Color.Lerp(catAccent, Ink, .65f);
        PlaceBox(catLabel, Math.Max(8, p + 1), 0, Math.Max(16, ddW - arrowBoxW - curBadgeW - 14), ddH);
        PlaceBox(catCountBg, ddW - arrowBoxW - curBadgeW - 4, (ddH - curBadgeH) / 2, curBadgeW, curBadgeH);
        Color curFill = catCounts[catFilter] == 0 ? Color.Transparent : Color.Lerp(Panel, catAccent, .2f);
        catCountBg.Color = curFill;
        catCountBg.HoverColor = curFill;
        catCountBg.SelectedColor = curFill;
        catCountBg.PressedColor = curFill;
        PlaceBox(catCountLabel, 0, 0, curBadgeW, curBadgeH);
        catCountLabel.Text = curCount;
        catCountLabel.TextColor = catCounts[catFilter] == 0 ? Dim : Color.Lerp(catAccent, Ink, .55f);
        catTrigger.OutlineColor = catOpen ? Focus : Edge;

        // 更新下拉选项
        for (int i = 0; i < 4; i++)
        {
            bool sel = catFilter == i;
            Color accent = CatAccents[i];
            int rw = catItems[i].Rect.Width, rh = catItems[i].Rect.Height;
            string cStr = catCounts[i].ToString();
            int bW = Math.Max(Math.Max(18, GUI.IntScale(20)), Measure(cStr) + Math.Max(6, p));
            int bH = catItemCountBgs[i].Rect.Height;
            catItems[i].Selected = sel;
            catItems[i].Color = sel ? Color.Lerp(Tile, accent, .2f) : Panel;
            catItems[i].HoverColor = Color.Lerp(Hover, accent, .22f);
            catItemLabels[i].Text = Text.Ui(CatKeys[i]);
            catItemLabels[i].TextColor = sel ? Ink : Sub;
            PlaceBox(catItemLabels[i], Math.Max(9, p + 2), 0, Math.Max(16, rw - bW - 18), rh);
            PlaceBox(catItemCountBgs[i], rw - bW - 8, (rh - bH) / 2, bW, bH);
            Color fill = catCounts[i] == 0 ? Color.Transparent : Color.Lerp(Panel, accent, sel ? .28f : .16f);
            catItemCountBgs[i].Color = fill;
            catItemCountBgs[i].HoverColor = fill;
            catItemCountBgs[i].SelectedColor = fill;
            catItemCountBgs[i].PressedColor = fill;
            PlaceBox(catItemCounts[i], 0, 0, bW, bH);
            catItemCounts[i].Text = cStr;
            catItemCounts[i].TextColor = catCounts[i] == 0 ? Color.Lerp(Dim, Deep, .2f) : sel ? Ink : Sub;
        }
        SetCatOpen(catOpen);
    }

    private static void PlaceBox(GUIComponent c, int x, int y, int w, int h)
    {
        c.RectTransform.AbsoluteOffset = new Point(x, y);
        c.RectTransform.NonScaledSize = new Point(Math.Max(1, w), Math.Max(1, h));
    }

    private static void DrawChevron(SpriteBatch sb, Rectangle rect, Color color, bool up)
    {
        int half = Math.Max(3, Math.Min(rect.Width, rect.Height) / 4);
        int rows = half + 1;
        int cx = rect.Center.X;
        int topY = rect.Center.Y - rows / 2;
        for (int r = 0; r < rows; r++)
        {
            int span = up ? r : (half - r);
            int y = topY + r;
            GUI.DrawRectangle(sb, new Rectangle(cx - span, y, span * 2 + 1, 1), color, isFilled: true);
        }
    }

    private void Publishers(HashSet<string> ready)
    {
        publisherRow.ClearChildren();
        int width = publisherRow.Rect.Width, h = publisherRow.Rect.Height, p = layout.Padding;
        if (publisher != null)
        {
            QuestStyle.Portrait(publisherRow, new(1, 1, h - 2, h - 2), publisher);
            Label(publisherRow, new(h + p, 0, width - h - p, h), Text.Npc(publisher.Id, "name") + " · " + Text.Ui("tab"), Sub);
            return;
        }
        var npcs = QuestRuntime.Rules.Npcs.Values
            .OrderBy(n => QuestRuntime.State.IsNpcUnlocked(n) ? 0 : 1)
            .ToArray();
        int allWidth = Math.Min(width / 3, Math.Max(h, Measure(Text.Ui("all")) + p * 4));
        var all = Button(publisherRow, new(0, 0, allWidth, h), Text.Ui("all"), () => { npcFilter = null; SetCatOpen(false); listDirty = true; });
        Paint(all, npcFilter == null, Cyan);
        int available = Math.Max(1, width - allWidth - p);
        bool paged = npcs.Length * (h + p) - p > available;
        int thumb = paged ? Math.Min(h, Math.Max(1, (available - p) / 2)) : h;
        int step = thumb + p, top = (h - thumb) / 2;
        int capacity = Math.Max(1, (available + p - (paged ? step : 0)) / step);
        int pages = Math.Max(1, (npcs.Length + capacity - 1) / capacity);
        publisherPage %= pages;
        int x = allWidth + p;
        foreach (var npc in npcs.Skip(publisherPage * capacity).Take(capacity))
        {
            bool unlocked = QuestRuntime.State.IsNpcUnlocked(npc);
            var b = Button(publisherRow, new(x, top, thumb, thumb), "", () => { npcFilter = npc.Id; SetCatOpen(false); listDirty = true; });
            b.ToolTip = unlocked
                ? Text.Npc(npc.Id, "name")
                : $"{Text.Npc(npc.Id, "name")} ({Text.Ui("locked")})\n{LockedNpcHint(npc)}";
            Paint(b, npcFilter == npc.Id, unlocked ? Amber : Red);
            int inset = Math.Max(2, p / 2);
            QuestStyle.Portrait(b, new(inset, inset, thumb - inset * 2, thumb - inset * 2), npc, locked: !unlocked);
            if (!unlocked)
            {
                int badgeSize = Math.Max(11, Math.Min(16, thumb * 42 / 100));
                var lockBg = Surface(b, new(thumb - badgeSize - 1, thumb - badgeSize - 1, badgeSize, badgeSize), Deep, Color.Lerp(Edge, Red, .55f));
                new GUICustomComponent(new RectTransform(Vector2.One, lockBg.RectTransform), (sb, comp) =>
                {
                    DrawLock(sb, comp.Rect, Color.Lerp(Red, Ink, .25f));
                }) { CanBeFocused = false };
            }
            else if (ready.Contains(npc.Id)) { Label(b, new(thumb / 2, 0, thumb / 2, thumb / 2), "●", Green, align: Alignment.TopRight); }
            x += step;
        }
        if (paged)
        {
            var next = Button(publisherRow, new(width - thumb, top, thumb, thumb), "›", () => { publisherPage = (publisherPage + 1) % pages; listDirty = true; });
            next.ToolTip = Text.Ui("morepublishers");
        }
    }

    private void AddLockedNpcCard(Publisher npc)
    {
        int w = list.Content.Rect.Width, h = 2 * layout.Row, p = layout.Padding;
        string name = Text.Npc(npc.Id, "name"), hint = LockedNpcHint(npc);
        var card = Surface(list.Content, new(0, 0, w, h), Color.Lerp(Tile, Deep, .25f), Color.Lerp(Edge, Red, .45f));
        card.CanBeFocused = true;
        card.ToolTip = $"{name} ({Text.Ui("locked")})\n{hint}";
        int stripe = Math.Max(2, GUI.IntScale(4)), side = Math.Min(h - 2 * p, GUI.IntScale(30));
        Surface(card, new(1, 1, stripe, h - 2), Red);
        var iconRect = new Box(stripe + p, (h - side) / 2, side, side);
        QuestStyle.Portrait(card, iconRect, npc, locked: true);
        int lockSize = Math.Max(11, Math.Min(16, side / 2));
        var lockBg = Surface(card, new(iconRect.X + side - lockSize, iconRect.Y + side - lockSize, lockSize, lockSize), Deep, Color.Lerp(Edge, Red, .55f));
        new GUICustomComponent(new RectTransform(Vector2.One, lockBg.RectTransform), (sb, comp) =>
        {
            DrawLock(sb, comp.Rect, Color.Lerp(Red, Ink, .25f));
        }) { CanBeFocused = false };
        int x = stripe + side + 2 * p, end = w - p, line = (h - 2 * p) / 2;
        string state = Text.Ui("locked");
        int badgeW = Math.Min((end - x) / 3, Measure(state) + 2 * p);
        Label(card, new(x, p, Math.Max(1, end - x - badgeW - p), line), Fit(name, GUIStyle.Font, Math.Max(1, end - x - badgeW - p)), Dim, GUIStyle.Font);
        Chip(card, new(end - badgeW, p, badgeW, line), state, Red);
        Label(card, new(x, p + line, Math.Max(1, end - x), line), Fit(hint, GUIStyle.SmallFont, Math.Max(1, end - x)), Sub);
    }

    private void AddCard(Quest q, QuestStatus status)
    {
        int w = list.Content.Rect.Width, h = 2 * layout.Row, p = layout.Padding;
        var npc = QuestRuntime.Rules.Npcs[q.Npc];
        Color tone = Tone(status);
        var card = Button(list.Content, new(0, 0, w, h), "", () =>
        {
            selected = q.Id;
            foreach (var b in list.Content.Children.OfType<GUIButton>()) { Paint(b, Equals(b.UserData, selected), Focus); }
            body.BarScroll = 0;
            detailDirty = true;
        });
        card.UserData = q.Id;
        card.ToolTip = Text.Title(q.Id);
        Paint(card, q.Id == selected, Focus);
        int stripe = Math.Max(2, GUI.IntScale(4)), side = Math.Min(h - 2 * p, GUI.IntScale(30));
        Surface(card, new(1, 1, stripe, h - 2), tone);
        MissionPrefab? cardMission = null;
        foreach (var mo in q.Objectives)
        {
            if (mo.Type != ObjectiveType.CompleteMission) { continue; }
            foreach (string targetId in QuestRules.SplitMissionTargets(mo.Target))
            {
                if (MissionPrefab.Prefabs.TryGet(targetId.ToIdentifier(), out var mp) && mp?.Icon != null)
                {
                    mp.Icon.EnsureLazyLoaded();
                    if (mp.Icon.Texture is { IsDisposed: false })
                    {
                        cardMission = mp;
                        break;
                    }
                }
            }
            if (cardMission != null) { break; }
        }
        var iconRect = new Box(stripe + p, (h - side) / 2, side, side);
        if (cardMission != null)
        {
            var slot = Surface(card, iconRect, Deep, Color.Lerp(Edge, tone, .45f));
            DrawMissionIcon(slot, cardMission);
        }
        else
        {
            QuestStyle.Portrait(card, iconRect, npc);
        }
        int x = stripe + side + 2 * p, end = w - p, line = (h - 2 * p) / 2;
        string category = Text.Ui(q.Category);
        int badgeW = Math.Min((end - x) / 3, Measure(category) + 2 * p);
        string title = Title(q.Id);
        Label(card, new(x, p, end - x - badgeW - p, line), Fit(title, GUIStyle.Font, end - x - badgeW - p), Ink, GUIStyle.Font);
        Chip(card, new(end - badgeW, p, badgeW, line), category, Sub);
        string stateText = status == QuestStatus.Active && q.Objectives.Length > 0
            ? StatusText(status) + " " + FormatActiveProgress(q)
            : IsTrustGatedLocked(q, status) && FirstMissingTrust(q) is { } missTrust
                ? Text.Ui("trust_short").Replace("[value]", missTrust.Count.ToString())
                : IsMapGatedLocked(q, status)
                    ? (q.MinZone > 0 && QuestRuntime.State.MapZone < q.MinZone
                        ? Text.Ui("minzone_short").Replace("[zone]", ZoneName(q.MinZone)).Replace("[value]", q.MinZone.ToString())
                        : Text.Ui("mindifficulty").Replace("[value]", q.MinDifficulty.ToString()))
                    : StatusText(status);
        int stateW = Math.Min((end - x) / 2, Measure(stateText) + p);
        Label(card, new(x, p + line, end - x - stateW - p, line), Text.Npc(npc.Id, "name") + " · " + Text.Npc(npc.Id, "faction"), Sub);
        Label(card, new(end - stateW, p + line, stateW, line), stateText, tone, align: Alignment.CenterRight);
    }

    private static string FormatActiveProgress(Quest q)
    {
        if (q.Objectives.Length == 1 && q.Objectives[0].Type != ObjectiveType.DeliverMarks)
        {
            return QuestRuntime.State.Progress(q, q.Objectives[0]) + "/" + q.Objectives[0].Count;
        }
        int done = q.Objectives.Count(o => QuestRuntime.State.Progress(q, o) >= o.Count);
        return done + "/" + q.Objectives.Length;
    }

    internal void RevealTracked()
    {
        if (QuestRuntime.Tracked is { } tracked && QuestRuntime.Rules.Quests.TryGetValue(tracked, out var quest))
        {
            int target = Status(quest) == QuestStatus.Ready ? 1 : 0;
            if (statusFilter != target || catFilter != 0 || npcFilter != null || selected != tracked)
            {
                statusFilter = target;
                catFilter = 0;
                SetCatOpen(false);
                npcFilter = null;
                selected = tracked;
                listDirty = true;
                Refresh();
            }
        }
        if (list.ScrollBarVisible && list.Content.FindChild(QuestRuntime.Tracked) is { } card)
        {
            list.RecalculateChildren();
            if (!list.Content.Rect.Contains(card.Rect))
            {
                list.BarScroll += (float)(card.Rect.Top - list.Content.Rect.Top) / Math.Max(1, list.TotalSize - list.Content.Rect.Height);
            }
        }
    }

    internal void Close()
    {
        RemoveFromGUIUpdateList();
        ClearChildren();
        RectTransform.Parent = null;
    }
}
