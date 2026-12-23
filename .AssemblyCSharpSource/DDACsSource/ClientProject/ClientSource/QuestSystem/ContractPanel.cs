using static DeepDivingArmory.Quests.QuestStyle;

namespace DeepDivingArmory.Quests;

internal sealed class ContractPanel : GUIFrame
{
    private readonly ushort terminalId;
    private string activeGroup;
    private bool showExtraView;
    private string? selectedPreset;
    private int revision = -1;
    private string? lastRound;
    private int lastDraftVersion;
    private int draftVersion;
    private int presetVersion;
    private int lastPresetVersion = -1;
    private Point size;
    private float scale;
    private bool dirty = true;

    private const int DangerScoreThreshold = 40;
    private GUIFrame groupBar = null!, leftColumn = null!, centerColumn = null!, selectedColumn = null!, footer = null!;
    private GUIFrame extraPanel = null!;
    private GUIListBox presetList = null!, cardList = null!, selectedList = null!, extraEnemyList = null!, extraContractList = null!;
    private GUIFrame rewardSummary = null!;
    private GUIFrame? modalOverlay;
    private GUITextBox? modalInput;

    internal ContractPanel(GUIComponent parent, string initialGroup = "", ushort terminalId = 0)
        : base(new RectTransform(Vector2.One, parent.RectTransform), style: null)
    {
        this.terminalId = terminalId;
        activeGroup = string.IsNullOrEmpty(initialGroup) || !ContractRuntime.Rules.Groups.ContainsKey(initialGroup)
            ? ""
            : initialGroup;
        Color = Deep;
        Refresh();
    }

    public override void AddToGUIUpdateList(bool ignoreChildren = false, int order = 0)
    {
        Refresh();
        base.AddToGUIUpdateList(ignoreChildren, order);
        if (modalOverlay != null)
        {
            modalOverlay.AddToGUIUpdateList(false, order + 1);
        }
    }

    private void Refresh()
    {
        bool resized = size != Rect.Size || scale != GUI.Scale;
        if (resized)
        {
            size = Rect.Size;
            scale = GUI.Scale;
            BuildSkeleton();
            dirty = true;
        }
        if (revision != ContractRuntime.Revision || lastRound != ContractRuntime.Round ||
            lastDraftVersion != draftVersion || lastPresetVersion != presetVersion)
        {
            revision = ContractRuntime.Revision;
            lastRound = ContractRuntime.Round;
            lastDraftVersion = draftVersion;
            lastPresetVersion = presetVersion;
            dirty = true;
        }
        if (dirty)
        {
            dirty = false;
            RenderAll();
        }
    }

    private void BuildSkeleton()
    {
        ClearChildren();
        int p = Math.Max(4, GUI.IntScale(8));
        int w = Math.Max(1, size.X), h = Math.Max(1, size.Y);
        int topH = Math.Clamp(GUI.IntScale(36), 24, Math.Max(24, h / 8));
        int footH = Math.Clamp(GUI.IntScale(46), 30, Math.Max(30, h / 6));
        int bodyY = p + topH + p;
        int bodyH = Math.Max(1, h - bodyY - footH - p * 2);
        int leftW = Math.Clamp((w - p * 4) * 20 / 100, Math.Min(GUI.IntScale(220), w / 4), Math.Max(GUI.IntScale(270), w / 4));
        int selW = Math.Clamp((w - p * 4) * 22 / 100, Math.Min(GUI.IntScale(230), w / 4), Math.Max(GUI.IntScale(290), w / 4));
        int centerX = p + leftW + p;
        int centerW = Math.Max(1, w - leftW - selW - p * 4);
        int selX = centerX + centerW + p;

        groupBar = Surface(this, new(p, p, w - p * 2, topH), Panel, Edge);
        leftColumn = Surface(this, new(p, bodyY, leftW, bodyH), Panel, Edge, inner: true);
        centerColumn = Surface(this, new(centerX, bodyY, centerW, bodyH), Panel, Edge, inner: true);
        selectedColumn = Surface(this, new(selX, bodyY, selW, bodyH), Panel, Edge, inner: true);
        extraPanel = Surface(this, new(p, bodyY, w - p * 2, bodyH), Panel, Edge, inner: true);
        footer = Surface(this, new(p, bodyY + bodyH + p, w - p * 2, footH), Tile, Edge);

        presetList = CreateScroll(leftColumn, new(p, p, Math.Max(1, leftW - p * 2), Math.Max(1, bodyH / 2)));
        rewardSummary = Surface(leftColumn, new(p, p, Math.Max(1, leftW - p * 2), Math.Max(1, bodyH / 3)), Tile, Edge);
        cardList = CreateScroll(centerColumn, new(p, p, Math.Max(1, centerW - p * 2), Math.Max(1, bodyH - p * 2)));
        selectedList = CreateScroll(selectedColumn, new(p, p, Math.Max(1, selW - p * 2), Math.Max(1, bodyH / 2)));
        extraEnemyList = CreateScroll(extraPanel, new(p, p, Math.Max(1, (w - p * 2) / 2), Math.Max(1, bodyH / 2)));
        extraContractList = CreateScroll(extraPanel, new(p, p, Math.Max(1, (w - p * 2) / 3), Math.Max(1, bodyH / 2)));
    }

    private static GUIListBox CreateScroll(GUIComponent parent, Box box)
    {
        var scroll = new GUIListBox(At(parent, box), style: null)
        {
            AutoHideScrollBar = true,
            KeepSpaceForScrollBar = false,
            ScrollBarVisible = false,
            Spacing = Math.Max(3, GUI.IntScale(6)),
            CurrentSelectMode = GUIListBox.SelectMode.None,
            Padding = Vector4.Zero
        };
        scroll.ContentBackground.Color = Deep;
        scroll.UpdateDimensions();
        return scroll;
    }

    private void RenderAll()
    {
        if (ContractRuntime.State.ExtraState == ExtraReinforceState.None && showExtraView)
        {
            showExtraView = false;
        }
        RenderGroupBar();
        leftColumn.Visible = !showExtraView;
        centerColumn.Visible = !showExtraView;
        selectedColumn.Visible = !showExtraView;
        extraPanel.Visible = showExtraView;
        if (showExtraView)
        {
            RenderExtraPanel();
        }
        else
        {
            RenderLeftColumn();
            RenderCards();
            RenderSelectedColumn();
        }
        RenderFooter();
    }

    private IReadOnlyCollection<string> EffectiveSelection =>
        ContractRuntime.State.Locked ? ContractRuntime.State.Confirmed : ContractRuntime.DraftSelection;

    private bool CanEditDraft =>
        terminalId != 0 &&
        !string.IsNullOrEmpty(ContractRuntime.Round) &&
        !ContractRuntime.State.Locked &&
        ContractRuntime.LocalCanSelectContracts();

    private void RenderGroupBar()
    {
        groupBar.ClearChildren();
        int p = Math.Max(3, GUI.IntScale(6));
        int w = groupBar.Rect.Width, h = groupBar.Rect.Height;
        var groups = ContractRuntime.Rules.OrderedGroups;
        var tabs = new List<(string Id, string Label)> { ("", ContractRuntime.ContractUi("all")) };
        foreach (var g in groups)
        {
            tabs.Add((g.Id, ContractRuntime.ContractText("group." + g.Id, g.Id)));
        }

        int btnH = Math.Max(16, h - p * 2);
        var selected = EffectiveSelection;
        var extraState = ContractRuntime.State.ExtraState;
        bool hasExtraTab = extraState != ExtraReinforceState.None;
        int totalTabs = tabs.Count + (hasExtraTab ? 1 : 0);
        var rowBox = new Box(p, p, Math.Max(1, w - p * 2), btnH);
        for (int i = 0; i < tabs.Count; i++)
        {
            var (id, label) = tabs[i];
            int total = ContractRuntime.Rules.OrderedContracts.Count(c => id.Length == 0 || c.Group.Equals(id, StringComparison.OrdinalIgnoreCase));
            int count = ContractRuntime.Rules.OrderedContracts.Count(c =>
                (id.Length == 0 || c.Group.Equals(id, StringComparison.OrdinalIgnoreCase)) && selected.Contains(c.Id));
            string caption = count > 0 ? $"{label} ({count}/{total})" : $"{label} ({total})";
            bool active = !showExtraView && activeGroup.Equals(id, StringComparison.OrdinalIgnoreCase);
            var btn = Button(groupBar, rowBox.Cell(i, totalTabs, p), caption, () =>
            {
                showExtraView = false;
                activeGroup = id;
                dirty = true;
            });
            Paint(btn, active, active ? Cyan : Focus, active);
        }

        if (hasExtraTab)
        {
            string extraLabel = ContractRuntime.ContractUi("extra_tab");
            string suffix = extraState switch
            {
                ExtraReinforceState.Available => " · !",
                ExtraReinforceState.Summoned => $" ({ContractRuntime.State.ExtraAlive}/{Math.Max(ContractRuntime.State.ExtraSpawned, ContractRuntime.State.ExtraTotal)})",
                ExtraReinforceState.Abandoned => " · " + ContractRuntime.ContractUi("extra_status_abandoned"),
                ExtraReinforceState.Cleared => " · " + ContractRuntime.ContractUi("extra_status_cleared"),
                _ => ""
            };
            Color extraAccent = extraState switch
            {
                ExtraReinforceState.Available => Amber,
                ExtraReinforceState.Summoned => Red,
                ExtraReinforceState.Cleared => Green,
                ExtraReinforceState.Abandoned => Green,
                _ => Focus
            };
            var extraBtn = Button(groupBar, rowBox.Cell(tabs.Count, totalTabs, p), extraLabel + suffix, () =>
            {
                showExtraView = true;
                dirty = true;
            });
            Paint(extraBtn, showExtraView, extraAccent, showExtraView || extraState is ExtraReinforceState.Available or ExtraReinforceState.Summoned);
            if (!showExtraView && extraState is ExtraReinforceState.Available or ExtraReinforceState.Summoned)
            {
                extraBtn.TextColor = extraAccent;
            }
        }
    }

    private void RenderLeftColumn()
    {
        int p = Math.Max(4, GUI.IntScale(7));
        int w = leftColumn.Rect.Width, h = leftColumn.Rect.Height;
        int innerW = Math.Max(1, w - p * 2);
        int titleH = Math.Max(18, GUI.IntScale(24));
        int btnRowH = Math.Max(22, GUI.IntScale(28));
        int rewardH = Math.Clamp(h * 38 / 100, GUI.IntScale(150), Math.Max(GUI.IntScale(195), h / 2));
        int listH = Math.Max(40, h - titleH - btnRowH * 2 - rewardH - p * 6);

        // Detach reused scroll/reward frame temporarily before rebuilding labels/buttons.
        presetList.RectTransform.Parent = null;
        rewardSummary.RectTransform.Parent = null;
        leftColumn.ClearChildren();
        Surface(leftColumn, new(0, 0, w, h), Panel, Edge);

        // Presets header
        Surface(leftColumn, new(p, p, Math.Max(2, GUI.IntScale(3)), titleH - 4), Amber);
        Label(leftColumn, new(p * 2 + 2, p, innerW - p * 2, titleH), ContractRuntime.ContractUi("presets"), Ink, GUIStyle.SubHeadingFont);

        // Preset list
        presetList.RectTransform.Parent = leftColumn.RectTransform;
        presetList.RectTransform.Resize(new Point(innerW, listH));
        presetList.RectTransform.AbsoluteOffset = new Point(p, p * 2 + titleH);
        presetList.ScrollBarVisible = false;
        presetList.UpdateDimensions();
        presetList.Content.ClearChildren();
        var items = ContractRuntime.Presets.Items;
        if (items.Count == 0)
        {
            Label(presetList.Content, new(0, 0, Math.Max(1, presetList.Content.Rect.Width), GUI.IntScale(28)),
                ContractRuntime.ContractUi("preset_empty"), Dim, align: Alignment.Center);
        }
        else
        {
            int itemW = Math.Max(1, presetList.Content.Rect.Width);
            int itemH = Math.Max(24, GUI.IntScale(30));
            foreach (var preset in items)
            {
                bool isSel = selectedPreset != null && selectedPreset.Equals(preset.Name, StringComparison.OrdinalIgnoreCase);
                string label = $"{preset.Name}  ({preset.ContractIds.Count})";
                var btn = Button(presetList.Content, new(0, 0, itemW, itemH), label, () =>
                {
                    selectedPreset = preset.Name;
                    if (CanEditDraft) { ApplyPreset(preset); }
                    else { presetVersion++; }
                });
                Paint(btn, isSel, Amber, isSel);
                btn.ToolTip = CanEditDraft ? ContractRuntime.ContractUi("preset_apply") : preset.Name;
            }
        }
        presetList.UpdateScrollBarSize();
        presetList.ScrollBarVisible = presetList.BarSize < 1f;
        presetList.UpdateDimensions();

        // Preset action buttons (2 rows x 2 cols)
        int row1Y = p * 3 + titleH + listH;
        int row2Y = row1Y + btnRowH + p;
        var r1 = new Box(p, row1Y, innerW, btnRowH);
        var r2 = new Box(p, row2Y, innerW, btnRowH);
        bool hasPreset = ContractRuntime.Presets.Find(selectedPreset) != null;

        var newBtn = Button(leftColumn, r1.Cell(0, 2, p), ContractRuntime.ContractUi("preset_new"), PromptNewPreset);
        newBtn.Enabled = EffectiveSelection.Count > 0 || CanEditDraft;
        Paint(newBtn, false, Green, newBtn.Enabled);

        var saveBtn = Button(leftColumn, r1.Cell(1, 2, p), ContractRuntime.ContractUi("preset_save"), () =>
        {
            if (selectedPreset != null && ContractRuntime.Presets.TryOverwrite(selectedPreset, EffectiveSelection))
            {
                GUI.AddMessage(ContractRuntime.ContractUi("preset_saved").Replace("[name]", selectedPreset), GUIStyle.Green);
                presetVersion++;
            }
        });
        saveBtn.Enabled = hasPreset;
        Paint(saveBtn, false, Cyan, false);

        var renameBtn = Button(leftColumn, r2.Cell(0, 2, p), ContractRuntime.ContractUi("preset_rename"), PromptRenamePreset);
        renameBtn.Enabled = hasPreset;
        Paint(renameBtn, false, Amber, false);

        var delBtn = Button(leftColumn, r2.Cell(1, 2, p), ContractRuntime.ContractUi("preset_delete"), () =>
        {
            if (selectedPreset == null) { return; }
            string deleted = selectedPreset;
            if (ContractRuntime.Presets.Delete(deleted))
            {
                selectedPreset = null;
                GUI.AddMessage(ContractRuntime.ContractUi("preset_deleted").Replace("[name]", deleted), GUIStyle.Orange);
                presetVersion++;
            }
        });
        delBtn.Enabled = hasPreset;
        Paint(delBtn, false, Red, false);

        // Reward summary frame
        int rewY = row2Y + btnRowH + p;
        rewardSummary.RectTransform.Parent = leftColumn.RectTransform;
        rewardSummary.RectTransform.Resize(new Point(innerW, Math.Max(1, h - rewY - p)));
        rewardSummary.RectTransform.AbsoluteOffset = new Point(p, rewY);
        rewardSummary.ClearChildren();
        int rh = rewardSummary.Rect.Height;
        Surface(rewardSummary, new(0, 0, innerW, rh), Tile, Edge);
        Surface(rewardSummary, new(p, p, Math.Max(2, GUI.IntScale(3)), titleH - 4), Cyan);
        Label(rewardSummary, new(p * 2 + 2, p, innerW - p * 2, titleH), ContractRuntime.ContractUi("rewards"), Ink, GUIStyle.SubHeadingFont);

        var rewards = ContractRuntime.Rules.AggregateRewards(EffectiveSelection);
        int ry = p + titleH + Math.Max(2, p / 2);
        if (rewards.Count == 0)
        {
            Label(rewardSummary, new(p, ry, innerW - p * 2, GUI.IntScale(24)), ContractRuntime.ContractUi("rewards_empty"), Dim);
            ry += GUI.IntScale(24);
        }
        else
        {
            int lineH = Math.Max(20, GUI.IntScale(24));
            var rendered = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            void RenderRewardRow(string itemId, int count, Color tone)
            {
                var prefab = ItemPrefab.FindByIdentifier(itemId.ToIdentifier()) as ItemPrefab;
                string itemName = prefab?.Name.Value ?? itemId;
                var row = Surface(rewardSummary, new(p, ry, innerW - p * 2, lineH), Deep, Color.Lerp(Edge, tone, .45f));
                var iconBox = new GUIFrame(At(row, new(2, 2, lineH - 4, lineH - 4)), style: null) { Color = Color.Transparent, CanBeFocused = false };
                DrawItemSprite(iconBox, prefab);
                Label(row, new(lineH + 2, 0, innerW - p * 2 - lineH - GUI.IntScale(36), lineH), itemName, Ink);
                Label(row, new(innerW - p * 2 - GUI.IntScale(34), 0, GUI.IntScale(30), lineH), "×" + count, tone, align: Alignment.CenterRight);
                ry += lineH + Math.Max(2, p / 2);
            }

            foreach (var tier in ContractRuntime.Rules.OrderedTiers)
            {
                if (!rendered.Add(tier.RewardItem)) { continue; }
                if (!rewards.TryGetValue(tier.RewardItem, out int count) || count <= 0) { continue; }
                RenderRewardRow(tier.RewardItem, count, XMLExtensions.ParseColor(tier.Color));
            }
            foreach (var (itemId, count) in rewards)
            {
                if (count <= 0 || !rendered.Add(itemId)) { continue; }
                RenderRewardRow(itemId, count, Cyan);
            }
        }

        // Keycard indicator at bottom of reward summary
        int kcH = Math.Max(22, GUI.IntScale(28));
        int kcY = Math.Max(ry + 2, rh - kcH - p);
        bool hasKeycard = ContractRuntime.State.HasKeycard;
        Color kcColor = ContractRuntime.State.Claimed ? Dim : hasKeycard ? Green : Amber;
        string kcText = ContractRuntime.State.Claimed
            ? ContractRuntime.ContractUi("claimed")
            : hasKeycard
                ? ContractRuntime.ContractUi("keycard_ready")
                : ContractRuntime.ContractUi("keycard_missing");
        var kcBar = Surface(rewardSummary, new(p, kcY, innerW - p * 2, kcH), Tint(kcColor), Color.Lerp(Edge, kcColor, .5f));
        Label(kcBar, new(p, 0, Math.Max(1, innerW - p * 4), kcH), kcText, kcColor, wrap: true);
    }

    private void RenderCards()
    {
        int p = Math.Max(4, GUI.IntScale(7));
        int w = Math.Max(1, cardList.Content.Rect.Width);
        cardList.ScrollBarVisible = false;
        cardList.UpdateDimensions();
        cardList.Content.ClearChildren();

        PopulateCards(Math.Max(1, cardList.Content.Rect.Width), p);
        cardList.UpdateScrollBarSize();
        if (cardList.BarSize < 1f)
        {
            cardList.ScrollBarVisible = true;
            cardList.UpdateDimensions();
            cardList.Content.ClearChildren();
            PopulateCards(Math.Max(1, cardList.Content.Rect.Width), p);
            cardList.UpdateScrollBarSize();
        }
        cardList.ScrollBar.Enabled = cardList.ScrollBarVisible;
    }

    private void PopulateCards(int w, int p)
    {
        var rules = ContractRuntime.Rules;
        var selected = EffectiveSelection;
        bool editable = CanEditDraft;
        var visible = rules.OrderedContracts
            .Where(c => activeGroup.Length == 0 || c.Group.Equals(activeGroup, StringComparison.OrdinalIgnoreCase))
            .ToArray();

        int cols = w >= GUI.IntScale(700) ? 2 : 1;
        int minCardH = Math.Max(GUI.IntScale(88), 72);
        int headH = Math.Max(20, GUI.IntScale(24));
        int stripe = Math.Max(3, GUI.IntScale(4));
        int iconSize = Math.Clamp(GUI.IntScale(48), 32, minCardH - p * 2);
        int titleH = Math.Max(16, GUI.IntScale(22));
        int badgeW = GUI.IntScale(48);
        int gap = Math.Max(3, p / 2);

        foreach (var tier in rules.OrderedTiers)
        {
            var group = visible.Where(c => c.Tier.Equals(tier.Id, StringComparison.OrdinalIgnoreCase)).ToArray();
            if (group.Length == 0) { continue; }
            Color tone = XMLExtensions.ParseColor(tier.Color);

            var header = Surface(cardList.Content, new(0, 0, w, headH), Panel);
            Surface(header, new(0, 2, stripe, headH - 4), tone);
            string tierLabel = ContractRuntime.ContractText("tier." + tier.Id, tier.Id) + $"  (+{tier.Score})";
            Label(header, new(stripe + p, 0, Math.Max(1, w - stripe - p), headH), tierLabel, tone, GUIStyle.SubHeadingFont);

            for (int i = 0; i < group.Length; i += cols)
            {
                int rowCount = Math.Min(cols, group.Length - i);
                var rowBox = new Box(0, 0, w, minCardH);
                var prepared = new (ContractDef Def, Box Cell, bool IsSelected, bool Available, bool LockedOut, int Score,
                    string Name, string Desc, string Quote, int EffectH, int QuoteH)[rowCount];
                int rowH = minCardH;

                for (int col = 0; col < rowCount; col++)
                {
                    var def = group[i + col];
                    var cell = rowBox.Cell(col, cols, p);
                    bool isSelected = selected.Contains(def.Id);
                    bool available = rules.TryResolveEvent(def, ContractRuntime.State.Missions, out _, out string variantKey);
                    bool lockedOut = ContractRuntime.State.Locked && !isSelected;
                    int score = rules.GetScore(def);
                    int tx = stripe + p + iconSize + p;
                    int tw = Math.Max(1, cell.Width - tx - p);

                    string name = ContractRuntime.ContractText(def.Id + ".name", def.Id);
                    string desc = ContractRuntime.ContractText(def.Id + ".desc");
                    string quote = ContractRuntime.ContractText(def.Id + ".quote");
                    if (variantKey.Length > 0)
                    {
                        desc = TextManager.Get(variantKey).Fallback(variantKey).Value + "\n" + desc;
                    }
                    else if (!available && def.RequireMissionEvent)
                    {
                        desc = ContractRuntime.ContractUi("unavailable_mission") + "\n" + desc;
                    }

                    int effectH = MeasureWrappedHeight(desc, tw, GUIStyle.SmallFont);
                    int quoteH = quote.Length > 0 ? MeasureWrappedHeight(quote, tw, GUIStyle.SmallFont) : 0;
                    int neededH = p + titleH + gap + effectH + (quoteH > 0 ? gap + quoteH : 0) + p + 4;
                    if (neededH > rowH) { rowH = neededH; }

                    prepared[col] = (def, cell, isSelected, available, lockedOut, score, name, desc, quote, effectH, quoteH);
                }

                var row = new GUIFrame(At(cardList.Content, new(0, 0, w, rowH)), style: null) { Color = Color.Transparent, CanBeFocused = false };
                for (int col = 0; col < rowCount; col++)
                {
                    var item = prepared[col];
                    var cell = item.Cell with { Height = rowH };

                    var btn = Button(row, cell, "", () =>
                    {
                        if (!editable || !item.Available) { return; }
                        if (!ContractRuntime.DraftSelection.Add(item.Def.Id))
                        {
                            ContractRuntime.DraftSelection.Remove(item.Def.Id);
                        }
                        draftVersion++;
                    });
                    btn.Enabled = editable && item.Available;
                    Color border = item.IsSelected ? tone : item.Available ? Edge : Color.Lerp(Edge, Deep, .4f);
                    Color fill = item.IsSelected ? Color.Lerp(Tile, tone, .16f) : item.LockedOut ? Deep : Tile;
                    btn.Color = fill;
                    btn.HoverColor = editable && item.Available ? Color.Lerp(Hover, tone, .20f) : fill;
                    btn.SelectedColor = fill;
                    btn.PressedColor = fill;
                    btn.OutlineColor = border;
                    btn.OutlineThickness = item.IsSelected ? 2 : 1;
                    btn.Frame.OutlineThickness = item.IsSelected ? 2 : 1;
                    btn.Frame.DisabledColor = fill;

                    Surface(btn, new(1, 1, stripe, cell.Height - 2), item.Available ? tone : Dim);

                    var iconFrame = Surface(btn, new(stripe + p, (cell.Height - iconSize) / 2, iconSize, iconSize), Deep, Color.Lerp(Edge, tone, item.IsSelected ? .75f : .35f));
                    DrawTierIcon(iconFrame, tier);

                    int tx = stripe + p + iconSize + p;
                    int tw = Math.Max(1, cell.Width - tx - p);
                    Label(btn, new(tx, p - 1, Math.Max(1, tw - badgeW), titleH), item.Name,
                        item.LockedOut || !item.Available ? Dim : Ink, GUIStyle.Font);
                    string rightBadge = item.IsSelected ? $"✓ +{item.Score}" : $"+{item.Score}";
                    Label(btn, new(cell.Width - p - badgeW, p - 1, badgeW, titleH), rightBadge,
                        item.IsSelected ? tone : Dim, GUIStyle.SmallFont, Alignment.CenterRight);

                    int bodyTop = p + titleH + gap;
                    Color effectColor = item.LockedOut || !item.Available ? Dim : item.Quote.Length > 0 ? Color.Lerp(Ink, tone, .18f) : Sub;
                    var effectLabel = Label(btn, new(tx, bodyTop, tw, item.EffectH), item.Desc, effectColor, GUIStyle.SmallFont, Alignment.TopLeft, wrap: true);
                    effectLabel.CalculateHeightFromText();

                    if (item.Quote.Length > 0)
                    {
                        var quoteLabel = Label(btn, new(tx, bodyTop + item.EffectH + gap, tw, item.QuoteH), item.Quote, Dim, GUIStyle.SmallFont, Alignment.TopLeft, wrap: true);
                        quoteLabel.CalculateHeightFromText();
                    }

                    btn.ToolTip = item.Quote.Length > 0 ? $"{item.Name} (+{item.Score})\n{item.Desc}\n\n{item.Quote}" : $"{item.Name} (+{item.Score})\n{item.Desc}";
                }
            }
        }
    }

    private static int MeasureWrappedHeight(string text, int width, GUIFont font)
    {
        if (string.IsNullOrEmpty(text)) { return 0; }
        int safeWidth = Math.Max(20, width);
        string wrapped = font.WrapText(text, safeWidth);
        return Math.Max(14, (int)Math.Ceiling(font.MeasureString(wrapped).Y));
    }

    private void RenderSelectedColumn()
    {
        int p = Math.Max(4, GUI.IntScale(7));
        int w = selectedColumn.Rect.Width, h = selectedColumn.Rect.Height;
        int innerW = Math.Max(1, w - p * 2);
        int titleH = Math.Max(18, GUI.IntScale(24));
        int scoreBoxH = Math.Max(34, GUI.IntScale(44));
        int totalScore = ContractRuntime.Rules.TotalScore(EffectiveSelection);
        bool dangerous = totalScore >= DangerScoreThreshold;
        int warnH = dangerous ? Math.Max(38, GUI.IntScale(46)) : 0;
        int hintH = Math.Max(16, GUI.IntScale(20));

        selectedList.RectTransform.Parent = null;
        selectedColumn.ClearChildren();
        Surface(selectedColumn, new(0, 0, w, h), Panel, Edge);

        // Header
        var selectedDefs = ContractRuntime.Rules.OrderedContracts
            .Where(c => EffectiveSelection.Contains(c.Id))
            .OrderByDescending(c => ContractRuntime.Rules.Tiers.TryGetValue(c.Tier, out var t) ? t.Order : 0)
            .ThenBy(c => ContractRuntime.ContractText(c.Id + ".name", c.Id), StringComparer.OrdinalIgnoreCase)
            .ToArray();

        Surface(selectedColumn, new(p, p, Math.Max(2, GUI.IntScale(3)), titleH - 4), dangerous ? Red : Cyan);
        Label(selectedColumn, new(p * 2 + 2, p, innerW - p * 2, titleH),
            $"{ContractRuntime.ContractUi("selected_panel")} ({selectedDefs.Length})", Ink, GUIStyle.SubHeadingFont);

        // Total score summary card
        int y = p * 2 + titleH;
        Color scoreColor = totalScore == 0 ? Dim : dangerous ? Red : totalScore >= 20 ? Amber : Green;
        var scoreBox = Surface(selectedColumn, new(p, y, innerW, scoreBoxH), Tint(scoreColor), Color.Lerp(Edge, scoreColor, .65f));
        Label(scoreBox, new(p, 0, innerW / 2, scoreBoxH), ContractRuntime.ContractUi("total_score"), Ink, GUIStyle.Font);
        Label(scoreBox, new(innerW / 2, 0, innerW - innerW / 2 - p, scoreBoxH), totalScore.ToString(), scoreColor, GUIStyle.SubHeadingFont, Alignment.CenterRight);
        y += scoreBoxH + p;

        // Danger warning banner when totalScore >= 40
        if (dangerous)
        {
            var warnBox = Surface(selectedColumn, new(p, y, innerW, warnH), Color.Lerp(Deep, Red, .24f), Red);
            Label(warnBox, new(p, 0, Math.Max(1, innerW - p * 2), warnH),
                ContractRuntime.ContractUi("danger_warning"), Red, GUIStyle.SmallFont, Alignment.Center, wrap: true);
            y += warnH + p;
        }

        // Scrollable list of selected contracts (tooltip shows EFFECT ONLY, no flavor quote)
        int listH = Math.Max(40, h - y - hintH - p * 2);
        selectedList.RectTransform.Parent = selectedColumn.RectTransform;
        selectedList.RectTransform.Resize(new Point(innerW, listH));
        selectedList.RectTransform.AbsoluteOffset = new Point(p, y);
        selectedList.ScrollBarVisible = false;
        selectedList.UpdateDimensions();
        selectedList.Content.ClearChildren();

        if (selectedDefs.Length == 0)
        {
            Label(selectedList.Content, new(0, 0, Math.Max(1, selectedList.Content.Rect.Width), GUI.IntScale(32)),
                ContractRuntime.ContractUi("selected_empty"), Dim, align: Alignment.Center);
        }
        else
        {
            int itemW = Math.Max(1, selectedList.Content.Rect.Width);
            int itemH = Math.Max(26, GUI.IntScale(30));
            int stripe = Math.Max(3, GUI.IntScale(4));
            bool editable = CanEditDraft;
            foreach (var def in selectedDefs)
            {
                var tier = ContractRuntime.Rules.Tiers[def.Tier];
                Color tone = XMLExtensions.ParseColor(tier.Color);
                int score = ContractRuntime.Rules.GetScore(def);
                string name = ContractRuntime.ContractText(def.Id + ".name", def.Id);
                string effectOnly = ContractRuntime.ContractText(def.Id + ".desc");
                if (ContractRuntime.Rules.TryResolveEvent(def, ContractRuntime.State.Missions, out _, out string variantKey) &&
                    variantKey.Length > 0)
                {
                    effectOnly = TextManager.Get(variantKey).Fallback(variantKey).Value + "\n" + effectOnly;
                }

                var rowBtn = Button(selectedList.Content, new(0, 0, itemW, itemH), "", () =>
                {
                    if (!editable) { return; }
                    ContractRuntime.DraftSelection.Remove(def.Id);
                    draftVersion++;
                });
                rowBtn.Enabled = editable;
                rowBtn.Color = Tile;
                rowBtn.HoverColor = editable ? Color.Lerp(Hover, Red, .18f) : Tile;
                rowBtn.SelectedColor = Tile;
                rowBtn.PressedColor = Tile;
                rowBtn.OutlineColor = Color.Lerp(Edge, tone, .45f);
                rowBtn.Frame.DisabledColor = Tile;
                rowBtn.ToolTip = effectOnly;

                Surface(rowBtn, new(1, 1, stripe, itemH - 2), tone);
                Label(rowBtn, new(stripe + p, 0, Math.Max(1, itemW - stripe - p - GUI.IntScale(38)), itemH), name, Ink, GUIStyle.SmallFont);
                Label(rowBtn, new(itemW - GUI.IntScale(36), 0, GUI.IntScale(30), itemH), $"+{score}", tone, GUIStyle.SmallFont, Alignment.CenterRight);
            }
        }
        selectedList.UpdateScrollBarSize();
        selectedList.ScrollBarVisible = selectedList.BarSize < 1f;
        selectedList.UpdateDimensions();

        // Bottom hint
        Label(selectedColumn, new(p, h - hintH - p, innerW, hintH),
            ContractRuntime.ContractUi("selected_hint"), Dim, GUIStyle.SmallFont, Alignment.Center);
    }

    private void RenderExtraPanel()
    {
        int p = Math.Max(6, GUI.IntScale(10));
        int w = extraPanel.Rect.Width, h = extraPanel.Rect.Height;
        int headH = Math.Max(34, GUI.IntScale(44));
        var state = ContractRuntime.State;
        var extraState = state.ExtraState;

        extraEnemyList.RectTransform.Parent = null;
        extraContractList.RectTransform.Parent = null;
        extraPanel.ClearChildren();
        Surface(extraPanel, new(0, 0, w, h), Panel, Edge);

        var (statusKey, statusColor) = extraState switch
        {
            ExtraReinforceState.Locked => ("extra_status_locked", Dim),
            ExtraReinforceState.Available => ("extra_status_available", Amber),
            ExtraReinforceState.Summoned => ("extra_status_summoned", Red),
            ExtraReinforceState.Abandoned => ("extra_status_abandoned", Green),
            ExtraReinforceState.Cleared => ("extra_status_cleared", Green),
            _ => ("extra_status_locked", Dim)
        };

        // Top header bar
        var head = Surface(extraPanel, new(p, p, Math.Max(1, w - p * 2), headH), Tile, Color.Lerp(Edge, statusColor, .45f));
        Surface(head, new(0, 0, Math.Max(3, GUI.IntScale(4)), headH), statusColor);
        string titleText = ContractRuntime.ContractUi("extra_title");
        int badgeW = Math.Clamp(GUI.IntScale(140), 96, head.Rect.Width / 3);
        Label(head, new(p + 4, 0, Math.Max(1, head.Rect.Width - badgeW - p * 2), headH), titleText, Ink, GUIStyle.SubHeadingFont);
        var badge = Surface(head, new(head.Rect.Width - badgeW - p / 2, p / 2, badgeW, Math.Max(18, headH - p)),
            Tint(statusColor), statusColor);
        Label(badge, new(4, 0, Math.Max(1, badge.Rect.Width - 8), badge.Rect.Height),
            ContractRuntime.ContractUi(statusKey), statusColor, GUIStyle.Font, Alignment.Center);

        int contentY = p + headH + p;
        int contentH = Math.Max(40, h - contentY - p);
        int leftW = Math.Max(1, (w - p * 3) * 60 / 100);
        int rightW = Math.Max(1, w - p * 3 - leftW);
        var leftCard = Surface(extraPanel, new(p, contentY, leftW, contentH), Deep, Edge);
        var rightCard = Surface(extraPanel, new(p * 2 + leftW, contentY, rightW, contentH), Deep, Edge);

        // Left: Enemy composition & live count
        var entries = ContractRuntime.GetExtraEnemyEntries(state.ExtraEventId, out int parsedTotal);
        int displayTotal = state.ExtraTotal > 0 ? state.ExtraTotal : parsedTotal;
        int sumH = Math.Max(42, GUI.IntScale(52));
        var sumBox = Surface(leftCard, new(p, p, Math.Max(1, leftW - p * 2), sumH), Tile, Color.Lerp(Edge, statusColor, .4f));

        string sumText = extraState switch
        {
            ExtraReinforceState.Summoned when state.ExtraSpawned < displayTotal =>
                ContractRuntime.ContractUi("extra_waiting_spawn")
                    .Replace("[spawned]", state.ExtraSpawned.ToString())
                    .Replace("[total]", displayTotal.ToString()),
            ExtraReinforceState.Summoned =>
                ContractRuntime.ContractUi("extra_alive")
                    .Replace("[alive]", state.ExtraAlive.ToString())
                    .Replace("[spawned]", state.ExtraSpawned.ToString())
                    .Replace("[total]", displayTotal.ToString()),
            _ =>
                ContractRuntime.ContractUi("extra_total")
                    .Replace("[count]", displayTotal.ToString())
        };
        Label(sumBox, new(p, 0, Math.Max(1, sumBox.Rect.Width - p * 2), extraState == ExtraReinforceState.Summoned ? sumH - GUI.IntScale(12) : sumH),
            sumText, extraState == ExtraReinforceState.Summoned ? Red : Ink, GUIStyle.SubHeadingFont);

        if (extraState == ExtraReinforceState.Summoned && displayTotal > 0)
        {
            int barW = Math.Max(1, sumBox.Rect.Width - p * 2);
            int barH = Math.Max(5, GUI.IntScale(7));
            var barBg = Surface(sumBox, new(p, sumH - barH - Math.Max(4, p / 2), barW, barH), Deep, Edge);
            float ratio = Math.Clamp((float)state.ExtraAlive / Math.Max(1, displayTotal), 0f, 1f);
            int fillW = (int)MathF.Round(barW * ratio);
            if (fillW > 0)
            {
                Surface(barBg, new(0, 0, fillW, barH), Red);
            }
        }

        int listY = p + sumH + p;
        int listH = Math.Max(30, contentH - listY - p);
        extraEnemyList.RectTransform.Parent = leftCard.RectTransform;
        extraEnemyList.RectTransform.Resize(new Point(Math.Max(1, leftW - p * 2), listH));
        extraEnemyList.RectTransform.AbsoluteOffset = new Point(p, listY);
        extraEnemyList.ScrollBarVisible = false;
        extraEnemyList.UpdateDimensions();
        extraEnemyList.Content.ClearChildren();

        if (entries.Count == 0)
        {
            Label(extraEnemyList.Content, new(0, 0, Math.Max(1, extraEnemyList.Content.Rect.Width), GUI.IntScale(40)),
                ContractRuntime.ContractUi("extra_empty"), Dim, align: Alignment.Center, wrap: true);
        }
        else
        {
            int ew = Math.Max(1, extraEnemyList.Content.Rect.Width);
            int cols = ew >= GUI.IntScale(520) ? 2 : 1;
            int cardH = Math.Max(54, GUI.IntScale(64));
            int stripe = Math.Max(3, GUI.IntScale(4));
            int countW = Math.Max(48, GUI.IntScale(62));

            for (int i = 0; i < entries.Count; i += cols)
            {
                var row = new GUIFrame(At(extraEnemyList.Content, new(0, 0, ew, cardH)), style: null)
                {
                    Color = Color.Transparent, CanBeFocused = false
                };
                var rowBox = new Box(0, 0, ew, cardH);
                for (int col = 0; col < cols && i + col < entries.Count; col++)
                {
                    var entry = entries[i + col];
                    Color tone = entry.IsElite ? Amber : Cyan;
                    var cell = rowBox.Cell(col, cols, p / 2 + 2);
                    var card = Surface(row, cell, Tile, Color.Lerp(Edge, tone, .45f));
                    Surface(card, new(0, 0, stripe, cardH), tone);
                    int tx = stripe + p;
                    int tw = Math.Max(1, cell.Width - tx - countW - p);
                    Label(card, new(tx, p / 2, tw, cardH / 2), entry.DisplayName, Ink, GUIStyle.Font);
                    string roleText = ContractRuntime.ContractUi(entry.IsElite ? "extra_elite" : "extra_normal");
                    Label(card, new(tx, cardH / 2 - 2, tw, cardH / 2), roleText, tone, GUIStyle.SmallFont);
                    Label(card, new(cell.Width - countW - p / 2, 0, countW, cardH), $"×{entry.Count}", tone, GUIStyle.SubHeadingFont, Alignment.CenterRight);
                }
            }
        }
        extraEnemyList.UpdateScrollBarSize();
        extraEnemyList.ScrollBarVisible = extraEnemyList.BarSize < 1f;
        extraEnemyList.UpdateDimensions();

        // Right: Effect rules & active contracts list
        int rInnerW = Math.Max(1, rightW - p * 2);
        int sectionTitleH = Math.Max(20, GUI.IntScale(26));
        Surface(rightCard, new(p, p, Math.Max(2, GUI.IntScale(3)), sectionTitleH - 4), Amber);
        Label(rightCard, new(p * 2, p, rInnerW - p, sectionTitleH), ContractRuntime.ContractUi("extra_rules_title"), Ink, GUIStyle.SubHeadingFont);

        string rulesBody = ContractRuntime.ContractUi("extra_rules_body");
        int rulesH = Math.Max(GUI.IntScale(56), MeasureWrappedHeight(rulesBody, rInnerW - p * 2, GUIStyle.SmallFont) + p * 2);
        var rulesBox = Surface(rightCard, new(p, p * 2 + sectionTitleH, rInnerW, rulesH), Tile, Edge);
        var rulesLabel = Label(rulesBox, new(p, p / 2, Math.Max(1, rInnerW - p * 2), rulesH - p), rulesBody, Sub, GUIStyle.SmallFont, Alignment.TopLeft, wrap: true);
        rulesLabel.CalculateHeightFromText();

        int activeTop = p * 3 + sectionTitleH + rulesH;
        if (state.EffectsCleared)
        {
            int doneH = Math.Max(42, GUI.IntScale(52));
            var doneBox = Surface(rightCard, new(p, activeTop, rInnerW, doneH), Tint(Green), Green);
            Label(doneBox, new(p, 0, Math.Max(1, rInnerW - p * 2), doneH),
                ContractRuntime.ContractUi("extra_effects_cleared"), Green, GUIStyle.Font, Alignment.Center, wrap: true);
            activeTop += doneH + p;
        }
        else if (extraState == ExtraReinforceState.Summoned && state.Locked && state.Confirmed.Count > 0)
        {
            int noteH = Math.Max(28, GUI.IntScale(34));
            var noteBox = Surface(rightCard, new(p, activeTop, rInnerW, noteH), Tint(Red), Color.Lerp(Edge, Red, .5f));
            Label(noteBox, new(p, 0, Math.Max(1, rInnerW - p * 2), noteH),
                ContractRuntime.ContractUi("extra_effects_active_note"), Red, GUIStyle.SmallFont, Alignment.Center, wrap: true);
            activeTop += noteH + p;
        }

        int activeCount = state.Locked && !state.EffectsCleared ? state.Confirmed.Count : 0;
        Surface(rightCard, new(p, activeTop, Math.Max(2, GUI.IntScale(3)), sectionTitleH - 4), activeCount > 0 ? Red : Dim);
        Label(rightCard, new(p * 2, activeTop, rInnerW - p, sectionTitleH),
            ContractRuntime.ContractUi("extra_active_contracts").Replace("[count]", activeCount.ToString()),
            Ink, GUIStyle.SubHeadingFont);

        int clY = activeTop + sectionTitleH + Math.Max(4, p / 2);
        int clH = Math.Max(30, contentH - clY - p);
        extraContractList.RectTransform.Parent = rightCard.RectTransform;
        extraContractList.RectTransform.Resize(new Point(rInnerW, clH));
        extraContractList.RectTransform.AbsoluteOffset = new Point(p, clY);
        extraContractList.ScrollBarVisible = false;
        extraContractList.UpdateDimensions();
        extraContractList.Content.ClearChildren();

        if (activeCount == 0)
        {
            Label(extraContractList.Content, new(0, 0, Math.Max(1, extraContractList.Content.Rect.Width), GUI.IntScale(32)),
                ContractRuntime.ContractUi(state.EffectsCleared ? "extra_effects_cleared" : "extra_no_active"),
                state.EffectsCleared ? Green : Dim, align: Alignment.Center, wrap: true);
        }
        else
        {
            int cw = Math.Max(1, extraContractList.Content.Rect.Width);
            int rowH = Math.Max(24, GUI.IntScale(28));
            int stripe = Math.Max(3, GUI.IntScale(4));
            var activeDefs = ContractRuntime.Rules.OrderedContracts
                .Where(c => state.Confirmed.Contains(c.Id))
                .OrderByDescending(c => ContractRuntime.Rules.Tiers.TryGetValue(c.Tier, out var t) ? t.Order : 0)
                .ToArray();
            foreach (var def in activeDefs)
            {
                var tier = ContractRuntime.Rules.Tiers[def.Tier];
                Color tone = XMLExtensions.ParseColor(tier.Color);
                var row = Surface(extraContractList.Content, new(0, 0, cw, rowH), Tile, Color.Lerp(Edge, tone, .4f));
                Surface(row, new(0, 0, stripe, rowH), tone);
                string cName = ContractRuntime.ContractText(def.Id + ".name", def.Id);
                Label(row, new(stripe + p, 0, Math.Max(1, cw - stripe - p * 2), rowH), cName, Ink, GUIStyle.SmallFont);
                row.ToolTip = ContractRuntime.ContractText(def.Id + ".desc");
            }
        }
        extraContractList.UpdateScrollBarSize();
        extraContractList.ScrollBarVisible = extraContractList.BarSize < 1f;
        extraContractList.UpdateDimensions();
    }

    private void RenderFooter()
    {
        footer.ClearChildren();
        int p = Math.Max(4, GUI.IntScale(8));
        int w = footer.Rect.Width, h = footer.Rect.Height;
        int btnH = Math.Max(22, h - p * 2);
        var state = ContractRuntime.State;
        bool inRound = !string.IsNullOrEmpty(ContractRuntime.Round);
        bool atTerminal = terminalId != 0;
        bool canSelect = ContractRuntime.LocalCanSelectContracts();

        string statusText;
        Color statusColor;
        var buttons = new List<(string Label, Color Accent, bool Enabled, Action Run)>();
        int btnW = showExtraView ? GUI.IntScale(190) : GUI.IntScale(150);

        if (showExtraView)
        {
            bool canManageExtra = ContractRuntime.LocalCanManageExtraEnemies();
            int totalEnemies = state.ExtraTotal > 0 ? state.ExtraTotal : 0;
            switch (state.ExtraState)
            {
                case ExtraReinforceState.Locked:
                    statusText = ContractRuntime.ContractUi("extra_hint_locked");
                    statusColor = Amber;
                    break;
                case ExtraReinforceState.Available:
                    statusText = canManageExtra
                        ? ContractRuntime.ContractUi("extra_hint_available")
                        : ContractRuntime.ContractUi("extra_hint_permission");
                    statusColor = canManageExtra ? Amber : Dim;
                    buttons.Add((ContractRuntime.ContractUi("extra_abandon"), Amber, canManageExtra, PromptAbandonExtra));
                    buttons.Add((ContractRuntime.ContractUi("extra_summon"), Red, canManageExtra, () => PromptSummonExtra(totalEnemies)));
                    break;
                case ExtraReinforceState.Summoned:
                    statusText = ContractRuntime.ContractUi("extra_effects_active_note");
                    statusColor = Red;
                    break;
                case ExtraReinforceState.Abandoned:
                case ExtraReinforceState.Cleared:
                    statusText = ContractRuntime.ContractUi("extra_effects_cleared");
                    statusColor = Green;
                    break;
                default:
                    statusText = ContractRuntime.ContractUi("extra_empty");
                    statusColor = Dim;
                    break;
            }
        }
        else if (!inRound)
        {
            statusText = ContractRuntime.ContractUi("no_round");
            statusColor = Dim;
        }
        else if (!state.Locked)
        {
            int count = ContractRuntime.DraftSelection.Count;
            statusText = !atTerminal
                ? ContractRuntime.ContractUi("visit_terminal")
                : !canSelect
                    ? ContractRuntime.ContractUi("host_admin_only")
                    : $"{ContractRuntime.ContractUi("selected")}: {count}";
            statusColor = !atTerminal || !canSelect ? Amber : Ink;

            if (atTerminal)
            {
                buttons.Add((ContractRuntime.ContractUi("clear"), Red, canSelect && count > 0, () =>
                {
                    ContractRuntime.DraftSelection.Clear();
                    draftVersion++;
                }));
                buttons.Add((ContractRuntime.ContractUi("confirm"), Green, canSelect, PromptConfirm));
            }
        }
        else if (!state.Claimed)
        {
            bool hasRewards = ContractRuntime.Rules.HasAnyRewards(state.Confirmed);
            statusText = !hasRewards
                ? ContractRuntime.ContractUi("locked_none")
                : !atTerminal
                    ? ContractRuntime.ContractUi("visit_terminal")
                    : state.HasKeycard
                        ? ContractRuntime.ContractUi("keycard_ready")
                        : ContractRuntime.ContractUi("keycard_missing");
            if (state.EffectsCleared)
            {
                statusText = ContractRuntime.ContractUi("extra_effects_cleared") + "  |  " + statusText;
            }
            statusColor = !hasRewards ? Dim : state.HasKeycard && atTerminal ? Green : Amber;

            if (atTerminal && hasRewards)
            {
                buttons.Add((ContractRuntime.ContractUi("claim"), Green, state.HasKeycard, () =>
                {
                    ContractRuntime.RequestClaim(terminalId);
                }));
            }
        }
        else
        {
            statusText = state.EffectsCleared
                ? ContractRuntime.ContractUi("extra_effects_cleared") + "  |  " + ContractRuntime.ContractUi("claimed")
                : ContractRuntime.ContractUi("claimed");
            statusColor = Green;
        }

        int totalBtnW = buttons.Count == 0 ? 0 : Math.Min(w * 2 / 3, buttons.Count * btnW + (buttons.Count - 1) * p);
        Label(footer, new(p, 0, Math.Max(1, w - totalBtnW - p * 3), h), statusText, statusColor, GUIStyle.Font);

        if (buttons.Count > 0)
        {
            var area = new Box(w - totalBtnW - p, p, totalBtnW, btnH);
            for (int i = 0; i < buttons.Count; i++)
            {
                var bSpec = buttons[i];
                var b = Button(footer, area.Cell(i, buttons.Count, p), bSpec.Label, bSpec.Run);
                b.Enabled = bSpec.Enabled;
                Paint(b, false, bSpec.Enabled ? bSpec.Accent : Dim, bSpec.Enabled);
                b.TextColor = bSpec.Enabled ? bSpec.Accent : Dim;
            }
        }
    }

    private void ApplyPreset(ContractPreset preset)
    {
        ContractRuntime.DraftSelection.Clear();
        int skipped = 0;
        foreach (string id in preset.ContractIds)
        {
            if (ContractRuntime.Rules.Contracts.TryGetValue(id, out var def) &&
                ContractRuntime.Rules.TryResolveEvent(def, ContractRuntime.State.Missions, out _, out _))
            {
                ContractRuntime.DraftSelection.Add(id);
            }
            else
            {
                skipped++;
            }
        }
        GUI.AddMessage(ContractRuntime.ContractUi("preset_applied").Replace("[name]", preset.Name), GUIStyle.Green);
        if (skipped > 0)
        {
            GUI.AddMessage(ContractRuntime.ContractUi("preset_skipped").Replace("[count]", skipped.ToString()), GUIStyle.Orange);
        }
        draftVersion++;
    }

    internal bool TryCloseModal()
    {
        if (modalOverlay == null) { return false; }
        if (modalInput != null && GUI.KeyboardDispatcher?.Subscriber == modalInput)
        {
            GUI.KeyboardDispatcher.Subscriber = null;
        }
        modalInput = null;
        modalOverlay.RemoveFromGUIUpdateList();
        modalOverlay.ClearChildren();
        modalOverlay.RectTransform.Parent = null;
        modalOverlay = null;
        return true;
    }

    private void PromptSummonExtra(int count)
    {
        if (!ContractRuntime.LocalCanManageExtraEnemies()) { return; }
        string body = ContractRuntime.ContractUi("extra_summon_body").Replace("[count]", count.ToString());
        var overlay = CreateOverlay(out var card, ContractRuntime.ContractUi("extra_summon_title"), Red, 460, 230);
        int p = Math.Max(8, GUI.IntScale(14));
        int cw = card.Rect.Width, ch = card.Rect.Height;
        int headH = Math.Max(28, GUI.IntScale(36));
        int btnH = Math.Max(28, GUI.IntScale(36));
        Label(card, new(p, headH + p, cw - p * 2, ch - headH - btnH - p * 3), body, Ink, GUIStyle.Font, Alignment.Center, wrap: true);
        var btnRow = new Box(p, ch - btnH - p, cw - p * 2, btnH);
        var yes = Button(card, btnRow.Cell(0, 2, p), ContractRuntime.ContractUi("extra_summon_yes"), () =>
        {
            TryCloseModal();
            ContractRuntime.RequestExtraAction(ContractAction.SummonExtra);
        });
        Paint(yes, false, Red, true);
        yes.TextColor = Red;
        var no = Button(card, btnRow.Cell(1, 2, p), ContractRuntime.ContractUi("confirm_no"), () => TryCloseModal());
        Paint(no, false, Focus, false);
        no.TextColor = Ink;
        modalOverlay = overlay;
    }

    private void PromptAbandonExtra()
    {
        if (!ContractRuntime.LocalCanManageExtraEnemies()) { return; }
        string body = ContractRuntime.ContractUi("extra_abandon_body");
        var overlay = CreateOverlay(out var card, ContractRuntime.ContractUi("extra_abandon_title"), Amber, 460, 230);
        int p = Math.Max(8, GUI.IntScale(14));
        int cw = card.Rect.Width, ch = card.Rect.Height;
        int headH = Math.Max(28, GUI.IntScale(36));
        int btnH = Math.Max(28, GUI.IntScale(36));
        Label(card, new(p, headH + p, cw - p * 2, ch - headH - btnH - p * 3), body, Ink, GUIStyle.Font, Alignment.Center, wrap: true);
        var btnRow = new Box(p, ch - btnH - p, cw - p * 2, btnH);
        var yes = Button(card, btnRow.Cell(0, 2, p), ContractRuntime.ContractUi("extra_abandon_yes"), () =>
        {
            TryCloseModal();
            ContractRuntime.RequestExtraAction(ContractAction.AbandonExtra);
        });
        Paint(yes, false, Amber, true);
        yes.TextColor = Amber;
        var no = Button(card, btnRow.Cell(1, 2, p), ContractRuntime.ContractUi("confirm_no"), () => TryCloseModal());
        Paint(no, false, Focus, false);
        no.TextColor = Ink;
        modalOverlay = overlay;
    }

    private void PromptConfirm()
    {
        int count = ContractRuntime.DraftSelection.Count;
        string body = count > 0
            ? ContractRuntime.ContractUi("confirm_body").Replace("[count]", count.ToString())
            : ContractRuntime.ContractUi("confirm_empty");
        var overlay = CreateOverlay(out var card, ContractRuntime.ContractUi("confirm_title"), QuestStyle.Amber, 420, 210);
        int p = Math.Max(8, GUI.IntScale(14));
        int cw = card.Rect.Width, ch = card.Rect.Height;
        int headH = Math.Max(28, GUI.IntScale(36));
        int btnH = Math.Max(28, GUI.IntScale(36));
        Label(card, new(p, headH + p, cw - p * 2, ch - headH - btnH - p * 3), body, Ink, GUIStyle.Font, Alignment.Center, wrap: true);
        var btnRow = new Box(p, ch - btnH - p, cw - p * 2, btnH);
        var yes = Button(card, btnRow.Cell(0, 2, p), ContractRuntime.ContractUi("confirm_yes"), () =>
        {
            TryCloseModal();
            ContractRuntime.RequestConfirm(terminalId);
        });
        Paint(yes, false, Green, true);
        yes.TextColor = Green;
        var no = Button(card, btnRow.Cell(1, 2, p), ContractRuntime.ContractUi("confirm_no"), () => TryCloseModal());
        Paint(no, false, Red, false);
        no.TextColor = Ink;
        modalOverlay = overlay;
    }

    private void PromptNewPreset() => OpenNamePrompt(ContractRuntime.ContractUi("preset_new"), "", raw =>
    {
        if (ContractRuntime.Presets.TryAdd(raw, EffectiveSelection, out string errorKey))
        {
            selectedPreset = ContractPresets.NormalizeName(raw);
            GUI.AddMessage(ContractRuntime.ContractUi("preset_saved").Replace("[name]", selectedPreset), GUIStyle.Green);
            presetVersion++;
            return true;
        }
        GUI.AddMessage(ContractRuntime.ContractUi(errorKey), GUIStyle.Orange);
        return false;
    });

    private void PromptRenamePreset()
    {
        if (selectedPreset == null) { return; }
        string oldName = selectedPreset;
        OpenNamePrompt(ContractRuntime.ContractUi("preset_rename"), oldName, raw =>
        {
            if (ContractRuntime.Presets.TryRename(oldName, raw, out string errorKey))
            {
                selectedPreset = ContractPresets.NormalizeName(raw);
                GUI.AddMessage(ContractRuntime.ContractUi("preset_saved").Replace("[name]", selectedPreset), GUIStyle.Green);
                presetVersion++;
                return true;
            }
            GUI.AddMessage(ContractRuntime.ContractUi(errorKey), GUIStyle.Orange);
            return false;
        });
    }

    private void OpenNamePrompt(string title, string initial, Func<string, bool> onSubmit)
    {
        var overlay = CreateOverlay(out var card, title, QuestStyle.Green, 440, 220);
        int p = Math.Max(8, GUI.IntScale(14));
        int cw = card.Rect.Width, ch = card.Rect.Height;
        int headH = Math.Max(28, GUI.IntScale(36));
        int btnH = Math.Max(28, GUI.IntScale(36));
        int labelH = Math.Max(20, GUI.IntScale(24));
        int inputH = Math.Max(28, GUI.IntScale(36));

        Label(card, new(p, headH + p, cw - p * 2, labelH), ContractRuntime.ContractUi("preset_prompt"), Sub, GUIStyle.SmallFont);
        var input = new GUITextBox(
            At(card, new(p, headH + p + labelH + Math.Max(4, p / 2), cw - p * 2, inputH)),
            initial, textAlignment: Alignment.CenterLeft)
        {
            MaxTextLength = ContractPresets.MaxNameLength,
            Color = Deep,
            OutlineColor = Focus,
            TextColor = Ink
        };
        input.Select();
        input.OnEnterPressed += (tb, _) =>
        {
            if (onSubmit(tb.Text)) { TryCloseModal(); }
            return true;
        };

        var btnRow = new Box(p, ch - btnH - p, cw - p * 2, btnH);
        var yes = Button(card, btnRow.Cell(0, 2, p), ContractRuntime.ContractUi("confirm_yes"), () =>
        {
            if (onSubmit(input.Text)) { TryCloseModal(); }
        });
        Paint(yes, false, Green, true);
        yes.TextColor = Green;
        var no = Button(card, btnRow.Cell(1, 2, p), ContractRuntime.ContractUi("confirm_no"), () => TryCloseModal());
        Paint(no, false, Red, false);
        no.TextColor = Ink;

        modalInput = input;
        modalOverlay = overlay;
    }

    private GUIFrame CreateOverlay(out GUIFrame card, string title, Color accent, int baseW, int baseH)
    {
        TryCloseModal();
        int ow = Math.Max(1, GameMain.GraphicsWidth);
        int oh = Math.Max(1, GameMain.GraphicsHeight);
        var overlay = new GUIFrame(new RectTransform(new Point(ow, oh), GUI.Canvas, Anchor.Center, isFixedSize: true), style: null)
        {
            Color = new Color(6, 10, 8, 195),
            HoverColor = new Color(6, 10, 8, 195),
            SelectedColor = new Color(6, 10, 8, 195),
            PressedColor = new Color(6, 10, 8, 195),
            CanBeFocused = true
        };
        int cw = Math.Clamp(GUI.IntScale(baseW), 280, Math.Max(280, ow - 40));
        int ch = Math.Clamp(GUI.IntScale(baseH), 160, Math.Max(160, oh - 40));
        card = new GUIFrame(new RectTransform(new Point(cw, ch), overlay.RectTransform, Anchor.Center, isFixedSize: true), style: null)
        {
            Color = Panel,
            HoverColor = Panel,
            SelectedColor = Panel,
            PressedColor = Panel,
            OutlineColor = accent,
            OutlineThickness = 2,
            CanBeFocused = true
        };
        int headH = Math.Max(28, GUI.IntScale(36));
        int p = Math.Max(8, GUI.IntScale(14));
        var head = Surface(card, new(0, 0, cw, headH), Tile, Edge);
        Surface(head, new(0, 0, Math.Max(3, GUI.IntScale(4)), headH), accent);
        Label(head, new(p, 0, cw - p * 2, headH), title, Ink, GUIStyle.SubHeadingFont);
        return overlay;
    }

    private static void DrawTierIcon(GUIComponent cell, ContractTier tier)
    {
        var spr = ContractRuntime.GetTierIcon(tier);
        if (spr == null) { return; }
        spr.EnsureLazyLoaded();
        if (spr.Texture is not { IsDisposed: false }) { return; }
        new GUIImage(new RectTransform(new Vector2(.86f), cell.RectTransform, Anchor.Center), spr, scaleToFit: true)
        {
            CanBeFocused = false
        };
    }

    private static void DrawItemSprite(GUIComponent cell, ItemPrefab? prefab)
    {
        var spr = prefab?.InventoryIcon ?? prefab?.Sprite;
        if (spr == null) { return; }
        spr.EnsureLazyLoaded();
        if (spr.Texture is not { IsDisposed: false }) { return; }
        new GUIImage(new RectTransform(new Vector2(.86f), cell.RectTransform, Anchor.Center), spr, scaleToFit: true)
        {
            CanBeFocused = false,
            Color = prefab!.InventoryIcon != null ? prefab.InventoryIconColor : prefab.SpriteColor
        };
    }

    internal void Close()
    {
        TryCloseModal();
        RemoveFromGUIUpdateList();
        ClearChildren();
        RectTransform.Parent = null;
    }
}
