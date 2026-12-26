using static DeepDivingArmory.Quests.QuestStyle;

namespace DeepDivingArmory.Quests;

internal sealed partial class QuestPanel
{
    private void RefreshDetail()
    {
        header.ClearChildren();
        actions.ClearChildren();
        if (selected == null || !QuestRuntime.Rules.Quests.TryGetValue(selected, out var q))
        {
            string? owner = publisher?.Id ?? npcFilter;
            if (owner != null && !QuestRuntime.State.IsNpcUnlocked(QuestRuntime.Rules, owner) &&
                QuestRuntime.Rules.Npcs.TryGetValue(owner, out var lockedNpc))
            {
                LockedNpcDetail(lockedNpc);
                return;
            }
            body.Content.ClearChildren();
            Label(header, new(layout.Padding, 0, header.Rect.Width - 2 * layout.Padding, header.Rect.Height), Text.Ui("empty"), Sub);
            return;
        }
        var npc = QuestRuntime.Rules.Npcs[q.Npc];
        var status = Status(q);
        Sender(q, npc, status);
        FillScroll(body, () =>
        {
            Description(q, Faction(npc));
            Objectives(q);
            RewardsBlock(q);
        });
        BuildActions(q, status);
    }

    private void LockedNpcDetail(Publisher npc)
    {
        int p = layout.Padding, w = header.Rect.Width, h = header.Rect.Height;
        Surface(header, new(0, 0, w, h), Tile, Edge);
        var (avatar, meta) = QuestLayout.Sender(w - 2 * p, h - 2 * p, p * 2);
        var icon = avatar with { X = p, Y = p };
        QuestStyle.Portrait(header, icon, npc, locked: true);
        int lockSize = Math.Max(14, Math.Min(24, icon.Width / 3));
        var lockBadge = Surface(header, new(icon.Right - lockSize - 2, icon.Bottom - lockSize - 2, lockSize, lockSize), Deep, Color.Lerp(Edge, Red, .55f));
        new GUICustomComponent(new RectTransform(Vector2.One, lockBadge.RectTransform), (sb, comp) =>
        {
            DrawLock(sb, comp.Rect, Color.Lerp(Red, Ink, .25f));
        }) { CanBeFocused = false };
        int tick = Math.Max(2, GUI.IntScale(3));
        Surface(header, new(p, p, icon.Width / 4, tick), Dim);
        Surface(header, new(p, p, tick, icon.Height / 4), Dim);
        Surface(header, new(icon.Right - icon.Width / 4, icon.Bottom - tick, icon.Width / 4, tick), Dim);
        Surface(header, new(icon.Right - tick, icon.Bottom - icon.Height / 4, tick, icon.Height / 4), Dim);

        int left = meta.X + p, end = w - p, line = meta.Height / 3;
        string name = Text.Npc(npc.Id, "name"), state = Text.Ui("locked");
        int badge = Math.Min(meta.Width / 4, Measure(state) + p * 3);
        int titleRoom = Math.Max(1, meta.Width - badge - p * 2);
        int titleWidth = Math.Min(titleRoom, Measure(name, GUIStyle.SubHeadingFont) + p);
        Label(header, new(left, p, titleWidth, line), Fit(name, GUIStyle.SubHeadingFont, titleWidth), Dim, GUIStyle.SubHeadingFont);
        Chip(header, new(end - badge, p, badge, line), state, Red);
        string role = Text.Npc(npc.Id, "role");
        Label(header, new(left, p + line, meta.Width, line), role.Length > 0 ? role : "", Sub, GUIStyle.Font);
        string faction = Text.Npc(npc.Id, "faction"), location = Text.Npc(npc.Id, "location");
        int y = p + 2 * line, tagH = meta.Height - 2 * line;
        int factionWidth = Math.Min(meta.Width / 2, Measure(faction) + p * 2);
        if (faction.Length > 0) { Chip(header, new(left, y, factionWidth, tagH), faction, Dim); left += factionWidth + p; }
        if (location.Length > 0) { Chip(header, new(left, y, Math.Min(end - left, Measure(location) + 2 * p), tagH), location, Sub); }

        Quest? reqQuest = npc.UnlockQuest.Length > 0 && QuestRuntime.Rules.Quests.TryGetValue(npc.UnlockQuest, out var rq) ? rq : null;
        FillScroll(body, () =>
        {
            var block = Section("npc_locked_section", Red, out int by);
            int bw = block.Rect.Width - 2 * p;
            if (reqQuest != null && QuestRuntime.Rules.Npcs.TryGetValue(reqQuest.Npc, out var ownerNpc))
            {
                string ownerName = Text.Npc(ownerNpc.Id, "name");
                string questTitle = Text.Title(reqQuest.Id);
                string desc = Text.Ui(npc.RemoteOnly ? "npc_locked_desc_remote" : "npc_locked_desc")
                    .Replace("[owner]", ownerName)
                    .Replace("[quest]", questTitle);
                by += Paragraph(block, p, by, bw, desc, Ink, GUIStyle.Font) + p;

                var reqStatus = Status(reqQuest);
                Color statusTone = Tone(reqStatus);
                bool canJump = CanJumpToQuest(reqQuest);
                string jumpLabel = Text.Ui("npc_locked_goto");
                int btnW = canJump ? Math.Min(bw / 4, Math.Max(GUI.IntScale(92), Measure(jumpLabel, GUIStyle.Font) + 4 * p)) : 0;
                int slot = Math.Max(1, Math.Min(bw / 6, GUI.IntScale(48)));
                int cardH = slot + 2 * p;
                var row = Surface(block, new(p, by, bw, cardH), Tile, Color.Lerp(Edge, statusTone, .45f));
                Surface(row, new(0, 0, Math.Max(2, GUI.IntScale(3)), cardH), statusTone);
                QuestStyle.Portrait(row, new(p, p, slot, slot), ownerNpc);

                int infoX = p + slot + p;
                int infoW = Math.Max(1, bw - infoX - p - (canJump ? btnW + p : 0));
                int halfLine = Math.Max(12, slot / 2);
                string statusText = StatusText(reqStatus);
                int tagW = Math.Min(infoW / 3, Measure(statusText) + 2 * p);
                Label(row, new(infoX, p, Math.Max(1, infoW - tagW - p), halfLine),
                    Fit(questTitle, GUIStyle.Font, Math.Max(1, infoW - tagW - p)), Ink, GUIStyle.Font);
                Chip(row, new(infoX + infoW - tagW, p, tagW, halfLine), statusText, statusTone);
                Label(row, new(infoX, p + halfLine, infoW, halfLine),
                    Fit(ownerName + " · " + Text.Npc(ownerNpc.Id, "role"), GUIStyle.SmallFont, infoW), Sub);
                if (canJump)
                {
                    var btn = Button(row, new(bw - p - btnW, p, btnW, slot), jumpLabel, () => JumpToQuest(reqQuest));
                    Paint(btn, false, Amber, true);
                }
                by += cardH + p;
            }
            else
            {
                by += Paragraph(block, p, by, bw, Text.Ui("locked"), Sub, GUIStyle.Font) + p;
            }
            Finish(block, by);
        });

        string hint = LockedNpcHint(npc);
        Label(actions, new(0, 0, actions.Rect.Width, actions.Rect.Height), hint, Red);
    }

    private void Sender(Quest q, Publisher npc, QuestStatus status)
    {
        int p = layout.Padding, w = header.Rect.Width, h = header.Rect.Height;
        // RefreshDetail also removes the decorative fill from the persistent header.
        Surface(header, new(0, 0, w, h), Tile, Edge);
        var (avatar, meta) = QuestLayout.Sender(w - 2 * p, h - 2 * p, p * 2);
        var icon = avatar with { X = p, Y = p };
        QuestStyle.Portrait(header, icon, npc);
        var accent = Faction(npc);
        int tick = Math.Max(2, GUI.IntScale(3));
        Surface(header, new(p, p, icon.Width / 4, tick), accent);
        Surface(header, new(p, p, tick, icon.Height / 4), accent);
        Surface(header, new(icon.Right - icon.Width / 4, icon.Bottom - tick, icon.Width / 4, tick), accent);
        Surface(header, new(icon.Right - tick, icon.Bottom - icon.Height / 4, tick, icon.Height / 4), accent);
        int left = meta.X + p, end = w - p, line = meta.Height / 3;
        string title = Text.Title(q.Id), category = Text.Ui(q.Category), state = StatusText(status);
        int badge = Math.Min(meta.Width / 4, Measure(state) + p * 3);
        int cat = Math.Min(meta.Width / 4, Measure(category) + 2 * p);
        int titleRoom = Math.Max(1, meta.Width - badge - cat - p * 3);
        int titleWidth = Math.Min(titleRoom, Measure(title, GUIStyle.SubHeadingFont) + p);
        Label(header, new(left, p, titleWidth, line), Fit(title, GUIStyle.SubHeadingFont, titleWidth), Ink, GUIStyle.SubHeadingFont);
        Chip(header, new(left + titleWidth + p, p, cat, line), category, accent);
        Chip(header, new(end - badge, p, badge, line), state, Tone(status));
        string name = Text.Npc(npc.Id, "name");
        int nameWidth = Math.Min(meta.Width * 2 / 3, Measure(name, GUIStyle.Font) + p);
        Label(header, new(left, p + line, nameWidth, line), name, Ink, GUIStyle.Font);
        Label(header, new(left + nameWidth, p + line, meta.Width - nameWidth, line), "· " + Text.Npc(npc.Id, "role"), Sub);
        string faction = Text.Npc(npc.Id, "faction"), location = Text.Field(q.Id, "location");
        if (location.Length == 0) { location = Text.Npc(npc.Id, "location"); }
        int y = p + 2 * line, tagH = meta.Height - 2 * line;
        int factionWidth = Math.Min(meta.Width / 2, Measure(faction) + p * 2);
        if (faction.Length > 0) { Chip(header, new(left, y, factionWidth, tagH), faction, accent); left += factionWidth + p; }
        if (location.Length > 0) { Chip(header, new(left, y, Math.Min(end - left, Measure(location) + 2 * p), tagH), location, Sub); }
    }

    private GUIFrame Section(string key, Color accent, out int y, string note = "")
    {
        int p = layout.Padding, w = body.Content.Rect.Width, line = layout.Row;
        var section = Surface(body.Content, new(0, 0, w, line), Panel, Edge, inner: true);
        section.UserData = key;
        int mark = Math.Max(2, GUI.IntScale(3));
        Surface(section, new(p, p, mark, line - p), accent);
        int noteWidth = note.Length == 0 ? 0 : Math.Min(w / 2, Measure(note) + p);
        Label(section, new(2 * p + mark, p / 2, w - 4 * p - noteWidth - mark, line), Text.Ui(key), Ink, GUIStyle.SubHeadingFont);
        if (noteWidth > 0) { Label(section, new(w - p - noteWidth, p / 2, noteWidth, line), note, accent, align: Alignment.CenterRight); }
        Surface(section, new(p, line + p, w - 2 * p, 1), Edge);
        y = line + 2 * p;
        return section;
    }

    private static void Finish(GUIFrame frame, int height) =>
        frame.RectTransform.Resize(new Point(frame.Rect.Width, height), resizeChildren: true);

    private int Paragraph(GUIComponent parent, int x, int y, int width, string value, Color color, GUIFont font)
    {
        var text = Label(parent, new(x, y, width, layout.Row), value, color, font, wrap: true);
        text.CalculateHeightFromText();
        return Math.Max(layout.Row * 2 / 3, text.Rect.Height);
    }

    private void Description(Quest q, Color accent)
    {
        var block = Section("description", accent, out int y);
        int p = layout.Padding, width = block.Rect.Width - 2 * p;
        string desc = Text.Field(q.Id, "desc"), quote = Text.Field(q.Id, "quote");
        if (desc.Length > 0) { y += Paragraph(block, p, y, width, desc, Ink, GUIStyle.Font); }
        if (!string.IsNullOrWhiteSpace(quote))
        {
            string trimmed = quote.Trim();
            string quoted = trimmed.StartsWith('“') || trimmed.StartsWith('"') || trimmed.StartsWith('「')
                ? trimmed
                : $"“{trimmed}”";
            y += p;
            var box = Surface(block, new(p, y, width, 1), Tile);
            box.UserData = "quote";
            int height = Paragraph(box, 2 * p, p, width - 3 * p, quoted, Sub, GUIStyle.SmallFont) + 2 * p;
            Finish(box, height);
            Surface(box, new(0, 0, Math.Max(2, p / 2), height), accent);
            y += height;
        }
        Finish(block, y + p);
    }

    private static void DrawItemIcon(GUIComponent cell, ItemPrefab? prefab)
    {
        if ((prefab?.InventoryIcon ?? prefab?.Sprite) is { } icon)
        {
            new GUIImage(new RectTransform(new Vector2(.83f), cell.RectTransform, Anchor.Center), icon, scaleToFit: true)
                { CanBeFocused = false, Color = prefab!.InventoryIcon != null ? prefab.InventoryIconColor : prefab.SpriteColor };
        }
    }

    private static void DrawMissionIcon(GUIComponent cell, MissionPrefab? prefab)
    {
        if (prefab?.Icon is { } icon)
        {
            icon.EnsureLazyLoaded();
            if (icon.Texture is { IsDisposed: false })
            {
                new GUIImage(new RectTransform(new Vector2(.83f), cell.RectTransform, Anchor.Center), icon, scaleToFit: true)
                    { CanBeFocused = false, Color = prefab.IconColor };
            }
        }
    }

    private void Objectives(Quest q)
    {
        int[] current = q.Objectives.Select(o => QuestRuntime.State.Progress(q, o)).ToArray();
        int done = q.Objectives.Where((o, i) => current[i] >= o.Count).Count();
        string[] numbers = q.Objectives.Select((o, i) => current[i] + " / " + o.Count).ToArray();
        var block = Section("objectives", Cyan, out int y, Text.Ui("achieved") + "  " + done + " / " + current.Length);
        int p = layout.Padding, width = block.Rect.Width - 2 * p, check = Math.Max(8, GUI.IntScale(17));
        int slot = Math.Max(1, Math.Min(width / 3, GUI.IntScale(48)));
        int itemLine = Math.Max(12, layout.Row * 3 / 4);
        bool isActive = QuestRuntime.State.Active.ContainsKey(q.Id);
        if (q.Objectives.Length == 0)
        {
            var noneRow = Surface(block, new(p, y, width, layout.Row), Tile, Edge);
            Label(noneRow, new(p, 0, Math.Max(1, width - 2 * p), layout.Row), Text.Ui("no_objectives"), Green);
            y += layout.Row + p;
        }
        var (_, count) = q.Objectives.Length > 0
            ? QuestLayout.Objective(width, layout.Row, numbers.Max(s => Measure(s)) + 2 * p, p)
            : default;
        for (int i = 0; i < q.Objectives.Length; i++)
        {
            var o = q.Objectives[i];
            bool complete = current[i] >= o.Count;
            bool delivery = o.Type == ObjectiveType.DeliverItem;
            bool marksObj = o.Type == ObjectiveType.DeliverMarks;
            bool missionObj = o.Type == ObjectiveType.CompleteMission;
            bool handIn = (delivery || marksObj) && isActive;
            Color color = complete ? Green : Cyan;
            var row = Surface(block, new(p, y, width, 1), Tile, Edge);
            row.UserData = o.Id;
            int left = check + 3 * p;
            int nameW = Math.Max(1, count.X - left - p);
            int textH = Paragraph(row, left, p, nameW, Text.Objective(q, o), Ink, GUIStyle.Font);
            int topH = Math.Max(check, textH) + 2 * p + (!delivery && !marksObj && !missionObj && o.Count > 1 ? p : 0);
            int height = topH;
            if (missionObj)
            {
                string[] targets = QuestRules.SplitMissionTargets(o.Target);
                var prefabs = targets
                    .Select(id => (Id: id, Prefab: MissionPrefab.Prefabs.TryGet(id.ToIdentifier(), out var mp) ? mp : null))
                    .ToArray();
                var mPrefab = prefabs.FirstOrDefault(p => p.Prefab != null).Prefab;
                string mName = string.Join(" / ", prefabs.Select(p => p.Prefab?.Name.Value ?? p.Id));
                string mDesc = targets.Length == 1
                    ? (mPrefab?.Description.Value ?? "")
                    : string.Join("\n\n", prefabs.Where(p => p.Prefab != null && p.Prefab.Description.Value.Length > 0)
                        .Select(p => $"{p.Prefab!.Name.Value}\n{p.Prefab.Description.Value}"));
                int mState = QuestRuntime.State.Missions.TryGetValue(o.Target, out int directState)
                    ? directState
                    : targets.Aggregate(QuestMissionBridge.StateIncompatible, (acc, id) =>
                        QuestMissionBridge.PickBestState(acc, QuestRuntime.State.Missions.GetValueOrDefault(id, QuestMissionBridge.StateMissing)));
                bool waitingPrior = isActive && !complete && o.Dispatch && o.DispatchAfterObjectives &&
                    !QuestRuntime.State.ArePriorObjectivesMet(q);
                bool showRedispatch = isActive && !complete && o.Dispatch && !waitingPrior && mState == QuestMissionBridge.StateMissing;
                string caption = showRedispatch ? Text.Ui("mission.redispatch") : "";
                int buttonW = showRedispatch ? Math.Min(width / 4, Math.Max(GUI.IntScale(92), Measure(caption, GUIStyle.Font) + 4 * p)) : 0;
                int itemY = topH;
                int infoX = p + slot + p, infoW = Math.Max(1, width - infoX - p - (showRedispatch ? buttonW + p : 0));
                var info = Surface(row, new(infoX, itemY, infoW, slot), Panel, Edge);
                int textPad = Math.Max(2, p / 2);
                string statusTag = complete
                    ? Text.Ui("achieved")
                    : !isActive
                        ? Text.Ui(o.Dispatch ? (o.DispatchAfterObjectives ? "mission.after_objectives" : "mission.onaccept") : "mission.manual_accept")
                        : waitingPrior
                            ? Text.Ui("mission.after_objectives")
                            : mState switch
                            {
                                QuestMissionBridge.StateSelectedOrActive => Text.Ui("mission.selected"),
                                QuestMissionBridge.StateAvailable => Text.Ui("mission.dispatched"),
                                QuestMissionBridge.StateIncompatible => Text.Ui("mission.incompatible"),
                                _ => Text.Ui(o.Dispatch ? "mission.missing" : "mission.manual_missing")
                            };
                Color statusTone = complete || mState == QuestMissionBridge.StateSelectedOrActive ? Green
                    : waitingPrior ? Amber
                    : mState == QuestMissionBridge.StateAvailable ? Cyan
                    : mState == QuestMissionBridge.StateIncompatible ? Red : Amber;
                int tagW = Math.Min(infoW / 2, Measure(statusTag) + 2 * p);
                Label(info, new(p, textPad, Math.Max(1, infoW - tagW - 3 * p), itemLine), Fit(mName, GUIStyle.Font, Math.Max(1, infoW - tagW - 3 * p)), Ink, GUIStyle.Font);
                Chip(info, new(infoW - p - tagW, textPad, tagW, itemLine), statusTag, statusTone);
                int descY = textPad + itemLine, descH = 0;
                GUITextBlock? descText = null;
                string cleanDesc = mDesc.Length > 0 ? QuestRichText.CleanDescription(mDesc.Replace("[location1]", "—").Replace("[location2]", "—")) : "";
                if (cleanDesc.Length > 0)
                {
                    descText = Label(info, new(p, descY, Math.Max(1, infoW - 2 * p), Math.Max(1, slot - descY)), cleanDesc, Sub, wrap: true);
                    descText.CalculateHeightFromText();
                    descH = descText.Rect.Height;
                }
                int extraY = descY + descH;
                if (o.MinContractScore > 0)
                {
                    int curScore = ContractRuntime.CurrentLockedScore;
                    bool scoreMet = complete || curScore >= o.MinContractScore;
                    string scoreText = Text.Ui("mission.contract_score")
                        .Replace("[min]", o.MinContractScore.ToString())
                        .Replace("[cur]", curScore.ToString());
                    int chipH = Math.Max(12, layout.Row * 3 / 4);
                    int chipW = Math.Min(Math.Max(1, infoW - 2 * p), Measure(scoreText) + 3 * p);
                    Chip(info, new(p, extraY + Math.Max(2, p / 2), chipW, chipH), scoreText, scoreMet ? Green : Amber);
                    extraY += Math.Max(2, p / 2) + chipH;
                }
                int itemH = Math.Max(slot, extraY + p);
                Finish(info, itemH);
                descText?.RectTransform.Resize(new Point(Math.Max(1, infoW - 2 * p), Math.Max(1, descH)));
                var iconSlot = Surface(row, new(p, itemY + (itemH - slot) / 2, slot, slot), Deep, Color.Lerp(Edge, statusTone, .55f));
                iconSlot.CanBeFocused = true;
                iconSlot.ToolTip = Rich(mDesc.Length > 0 ? mName + "\n" + mDesc : mName);
                DrawMissionIcon(iconSlot, mPrefab);
                if (showRedispatch)
                {
                    var button = Button(row, new(width - p - buttonW, itemY, buttonW, itemH), caption,
                        () => QuestRuntime.Request(QuestAction.Dispatch, q.Id, speaker, preview, o.Id));
                    button.Enabled = canAct;
                    Paint(button, false, Amber, canAct);
                    button.ToolTip = Text.Ui("mission.redispatch_tip");
                }
                height = itemY + itemH + p;
            }
            if (marksObj)
            {
                long balance = GameMain.GameSession?.Campaign is { } camp
                    ? QuestRuntime.GetAvailableMarks(camp, Character.Controlled)
                    : 0;
                int remainingMarks = Math.Max(0, o.Count - current[i]);
                bool canAfford = balance >= remainingMarks;
                string caption = handIn ? Text.Ui(complete ? "handedin" : "handin") : "";
                string balText = handIn && !complete ? Text.Ui("marks_balance").Replace("[count]", balance.ToString()) : "";
                int buttonW = handIn ? Math.Min(width / 4, Math.Max(GUI.IntScale(96),
                    Math.Max(Measure(caption, GUIStyle.Font), Measure(balText)) + 4 * p)) : 0;
                int itemY = topH;
                int infoX = p + slot + p, infoW = Math.Max(1, width - infoX - p - (handIn ? buttonW + p : 0));
                var info = Surface(row, new(infoX, itemY, infoW, slot), Panel, Edge);
                int textPad = Math.Max(2, p / 2);
                Label(info, new(p, textPad, Math.Max(1, infoW - 2 * p), itemLine), Text.Ui("marks") + " ×" + o.Count, Ink, GUIStyle.Font);
                int descY = textPad + itemLine, descH = 0;
                GUITextBlock? descText = null;
                string marksDesc = Text.Ui("marks_desc");
                if (marksDesc.Length > 0)
                {
                    descText = Label(info, new(p, descY, Math.Max(1, infoW - 2 * p), Math.Max(1, slot - descY)), marksDesc, Sub, wrap: true);
                    descText.CalculateHeightFromText();
                    descH = descText.Rect.Height;
                }
                int itemH = Math.Max(slot, descY + descH + p);
                Finish(info, itemH);
                descText?.RectTransform.Resize(new Point(Math.Max(1, infoW - 2 * p), Math.Max(1, descH)));
                var iconSlot = Surface(row, new(p, itemY + (itemH - slot) / 2, slot, slot), Deep, Color.Lerp(Edge, complete ? Green : Amber, .55f));
                Label(iconSlot, new(0, 0, slot, slot), "MK", complete ? Green : Amber, GUIStyle.Font, Alignment.Center);
                if (handIn)
                {
                    var button = Button(row, new(width - p - buttonW, itemY, buttonW, itemH), caption,
                        () => QuestRuntime.Request(QuestAction.Deliver, q.Id, speaker, preview, o.Id));
                    bool inPlace = q.Remote || publisher?.Id == q.Npc || QuestRuntime.Rules.IsRemoteOnly(q.Npc);
                    button.Enabled = !complete && inPlace && canAfford && canAct;
                    Paint(button, false, button.Enabled ? Green : Dim, button.Enabled);
                    if (!complete)
                    {
                        button.TextBlock.RectTransform.Pivot = Pivot.TopCenter;
                        button.TextBlock.RectTransform.Anchor = Anchor.TopCenter;
                        button.TextBlock.RectTransform.RelativeSize = new Vector2(1f, .54f);
                        button.TextBlock.RectTransform.AbsoluteOffset = new Point(0, Math.Max(1, p / 2));
                        Label(button, new(p / 2, itemH / 2, Math.Max(1, buttonW - p), Math.Max(1, itemH - itemH / 2 - p / 2)),
                            balText, button.Enabled ? Color.Lerp(Green, Ink, .45f) : Dim, align: Alignment.Center);
                    }
                    button.ToolTip = complete ? caption : !inPlace ? Visit(q) : preview && GameMain.IsMultiplayer ? Text.Ui("preview") :
                        !canAfford
                            ? Text.Ui("marks_insufficient").Replace("[need]", remainingMarks.ToString()).Replace("[count]", balance.ToString())
                            : Text.Ui("marks_handin_tip").Replace("[need]", remainingMarks.ToString());
                }
                height = itemY + itemH + p;
            }
            if (delivery)
            {
                var prefab = ItemPrefab.FindByIdentifier(o.Target.ToIdentifier()) as ItemPrefab;
                string itemName = prefab?.Name.Value ?? o.Target, rawDesc = prefab?.Description.Value ?? "";
                string itemDesc = QuestRichText.CleanDescription(rawDesc);
                int stock = QuestRuntime.State.Stock.GetValueOrDefault(o.Target);
                string caption = handIn ? Text.Ui(complete ? "handedin" : "handin") : "";
                string stockText = handIn && !complete ? Text.Ui("stock").Replace("[count]", stock.ToString()) : "";
                int buttonW = handIn ? Math.Min(width / 4, Math.Max(GUI.IntScale(88),
                    Math.Max(Measure(caption, GUIStyle.Font), Measure(stockText)) + 4 * p)) : 0;
                int itemY = topH;
                int infoX = p + slot + p, infoW = Math.Max(1, width - infoX - p - (handIn ? buttonW + p : 0));
                var info = Surface(row, new(infoX, itemY, infoW, slot), Panel, Edge);
                info.UserData = "iteminfo";
                int textPad = Math.Max(2, p / 2);
                Label(info, new(p, textPad, Math.Max(1, infoW - 2 * p), itemLine), itemName + " ×" + o.Count, Ink, GUIStyle.Font);
                int descY = textPad + itemLine, descH = 0;
                GUITextBlock? descText = null;
                if (itemDesc.Length > 0)
                {
                    descText = Label(info, new(p, descY, Math.Max(1, infoW - 2 * p), Math.Max(1, slot - descY)), itemDesc, Sub, wrap: true);
                    descText.CalculateHeightFromText();
                    descH = descText.Rect.Height;
                }
                int barH = Math.Max(3, p / 2);
                int contentBottom = descY + descH + (o.Count > 1 ? p + barH + p : p);
                int itemH = Math.Max(slot, contentBottom);
                Finish(info, itemH);
                descText?.RectTransform.Resize(new Point(Math.Max(1, infoW - 2 * p), Math.Max(1, descH)));
                if (o.Count > 1)
                {
                    Meter(info, new(p, itemH - p - barH, Math.Max(1, infoW - 2 * p), barH), (float)current[i] / o.Count, color);
                }
                var itemSlot = Surface(row, new(p, itemY + (itemH - slot) / 2, slot, slot), Deep, Color.Lerp(Edge, color, .55f));
                itemSlot.UserData = "itemslot";
                itemSlot.CanBeFocused = true;
                itemSlot.ToolTip = Rich(rawDesc.Length > 0 ? itemName + "\n" + rawDesc : itemName);
                DrawItemIcon(itemSlot, prefab);
                if (handIn)
                {
                    var button = Button(row, new(width - p - buttonW, itemY, buttonW, itemH), caption,
                        () => QuestRuntime.Request(QuestAction.Deliver, q.Id, speaker, preview, o.Id));
                    bool inPlace = q.Remote || publisher?.Id == q.Npc || QuestRuntime.Rules.IsRemoteOnly(q.Npc);
                    button.Enabled = !complete && inPlace && stock > 0 && canAct;
                    Paint(button, false, button.Enabled ? Green : Dim, button.Enabled);
                    if (!complete)
                    {
                        button.TextBlock.RectTransform.Pivot = Pivot.TopCenter;
                        button.TextBlock.RectTransform.Anchor = Anchor.TopCenter;
                        button.TextBlock.RectTransform.RelativeSize = new Vector2(1f, .54f);
                        button.TextBlock.RectTransform.AbsoluteOffset = new Point(0, Math.Max(1, p / 2));
                        Label(button, new(p / 2, itemH / 2, Math.Max(1, buttonW - p), Math.Max(1, itemH - itemH / 2 - p / 2)),
                            stockText, button.Enabled ? Color.Lerp(Green, Ink, .45f) : Dim, align: Alignment.Center);
                    }
                    button.ToolTip = complete ? caption : !inPlace ? Visit(q) : preview && GameMain.IsMultiplayer ? Text.Ui("preview") :
                        stock == 0 ? Text.Ui("nostock") : Text.Ui("handinstock").Replace("[count]", stock.ToString());
                }
                height = itemY + itemH + p;
            }
            Finish(row, height);
            var square = Surface(row, new(p, (topH - check) / 2, check, check), complete ? Tint(Green) : Deep, color);
            if (complete) { Label(square, new(0, 0, check, check), "✓", Green, align: Alignment.Center); }
            if (!delivery && !marksObj && !missionObj && o.Count > 1) { Meter(row, new(left, topH - p, nameW, Math.Max(2, p / 2)), (float)current[i] / o.Count, color); }
            Label(row, new(count.X, 0, Math.Max(1, count.Width - p), topH), numbers[i], color, align: Alignment.CenterRight).UserData = "count";
            y += height + p;
        }
        var state = QuestRuntime.State;
        var tags = new List<(string, Color)>();
        void Gate(string value, bool met) => tags.Add(((met ? "✓ " : "✕ ") + value, met ? Green : Red));
        foreach (string id in q.Requires) { Gate(Text.Ui("requires") + " · " + Text.Title(id), state.Completed.Contains(id)); }
        foreach (var t in q.Trust) { Gate(Text.Npc(t.Npc, "name") + " · " + Text.Ui("trust") + " ≥ " + t.Count, state.Trust.GetValueOrDefault(t.Npc) >= t.Count); }
        if (q.MinDifficulty > 0) { Gate(Text.Ui("mindifficulty").Replace("[value]", q.MinDifficulty.ToString()), state.LevelDifficulty >= q.MinDifficulty); }
        if (q.MinZone > 0) { Gate(Text.Ui("minzone").Replace("[zone]", ZoneName(q.MinZone)).Replace("[value]", q.MinZone.ToString()), state.MapZone >= q.MinZone); }
        if (q.Repeatable) { tags.Add(("✓ " + Text.Ui("canrepeat"), Cyan)); }
        foreach (var mo in q.Objectives.Where(o => o.Type == ObjectiveType.CompleteMission && o.Dispatch))
        {
            if (QuestRules.SplitMissionTargets(mo.Target).Any(id =>
                MissionPrefab.Prefabs.TryGet(id.ToIdentifier(), out var mp) && mp != null &&
                AvoidMissionConflicts.AvoidMissionConflictsRules.TryGetGroups(mp.UintIdentifier, out var groups) && groups.Length > 0))
            {
                tags.Add(("! " + Text.Ui("mission.conflict"), Amber));
                break;
            }
        }
        tags.Add((q.Remote ? "✓ " + Text.Ui("remote") : "! " + Text.Ui("inperson"), q.Remote ? Green : Amber));
        Finish(block, Chips(block, y, tags) + p);
    }

    private int Chips(GUIComponent parent, int y, List<(string Value, Color Accent)> tags)
    {
        int p = layout.Padding, x = p, end = parent.Rect.Width - p, height = Math.Max(12, layout.Row * 3 / 4);
        foreach (var (value, color) in tags)
        {
            int width = Math.Min(end - p, Measure(value) + 3 * p);
            if (x != p && x + width > end) { x = p; y += height + p; }
            Chip(parent, new(x, y, width, height), value, color);
            x += width + p;
        }
        return tags.Count == 0 ? y : y + height;
    }

    private static void DrawFlag(GUIComponent box, int size, Color color)
    {
        int poleW = Math.Max(2, size / 13), poleH = Math.Max(8, size * 56 / 100);
        int x = size * 28 / 100, y = (size - poleH) / 2;
        int clothH = Math.Max(4, poleH * 52 / 100), drop = Math.Max(1, clothH / 4);
        int leftW = Math.Max(3, size * 24 / 100), rightW = Math.Max(3, size * 22 / 100);
        Surface(box, new(x, y, poleW, poleH), color);
        Surface(box, new(x + poleW, y, leftW, clothH), color);
        Surface(box, new(x + poleW + leftW - 1, y + drop, rightW, clothH), color);
    }

    private static string FactionName(string id, Publisher npc)
    {
        var custom = TextManager.Get("dda.quest.faction." + id);
        if (custom.Loaded) { return custom.Value; }
        if (FactionPrefab.Prefabs.TryGet(id, out var prefab) && prefab != null) { return prefab.Name.Value; }
        string fallback = id.Equals(npc.Faction, StringComparison.OrdinalIgnoreCase) ? Text.Npc(npc.Id, "faction") : "";
        return TextManager.Get("faction." + id).Fallback(fallback.Length > 0 ? fallback : id).Value;
    }

    private readonly record struct RewardCard(string Kind, string Title, string Value, string Subtitle,
        string Badge, Color Accent, Color Fill, ItemPrefab? Prefab, string ToolTip, Sprite? CustomSprite = null, Color? SpriteColor = null);

    private static string FormatDelta(float value)
    {
        float rounded = MathF.Round(value, 1);
        string num = MathF.Abs(rounded - MathF.Round(rounded)) < 0.01f
            ? ((int)MathF.Round(rounded)).ToString()
            : rounded.ToString("0.#", System.Globalization.CultureInfo.InvariantCulture);
        return rounded > 0f ? "+" + num : num;
    }

    private void RewardsBlock(Quest q)
    {
        bool hasToShip = q.Rewards.Items.Any(i => i.ToShip);
        var block = Section("rewards", Amber, out int y, hasToShip ? Text.Ui("reward_toship_note") : "");
        var npc = QuestRuntime.Rules.Npcs[q.Npc];
        var campaign = GameMain.GameSession?.Campaign;
        int p = layout.Padding, width = block.Rect.Width - 2 * p;
        int mark = Math.Max(2, GUI.IntScale(3));
        var cards = new List<RewardCard>();
        if (q.Rewards.Marks > 0)
        {
            int finalMarks = campaign != null ? QuestRewardCalc.CalculateMarks(campaign, q, triggerTalents: false) : q.Rewards.Marks;
            bool boosted = finalMarks != q.Rewards.Marks;
            int trustPct = QuestState.TrustMarksBonusPercent(QuestRuntime.State.Trust.GetValueOrDefault(q.Npc));
            string title = Text.Ui("marks");
            string sub = boosted
                ? Text.Ui("talent_bonus").Replace("[base]", "+" + q.Rewards.Marks) + (trustPct > 0 ? $" · {Text.Ui("trust")} +{trustPct}%" : "")
                : Text.Ui("marksdesc");
            cards.Add(new("rewardstat", title, "+" + finalMarks, sub, "MK", Amber, Tile, null, title + " +" + finalMarks + "\n" + sub));
        }
        foreach (var mo in q.Objectives.Where(o => o.Type == ObjectiveType.CompleteMission))
        {
            var matchedPrefabs = QuestRules.SplitMissionTargets(mo.Target)
                .Select(id => MissionPrefab.Prefabs.TryGet(id.ToIdentifier(), out var mp) ? mp : null)
                .Where(mp => mp != null && mp.Reward > 0)
                .ToArray();
            if (matchedPrefabs.Length == 1)
            {
                var mp = matchedPrefabs[0]!;
                string title = Text.Ui("mission.base_reward"), sub = Text.Ui("mission.base_reward_desc");
                cards.Add(new("rewardstat", title, "+" + mp.Reward, sub, "MK", Sub, Tile, null, mp.Name.Value + "\n" + title + " +" + mp.Reward + "\n" + sub));
            }
            else if (matchedPrefabs.Length > 1)
            {
                int minReward = matchedPrefabs.Min(mp => mp!.Reward);
                int maxReward = matchedPrefabs.Max(mp => mp!.Reward);
                string value = minReward == maxReward ? "+" + minReward : $"+{minReward}~{maxReward}";
                string title = Text.Ui("mission.base_reward"), sub = Text.Ui("mission.base_reward_desc");
                string names = string.Join("\n", matchedPrefabs.Select(mp => $"{mp!.Name.Value}: +{mp.Reward}"));
                cards.Add(new("rewardstat", title, value, sub, "MK", Sub, Tile, null, names + "\n" + sub));
            }
        }
        int previewPlayers = GameMain.IsMultiplayer && GameMain.Client != null
            ? Math.Max(1, GameMain.Client.ConnectedClients?.Count(c => c.InGame) ?? 1)
            : 1;
        if (q.OnAcceptItems is { Length: > 0 } acceptItems)
        {
            bool granted = QuestRuntime.State.GrantedOnAccept.Contains(q.Id);
            foreach (var item in acceptItems)
            {
                var prefab = ItemPrefab.FindByIdentifier(item.Id.ToIdentifier()) as ItemPrefab;
                string name = prefab?.Name.Value ?? item.Id, rawDesc = prefab?.Description.Value ?? "";
                string title = name + " ×" + item.Count;
                string sub = Text.Ui(granted ? "onaccept_item_claimed" : "onaccept_item_once");
                string tip = (rawDesc.Length > 0 ? title + "\n" + rawDesc : title) + "\n" + sub;
                cards.Add(new("rewarditem", title, Text.Ui(granted ? "onaccept_tag_claimed" : "onaccept_tag"), sub, "", granted ? Dim : Cyan, Tile, prefab, tip));
            }
        }
        foreach (var item in q.Rewards.Items)
        {
            var prefab = ItemPrefab.FindByIdentifier(item.Id.ToIdentifier()) as ItemPrefab;
            string name = prefab?.Name.Value ?? item.Id, rawDesc = prefab?.Description.Value ?? "";
            string condSuffix = item.Condition < 1f ? $" ({(int)MathF.Round(item.Condition * 100f)}%)" : "";
            int displayCount = item.PerPlayer ? item.Count * previewPlayers : item.Count;
            string countSuffix = item.PerPlayer ? $" ×{displayCount}" : $" ×{item.Count}";
            string title = name + countSuffix + condSuffix;
            string shipKey = item.InCrate ? "reward_toship_crate" : "reward_toship";
            string sub = item.ToShip ? Text.Ui(shipKey) : QuestRichText.CleanDescription(rawDesc);
            string tip = rawDesc.Length > 0 ? title + "\n" + rawDesc : title;
            if (item.ToShip) { tip += "\n" + Text.Ui(shipKey); }
            if (item.PerPlayer) { tip += "\n" + Text.Ui("reward_perplayer"); }
            cards.Add(new("rewarditem", title, "", sub, "", Amber, Tile, prefab, tip));
        }
        if (q.Rewards.Trust > 0)
        {
            string title = Text.Ui("trust");
            string npcName = Text.Npc(npc.Id, "name"), npcLoc = Text.Npc(npc.Id, "location");
            string sub = npcLoc.Length > 0 ? npcName + " · " + npcLoc : npcName;
            int curTrust = QuestRuntime.State.Trust.GetValueOrDefault(npc.Id);
            int curPct = QuestState.TrustMarksBonusPercent(curTrust);
            string tip = title + " +" + q.Rewards.Trust + "\n" + sub + "\n" +
                Text.Ui("trust_marks_tooltip")
                    .Replace("[trust]", curTrust.ToString())
                    .Replace("[max]", QuestState.MaxTrust.ToString())
                    .Replace("[bonus]", curPct.ToString());
            var handshake = QuestRuntime.HandshakeIcon();
            cards.Add(new("rewardstat", title, "+" + q.Rewards.Trust, sub, "★", Cyan, Tile, null, tip, handshake, Color.Lerp(Cyan, Color.White, 0.25f)));
        }
        foreach (var (id, amount) in q.Rewards.Reputation)
        {
            var faction = campaign != null ? QuestRewardCalc.ResolveFaction(campaign, id) : null;
            float previewVal = campaign != null ? QuestRewardCalc.PreviewReputationTotal(campaign, q, faction, amount) : amount;
            string title = Text.Ui("reputation"), value = FormatDelta(previewVal);
            string baseStr = amount > 0 ? "+" + amount : amount.ToString();
            bool boosted = MathF.Abs(previewVal - amount) >= 0.05f;
            string sub = (faction != null ? faction.Prefab.Name.Value : FactionName(id, npc))
                + (boosted ? " · " + Text.Ui("talent_bonus").Replace("[base]", baseStr) : "");
            Sprite? factionIcon = faction?.Prefab?.Icon;
            Color? iconColor = faction?.Prefab?.IconColor is { A: > 0 } fc ? fc : null;
            cards.Add(new("rewardstat", title, value, sub, "flag", amount > 0 ? Green : Red, Tile, null, title + " " + value + "\n" + sub, factionIcon, iconColor));
        }
        if (q.Rewards.OpposingReputation is { Count: > 0 } opposingMap)
        {
            foreach (var (id, oppAmount) in opposingMap)
            {
                if (oppAmount == 0) { continue; }
                var faction = campaign != null ? QuestRewardCalc.ResolveFaction(campaign, id) : null;
                var opposing = campaign != null ? QuestRewardCalc.ResolveOpposingFaction(campaign, faction) : null;
                float previewVal = campaign != null ? QuestRewardCalc.PreviewReputationTotal(campaign, q, opposing, oppAmount) : oppAmount;
                string title = Text.Ui("reputation"), value = FormatDelta(previewVal);
                string oppName = opposing != null ? opposing.Prefab.Name.Value : Text.Ui("opposing_faction");
                string baseStr = oppAmount > 0 ? "+" + oppAmount : oppAmount.ToString();
                bool boosted = MathF.Abs(previewVal - oppAmount) >= 0.05f;
                string sub = oppName + (boosted ? " · " + Text.Ui("talent_bonus").Replace("[base]", baseStr) : "");
                Sprite? oppIcon = opposing?.Prefab?.Icon;
                Color? oppColor = opposing?.Prefab?.IconColor is { A: > 0 } oc ? oc : null;
                cards.Add(new("rewardstat", title, value, sub, "flag", oppAmount > 0 ? Green : Red, Tile, null, title + " " + value + "\n" + sub, oppIcon, oppColor));
            }
        }
        foreach (string id in q.Rewards.Unlock)
        {
            string title = Text.Title(id), tag = Text.Ui("unlockchain"), sub = Text.Ui("unlockdesc");
            cards.Add(new("rewardunlock", title, tag, sub, "››", Copper, Color.Lerp(Tile, Copper, .06f), null, tag + " · " + title + "\n" + sub));
        }
        foreach (var unlockedNpc in QuestRuntime.Rules.NpcsUnlockedBy(q.Id))
        {
            string title = Text.Npc(unlockedNpc.Id, "name");
            string tag = Text.Ui("unlocknpc");
            string sub = Text.Ui(unlockedNpc.RemoteOnly ? "unlocknpcdesc_remote" : "unlocknpcdesc");
            string role = Text.Npc(unlockedNpc.Id, "role");
            string loc = Text.Npc(unlockedNpc.Id, "location");
            string meta = string.Join(" · ", new[] { role, loc }.Where(s => s.Length > 0));
            string tip = $"{tag} · {title}" + (meta.Length > 0 ? "\n" + meta : "") + "\n" + sub;
            Color npcAccent = Faction(unlockedNpc);
            var portrait = QuestRuntime.Portrait(unlockedNpc);
            cards.Add(new("rewardunlocknpc", title, tag, sub, "★", npcAccent, Color.Lerp(Tile, npcAccent, .08f), null, tip, portrait, portrait != null ? Color.White : null));
        }
        int iconBox = Math.Max(1, Math.Min(width / 8, GUI.IntScale(38)));
        int line = Math.Max(12, layout.Row * 2 / 3);
        int textPad = Math.Max(3, p / 2);
        int cardH = Math.Max(iconBox + 2 * p, textPad * 2 + line * 2);
        for (int i = 0; i < cards.Count; i += 2)
        {
            var rowBox = new Box(p, y, width, cardH);
            for (int col = 0; col < 2 && i + col < cards.Count; col++)
            {
                var card = cards[i + col];
                var cell = rowBox.Cell(col, 2, p);
                var frame = Surface(block, cell, card.Fill, Edge);
                frame.UserData = card.Kind;
                frame.CanBeFocused = true;
                frame.ToolTip = Rich(card.ToolTip);
                Surface(frame, new(0, 0, mark, cardH), card.Accent);
                var box = Surface(frame, new(mark + p, (cardH - iconBox) / 2, iconBox, iconBox), Deep, Color.Lerp(Edge, card.Accent, .55f));
                box.UserData = "itemslot";
                if (card.Prefab != null) { DrawItemIcon(box, card.Prefab); }
                else if (card.CustomSprite is { } customSpr)
                {
                    customSpr.EnsureLazyLoaded();
                    if (customSpr.Texture is { IsDisposed: false })
                    {
                        new GUIImage(new RectTransform(new Vector2(.80f), box.RectTransform, Anchor.Center), customSpr, scaleToFit: true)
                            { CanBeFocused = false, Color = card.SpriteColor ?? card.Accent };
                    }
                    else if (card.Badge == "flag") { DrawFlag(box, iconBox, card.Accent); }
                    else if (card.Badge.Length > 0) { Label(box, new(0, 0, iconBox, iconBox), card.Badge, card.Accent, GUIStyle.Font, Alignment.Center); }
                }
                else if (card.Badge == "flag") { DrawFlag(box, iconBox, card.Accent); }
                else if (card.Badge.Length > 0) { Label(box, new(0, 0, iconBox, iconBox), card.Badge, card.Accent, GUIStyle.Font, Alignment.Center); }
                int metaX = mark + p + iconBox + p, metaW = Math.Max(1, cell.Width - metaX - p);
                bool unlock = card.Kind is "rewardunlock" or "rewardunlocknpc";
                Color titleColor = card.Kind switch
                {
                    "rewardunlock" => Color.Lerp(Copper, Ink, .45f),
                    "rewardunlocknpc" => Color.Lerp(card.Accent, Ink, .45f),
                    _ => Ink
                };
                if (card.Value.Length > 0)
                {
                    var valFont = unlock ? GUIStyle.SmallFont : GUIStyle.Font;
                    int valW = Math.Min(metaW / 2, Measure(card.Value, valFont) + p);
                    int titleW = Math.Max(1, metaW - valW - p);
                    Label(frame, new(metaX, textPad, titleW, line), Fit(card.Title, GUIStyle.Font, titleW), titleColor, GUIStyle.Font);
                    Label(frame, new(metaX + metaW - valW, textPad, valW, line), card.Value, card.Accent, valFont, Alignment.CenterRight);
                }
                else
                {
                    Label(frame, new(metaX, textPad, metaW, line), Fit(card.Title, GUIStyle.Font, metaW), titleColor, GUIStyle.Font);
                }
                if (card.Subtitle.Length > 0)
                {
                    int subY = textPad + line;
                    Label(frame, new(metaX, subY, metaW, Math.Max(1, cardH - subY - textPad)), Fit(card.Subtitle, GUIStyle.SmallFont, metaW), Sub);
                }
            }
            y += cardH + p;
        }
        Finish(block, y);
    }

    private static string Visit(Quest q) => Text.Ui("visit").Replace("[npc]", Text.Npc(q.Npc, "name"));

    private void BuildActions(Quest q, QuestStatus status)
    {
        bool active = status is QuestStatus.Active or QuestStatus.Ready;
        bool atNpc = publisher != null || QuestRuntime.Rules.IsRemoteOnly(q.Npc) || (QuestRuntime.DebugBypass && GameMain.IsSingleplayer);
        var buttons = new List<(string Label, Action Run, Color Accent, bool Primary, bool Enabled)>();
        void Command(string key, QuestAction op, Color color, bool primary, bool enabled = true) =>
            buttons.Add((Text.Ui(key), () => QuestRuntime.Request(op, q.Id, speaker, preview), color, primary, enabled && canAct));
        bool trustLocked = IsTrustGatedLocked(q, status);
        bool mapLocked = IsMapGatedLocked(q, status);
        if (atNpc && status == QuestStatus.Available) { Command("accept", QuestAction.Accept, Amber, true); }
        else if (atNpc && (trustLocked || mapLocked)) { Command("accept", QuestAction.Accept, Dim, false, false); }
        if (active)
        {
            if (atNpc || q.Remote) { Command("submit", QuestAction.Submit, Green, true, status == QuestStatus.Ready); }
            bool tracked = QuestRuntime.Tracked == q.Id;
            buttons.Add((Text.Ui(tracked ? "untrack" : "track"), () => { QuestRuntime.Tracked = tracked ? null : q.Id; listDirty = true; }, Cyan, tracked, true));
        }
        string hint = trustLocked && FirstMissingTrust(q) is { } missTrust
            ? Text.Ui("trust_accept_hint").Replace("[value]", missTrust.Count.ToString())
            : mapLocked
                ? (q.MinZone > 0 && QuestRuntime.State.MapZone < q.MinZone
                    ? Text.Ui("minzone_accept_hint").Replace("[zone]", ZoneName(q.MinZone)).Replace("[value]", q.MinZone.ToString())
                    : Text.Ui("mindifficulty_accept_hint").Replace("[value]", q.MinDifficulty.ToString()))
                : !atNpc && (status == QuestStatus.Available || active && !q.Remote)
                    ? Visit(q) : StatusText(status);
        if (atNpc && preview && GameMain.IsMultiplayer) { hint = Text.Ui("preview"); }
        if (QuestRuntime.Round.Length == 0) { hint = Text.Ui("campaign"); }
        int width = actions.Rect.Width, h = actions.Rect.Height, p = layout.Padding;
        int used = Math.Min(width * 2 / 3, (GUI.IntScale(86) + p) * buttons.Count);
        Label(actions, new(0, 0, Math.Max(1, width - used - p), h), hint, Tone(status));
        var area = new Box(width - used, 0, used, h);
        for (int i = 0; i < buttons.Count; i++)
        {
            var action = buttons[i];
            var b = Button(actions, area.Cell(i, buttons.Count, p), action.Label, action.Run);
            Paint(b, false, action.Accent, action.Primary);
            b.OutlineColor = !action.Enabled ? Edge : action.Primary ? action.Accent : Color.Lerp(Edge, action.Accent, .50f);
            b.TextColor = action.Primary ? action.Accent : Color.Lerp(Ink, action.Accent, .55f);
            b.Enabled = action.Enabled;
        }
    }
}
