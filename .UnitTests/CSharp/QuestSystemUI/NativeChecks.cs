using System.Collections;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using System.Xml.Linq;
using Barotrauma;
using HarmonyLib;
using Microsoft.Xna.Framework;

[assembly: IgnoresAccessChecksTo("Barotrauma")]
[assembly: IgnoresAccessChecksTo("BarotraumaCore")]

internal static class NativeChecks
{
    // --native <game directory> <mod directory>. Run with the game's architecture.
    internal static void Run(string[] args)
    {
        if (args.Length != 3 || args[0] != "--native") { throw new ArgumentException("--native <game directory> <mod directory>"); }
        string game = Path.GetFullPath(args[1]), mod = Path.GetFullPath(args[2]);
        string platform = OperatingSystem.IsMacOS() ? "Mac" : OperatingSystem.IsWindows() ? "Windows" : "Linux";
        string vceDir = Path.GetFullPath(Environment.GetEnvironmentVariable("VceDir") is { Length: > 0 } envVce
            ? envVce : Path.Combine(mod, "../Vanilla-Components-Expanded"));
        string ddaBin = Path.GetFullPath(Environment.GetEnvironmentVariable("DdaBin") is { Length: > 0 } envBin
            ? envBin : Path.Combine(mod, "bin"));
        AssemblyLoadContext.Default.Resolving += (ctx, name) =>
        {
            string path = name.Name == "VanillaComponentsExpandedClient"
                ? Path.Combine(vceDir, "bin", platform, "Client", name.Name + ".dll")
                : Path.Combine(game, name.Name + ".dll");
            return File.Exists(path) ? ctx.LoadFromAssemblyPath(Path.GetFullPath(path)) : null;
        };
        Verify(Assembly.LoadFrom(Path.Combine(ddaBin, platform, "Client", "Deep-Diving-ArmoryClient.dll")),
            Assembly.LoadFrom(Path.Combine(ddaBin, platform, "Server", "Deep-Diving-ArmoryServer.dll")), mod);
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void Verify(Assembly plugin, Assembly server, string mod)
    {
        const BindingFlags flags = BindingFlags.Static | BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
        Type Module(string name) => plugin.GetType("DeepDivingArmory.Quests." + name, true)!;
        var runtime = Module("QuestRuntime");
        void Call(string method, params object?[] values) => runtime.GetMethod(method, flags)!.Invoke(null, values);
        void Check(bool ok, string message) { if (!ok) { throw new Exception(message); } }
        object? Field(object target, string key) => target.GetType().GetField(key, flags)!.GetValue(target);

        var metadata = new CampaignMetadata();
        var key = "dda.quest.state".ToIdentifier();
        var state = new DeepDivingArmory.Quests.QuestState();
        state.Active["gunsmith_plastic_test"] = new() { ["plastic"] = 2 };
        state.Stock["engineeringplastic"] = 4;
        state.Active["co_pirate_bounty"] = new() { ["pirates"] = 2 };
        state.Trust["benzene"] = 5;
        metadata.SetValue(key, state.Write());
        var xml = new XElement("campaign");
        metadata.Save(xml);
        var reloaded = new CampaignMetadata();
        reloaded.Load(XElement.Parse(xml.ToString()).Element("Metadata")!);
        Check(DeepDivingArmory.Quests.QuestState.Read(reloaded.GetString(key)).Write() == state.Write(), "native CampaignMetadata Save/Load");

        static Type MessageType(Type contract) => contract.Assembly.GetType("Barotrauma.Networking.ReadWriteMessage", true)!;
        void Packet(Assembly sender, Assembly receiver, string name, params object[] fields)
        {
            var outgoing = sender.GetType("DeepDivingArmory.Quests." + name, true)!;
            var incoming = receiver.GetType(outgoing.FullName!, true)!;
            var writer = outgoing.GetInterfaces().Single(t => t.Name == nameof(INetSerializableStruct));
            var reader = incoming.GetInterfaces().Single(t => t.Name == nameof(INetSerializableStruct));
            object buffer = Activator.CreateInstance(MessageType(writer))!;
            writer.GetMethod("Write")!.Invoke(Activator.CreateInstance(outgoing, fields), [buffer]);
            var bytes = (byte[])buffer.GetType().GetProperty("Buffer")!.GetValue(buffer)!;
            var bits = (int)buffer.GetType().GetProperty("LengthBits")!.GetValue(buffer)!;
            object payload = Activator.CreateInstance(MessageType(reader), bytes, 0, bits, true)!;
            var decoded = reader.GetMethod("Read")!.MakeGenericMethod(incoming).Invoke(null, [payload]);
            Check(Equals(Activator.CreateInstance(incoming, fields), decoded), "cross-end packet " + name);
        }
        Packet(plugin, server, "QuestRequest", (byte)DeepDivingArmory.Quests.QuestAction.Deliver, "gunsmith_plastic_test", (ushort)42, "test-round", 18, "plastic");
        Packet(server, plugin, "QuestSnapshot", "test-round", 18, state.Write(true), true);
        Console.WriteLine("PASS deployed client-to-server request, server-to-client snapshot and CampaignMetadata persistence");

        NativeSettlement.Verify(server);

        var filelist = Path.Combine(mod, "filelist.xml");
        var manifest = XDocument.Load(filelist);
        manifest.Root!.Elements().Where(e => e.Name != "Text" || !((string)e.Attribute("file")!).EndsWith("Quests.xml")).Remove();
        var package = new RegularPackage(manifest, filelist);
        var files = package.Files.OfType<TextFile>().ToArray();
        Check(files.Length == 2, "registered text packs");
        var cfg = GameSettings.CurrentConfig;
        cfg.Language = TextManager.DefaultLanguage;
        cfg.Graphics.HUDScale = 1;
        cfg.KeyMap.Bindings = GameSettings.Config.KeyMapping.DefaultsQwerty;
        typeof(GameSettings).GetField("currentConfig", flags)!.SetValue(null, cfg);
        foreach (var file in files) { file.LoadFile(); }
        Check(TextManager.Get("dda.quest.gunsmith_plastic_test.title").Value == "Watertight Polymer", "native TextManager English");
        cfg.Language = "Simplified Chinese".ToLanguageIdentifier();
        typeof(GameSettings).GetField("currentConfig", flags)!.SetValue(null, cfg);
        TextManager.IncrementLanguageVersion();
        Check(TextManager.Get("dda.quest.gunsmith_plastic_test.title").Value == "水密工程塑料", "native TextManager Chinese");
        Console.WriteLine("PASS both registered native TextManager packs");

        GameMain.GraphicsWidth = 1920;
        GameMain.GraphicsHeight = 1080;
        GUIStyle.ComponentStyles.Add(new GUIComponentStyle(new ContentXElement(null,
            XElement.Parse("<GUIScrollBar><GUIFrameVertical/><GUIButtonVertical/></GUIScrollBar>")), null), false);
        var config = Path.Combine(mod, "Quests");
        var questFiles = Directory.EnumerateFiles(config, "quests_*.xml")
            .OrderBy(Path.GetFileName, StringComparer.OrdinalIgnoreCase)
            .Select(p => XElement.Load(p, LoadOptions.SetBaseUri)).ToArray();
        var gunsmith = questFiles.SelectMany(f => f.Elements("Quest")).First(e => (string?)e.Attribute("id") == "gunsmith_plastic_test");
        gunsmith.Element("Rewards")!.Add(
            new XElement("Reputation", new XAttribute("faction", "coalition"), new XAttribute("amount", 1)),
            new XElement("Item", new XAttribute("id", "steel"), new XAttribute("count", 7)));
        gunsmith.Element("Objectives")!.Add(new XElement("Custom", new XAttribute("id", "relay"), new XAttribute("target", "relay")));
        var tideGauge = questFiles.SelectMany(f => f.Elements("Quest")).First(q => (string?)q.Attribute("id") == "dda_tide_gauge");
        tideGauge.Element("Objectives")!.Add(
            Enumerable.Range(1, 23).Select(i => new XElement("ReachLocation", new XAttribute("id", "port" + i), new XAttribute("target", "city"))));
        object rules = Module("QuestRules").GetMethod("Parse", flags)!.Invoke(null, [XElement.Load(Path.Combine(config, "npcs.xml")), questFiles])!;
        runtime.GetProperty("Rules", flags)!.SetValue(null, rules);
        var portraits = (IDictionary)runtime.GetField("portraits", flags)!.GetValue(null)!;
        // This host exercises native geometry and hit targets without opening a graphics device.
        void StubPortraits()
        {
            foreach (string id in new[] { "peachhat", "benzene", "sterling", "natalia", "harland", "liaison" }) { portraits[id] = null; }
        }
        StubPortraits();
        var npcs = (IDictionary)Field(rules, "Npcs")!;
        VerifyConversation(plugin, mod, npcs["benzene"]!);
        foreach (var dims in new[] { new Point(72, 470), new Point(145, 395), new Point(100, 650) })
        {
            var parent = new GUIFrame(new RectTransform(dims), style: null);
            var bar = new GUILayoutGroup(new RectTransform(Vector2.One, parent.RectTransform)) { AbsoluteSpacing = 5 };
            var originals = Enumerable.Range(0, 5).Select(_ => new GUIButton(new RectTransform(Vector2.One, bar.RectTransform,
                scaleBasis: ScaleBasis.BothWidth), style: null)).ToArray();
            bar.Recalculate();
            var max = bar.RectTransform.MaxSize;
            int natural = originals[0].Rect.Width;
            bool clicked = false;
            Call("AttachSidebar", bar, true, (Action)(() => clicked = true), null);
            bar.Recalculate();
            var icons = bar.Children.OfType<GUIButton>().ToArray();
            Check(icons.Length == 6 && icons.All(b => b.Rect.Width == b.Rect.Height && b.Rect.Width == icons[0].Rect.Width && bar.Rect.Contains(b.Rect))
                && icons.Zip(icons.Skip(1)).All(pair => pair.First.Rect.Bottom <= pair.Second.Rect.Top), "six native sidebar buttons fit");
            var added = icons[^1];
            added.OnClicked(added, added.UserData);
            Check(clicked && added.Selected && added.ToolTip.SanitizedString.Value.Contains("NPC"), "native side tab activated");
            var badge = (GUIFrame)runtime.GetField("readyBadge", flags)!.GetValue(null)!;
            Check(!badge.Visible, "zero ready hides badge");
            var ready = new DeepDivingArmory.Quests.QuestState();
            ready.Active["gunsmith_plastic_test"] = new() { ["relay"] = 1, ["plastic"] = 4 };
            ready.Stock["engineeringplastic"] = 4;
            var snapshot = Module("QuestState").GetMethod("Read", flags)!.Invoke(null, [ready.Write(true)]);
            runtime.GetProperty("State", flags)!.SetValue(null, snapshot);
            runtime.GetProperty("Revision", flags)!.SetValue(null, 1);
            Call("RefreshSidebar", added);
            Check(badge.Visible && badge.GetChild<GUITextBlock>().Text.SanitizedString.Value == "1" &&
                added.Rect.Contains(badge.Rect) && badge.Rect.Right == added.Rect.Right, "ready count in button corner");
            var empty = Module("QuestState").GetMethod("Read", flags)!.Invoke(null, [""]);
            runtime.GetProperty("State", flags)!.SetValue(null, empty);
            runtime.GetProperty("Revision", flags)!.SetValue(null, 2);
            Call("RefreshSidebar", added);
            Check(!badge.Visible, "badge hides after turn-in");
            Call("ClearRound");
            bar.Recalculate();
            Check(bar.Children.SequenceEqual(originals) && originals[0].Rect.Width == natural && bar.RectTransform.MaxSize == max &&
                added.OnClicked == null && runtime.GetField("sidebar", flags)!.GetValue(null) == null, "release restores original five and sidebar bounds");
        }
        // Verify QuestTab preserves vanilla sidebar button width and switching tabs keeps the outgoing button alive for frame N.
        {
            (TabMenu tabs, GUILayoutGroup bar, GUIFrame holder, GUIFrame bank) MakeTabMenu()
            {
                var infoFrame = new GUIFrame(new RectTransform(Vector2.One, null), style: null);
                var contentFrame = new GUIFrame(new RectTransform(new Vector2(0.45f, 0.667f), infoFrame.RectTransform, Anchor.Center), style: null);
                var horizontal = new GUILayoutGroup(new RectTransform(new Vector2(0.958f, 0.943f), contentFrame.RectTransform, Anchor.Center), isHorizontal: true)
                    { Stretch = true, RelativeSpacing = 0.01f };
                var buttonArea = new GUILayoutGroup(new RectTransform(new Vector2(0.07f, 1f), horizontal.RectTransform)) { AbsoluteSpacing = 5 };
                var list = new List<GUIButton>();
                for (int i = 0; i < 5; i++)
                {
                    list.Add(new GUIButton(new RectTransform(Vector2.One, buttonArea.RectTransform, scaleBasis: ScaleBasis.BothWidth), style: null));
                }
                var inner = new GUILayoutGroup(new RectTransform(new Vector2(0.92f, 1f), horizontal.RectTransform)) { Stretch = true, RelativeSpacing = 0.01f };
                var holderFrame = new GUIFrame(new RectTransform(new Vector2(1f, 0.91f), inner.RectTransform), style: null);
                var balanceFrame = new GUIFrame(new RectTransform(new Vector2(1f, 0.08f), inner.RectTransform), style: null);
                horizontal.Recalculate();
                buttonArea.Recalculate();
                inner.Recalculate();
                var tabMenu = (TabMenu)RuntimeHelpers.GetUninitializedObject(typeof(TabMenu));
                typeof(TabMenu).GetField("contentFrame", flags)!.SetValue(tabMenu, contentFrame);
                typeof(TabMenu).GetField("infoFrameHolder", flags)!.SetValue(tabMenu, holderFrame);
                typeof(TabMenu).GetField("tabButtons", flags)!.SetValue(tabMenu, list);
                return (tabMenu, buttonArea, holderFrame, balanceFrame);
            }
            var stubIcon = (UISprite)RuntimeHelpers.GetUninitializedObject(typeof(UISprite));
            runtime.GetField("tabIcon", flags)!.SetValue(null, stubIcon);
            var questTabValue = runtime.GetField("QuestTab", flags)!.GetValue(null)!;
            var (crewMenu, crewBar, crewHolder, _) = MakeTabMenu();
            Call("AddTab", crewMenu, TabMenu.InfoFrameTab.Crew);
            crewBar.Recalculate();
            int vanillaBtnW = crewBar.Children.OfType<GUIButton>().First().Rect.Width;
            int vanillaGap = crewHolder.Rect.Left - crewBar.Rect.Right;
            var outgoingBtn = crewBar.Children.OfType<GUIButton>().Last();
            var (questMenu, questBar, questHolder, questBank) = MakeTabMenu();
            Call("AddTab", questMenu, questTabValue);
            questBar.Recalculate();
            var questBtns = questBar.Children.OfType<GUIButton>().ToArray();
            Check(questBtns.Length == 6 && questBtns.All(b => b.Rect.Width == vanillaBtnW && b.Rect.Height == vanillaBtnW),
                "QuestTab preserves exact vanilla sidebar button size");
            Check(!questBank.Visible && questHolder.Rect.Right == questHolder.Parent.Rect.Right &&
                questHolder.Rect.Left >= questBar.Rect.Right && questHolder.Rect.Left - questBar.Rect.Right <= vanillaGap,
                "QuestTab hides bank bar and keeps sidebar-to-list gap no wider than vanilla");
            Check(outgoingBtn.Parent == crewBar && outgoingBtn.Frame.sprites != null && outgoingBtn.OnClicked == null,
                "tab switch keeps outgoing button intact for frame draw without firing clicks");
            var closingButton = questBtns[^1];
            var closingRect = closingButton.Frame.Rect;
            plugin.GetType("DeepDivingArmory.Quests.QuestEntrances", true)!.GetMethod("Closed", flags)!.Invoke(null, null);
            Check(closingButton.Parent == questBar && closingButton.Frame.Rect == closingRect &&
                closingButton.Frame.sprites[GUIComponent.ComponentState.None].Single() == stubIcon &&
                closingButton.OnClicked == null && runtime.GetField("tabButton", flags)!.GetValue(null) == null,
                "TAB closes with its last drawable button intact and its click handler released");
            var (reopenedMenu, reopenedBar, _, _) = MakeTabMenu();
            Call("AddTab", reopenedMenu, TabMenu.InfoFrameTab.Crew);
            Check(reopenedMenu.tabButtons.Count == 6 && reopenedMenu.tabButtons[^1].Parent == reopenedBar &&
                reopenedMenu.tabButtons[^1].Frame.sprites[GUIComponent.ComponentState.None].Single() == stubIcon,
                "reopened TAB has exactly one new quest button with its icon");
            // Verify QuestStyle.Label parses Barotrauma rich color markup into RichTextData without raw tags.
            var richHost = new GUIFrame(new RectTransform(new Point(320, 40)), style: null);
            var labelMethod = Module("QuestStyle").GetMethod("Label", flags)!;
            var richLabel = (GUITextBlock)labelMethod.Invoke(null, [richHost, Activator.CreateInstance(Module("Box"), flags, null, [0, 0, 320, 40], null)!,
                "‖color:gui.blue‖钨刚‖end‖ ×4", Color.White, null, Alignment.CenterLeft, false])!;
            Check(richLabel.Text.RichTextData?.Length > 0 && richLabel.Text.SanitizedString.Value == "钨刚 ×4",
                "QuestStyle.Label renders Barotrauma rich color markup cleanly");
            Call("ReleaseTab", true);
            runtime.GetField("tabIcon", flags)!.SetValue(null, null);
        }
        StubPortraits();
        var journal = new DeepDivingArmory.Quests.QuestState();
        journal.Active["co_pirate_patrol"] = new();
        journal.Active["typhoon_powder_stock"] = new();
        journal.Active["gunsmith_scrap_plates"] = new() { ["steel"] = 3, ["plastic"] = 2 };
        journal.Completed.Add("dda_route_slip");
        foreach (var dimensions in new[] { new Point(680, 400), new Point(1152, 680), new Point(1680, 960) })
        {
            var host = new GUIFrame(new RectTransform(dimensions), style: null);
            foreach (string? npc in new string?[] { null, "benzene", "peachhat" })
            {
                runtime.GetProperty("State", flags)!.SetValue(null, Module("QuestState").GetMethod("Read", flags)!.Invoke(null, [journal.Write(true)]));
                var panelType = Module("QuestPanel");
                var panel = Activator.CreateInstance(panelType, flags, null, [host, npc == null ? null : npcs[npc], (ushort)0, true], null)!;
                var list = (GUIListBox)Field(panel, "list")!;
                var body = (GUIListBox)Field(panel, "body")!;
                var summary = (GUITextBlock)Field(panel, "summary")!;
                var actions = (GUIFrame)Field(panel, "actions")!;
                var filters = (GUIButton[])Field(panel, "filters")!;
                var header = (GUIFrame)Field(panel, "header")!;
                var sections = body.Content.Children.OfType<GUIFrame>().ToArray();
                Check(sections.Select(b => b.UserData).SequenceEqual(new[] { "description", "objectives", "rewards" }), "ordered native detail sections");

                body.RecalculateChildren();
                Check(sections.Zip(sections.Skip(1)).All(pair => pair.First.Rect.Bottom + body.Spacing <= pair.Second.Rect.Top), "separate scroll blocks");
                Check(sections.All(b => b.Rect.Width == body.Content.Rect.Width && b.Rect.Height > 0), "uniform detail edges");
                Check(sections[0].FindChild("quote", true) != null, "native quote block present on main quest");
                if (npc == "benzene")
                {
                    var cols = sections[1].GetAllChildren<GUITextBlock>().Where(t => Equals(t.UserData, "count")).ToArray();
                    Check(cols.Length == 2 && cols[0].Rect.Left == cols[1].Rect.Left, "shared objective count column");
                    var cards = sections[2].Children.OfType<GUIFrame>().Where(c => c.UserData is "rewardstat" or "rewarditem" or "rewardunlock").ToArray();
                    var items = cards.Where(c => Equals(c.UserData, "rewarditem")).ToArray();
                    Check(cards.Length == 6 && cards.All(c => c.Rect.Height == cards[0].Rect.Height), "uniform height across all reward cards");
                    Check(cards[0].Rect.Y == cards[1].Rect.Y && cards[0].Rect.Right < cards[1].Rect.Left &&
                        cards[0].Rect.Bottom < cards[2].Rect.Top && cards[2].Rect.Y == cards[3].Rect.Y &&
                        cards[0].Rect.Left == cards[2].Rect.Left && cards[1].Rect.Right == cards[3].Rect.Right, "balanced two-column reward card grid");
                    Check(items.Length == 2 &&
                        items.All(c => { var s = c.FindChild("itemslot", true); return s != null && s.Rect.Width == s.Rect.Height && !s.GetAllChildren<GUITextBlock>().Any(); }) &&
                        items[0].GetAllChildren<GUITextBlock>().Any(t => t.Text.SanitizedString.Value.Contains("×1")) &&
                        items[1].GetAllChildren<GUITextBlock>().Any(t => t.Text.SanitizedString.Value.Contains("×7")), "reward item cards keep ×count in text without icon badge");
                }
                if (npc == "peachhat")
                {
                    var repeatCard = list.Content.Children.OfType<GUIButton>().Single(b => Equals(b.UserData, "typhoon_powder_stock"));
                    repeatCard.OnClicked(repeatCard, repeatCard.UserData);
                    panelType.GetMethod("Refresh", flags)!.Invoke(panel, null);
                    Check(body.Content.FindChild("description").FindChild("quote", true) == null, "optional native quote block omitted on repeat");
                    var mainCard = list.Content.Children.OfType<GUIButton>().First();
                    mainCard.OnClicked(mainCard, mainCard.UserData);
                    panelType.GetMethod("Refresh", flags)!.Invoke(panel, null);
                }
                Check(filters[0].Rect.Left == list.Rect.Left && filters[^1].Rect.Right == list.Rect.Right, "native filter/list edges");
                Check(header.Rect.Left == actions.Rect.Left && summary.Rect.Bottom == actions.Rect.Bottom, "native content/footers");
                void CheckEdges(GUIListBox scroll, int right)
                {
                    scroll.RecalculateChildren();
                    int edge = scroll.ScrollBarVisible ? scroll.ScrollBar.Rect.Left : right;
                    Check(scroll.AutoHideScrollBar && !scroll.KeepSpaceForScrollBar && scroll.Content.Rect.Right == edge &&
                        scroll.Content.Children.All(c => c.Rect.Right == edge), "rows fill available width with or without scrollbar");
                    Check(scroll.Content.GetAllChildren<GUIButton>().All(b => b.Rect.Right <= edge) &&
                        scroll.Content.GetAllChildren<GUITextBlock>().All(t => t.Rect.Right <= edge), "scrollbar leaves captions and hit targets unobstructed");
                }
                CheckEdges(list, filters[^1].Rect.Right);
                CheckEdges(body, header.Rect.Right);
                Check(list.Rect.Right == summary.Parent.Rect.Right && body.Rect.Right == actions.Rect.Right, "footer edges");
                Check(!sections[1].GetAllChildren<GUIButton>().Any(), "unaccepted objectives have no hand-in buttons");
                if (npc == null)
                {
                    Check(actions.GetAllChildren<GUITextBlock>().Any(b => b.Text.SanitizedString.Value.Contains("等待战役数据")), "waiting for initial snapshot");
                    runtime.GetProperty("Round", flags)!.SetValue(null, "new-round");
                    panelType.GetMethod("Refresh", flags)!.Invoke(panel, null);
                    Check(actions.GetAllChildren<GUITextBlock>().All(b => !b.Text.SanitizedString.Value.Contains("等待战役数据")), "revision zero snapshot activates the open panel");
                }
                if (npc == null)
                {
                    var publishers = (GUIFrame)Field(panel, "publisherRow")!;
                    var thumbs = publishers.Children.OfType<GUIButton>().ToArray();
                    Check(thumbs.Length >= 3 && thumbs[1].ToolTip.SanitizedString.Value.Contains("桃帽"), "all and named publishers");
                    thumbs[1].OnClicked(thumbs[1], null);
                    panelType.GetMethod("Refresh", flags)!.Invoke(panel, null);
                    Check(list.Content.CountChildren == 1 && Equals(list.Content.Children.Single().UserData, "typhoon_powder_stock") &&
                        filters[0].Text.Value == "全部 1", "journal publisher filter still excludes unaccepted offers");
                    var all = publishers.Children.OfType<GUIButton>().First();
                    all.OnClicked(all, null);
                    panelType.GetMethod("Refresh", flags)!.Invoke(panel, null);
                }
                var rows = list.Content.Children.OfType<GUIButton>().ToArray();
                Check(rows.All(row => row.Rect.Height >= filters[0].Rect.Height * 2), "two-line task rows");
                Check(rows.All(r => r.Text.Value == "" && !r.ToolTip.IsNullOrEmpty() &&
                    r.GetAllChildren<GUITextBlock>().Count(label => label.Text.SanitizedString.Value.Length > 0) >= 4), "structured task cards and tooltips");
                Check(rows.Count(r => r.Selected) == 1 && Equals(rows.Single(r => r.Selected).UserData, Field(panel, "selected")) &&
                    filters[0].Text.Value.Contains(rows.Length.ToString()), "filter count and selected card");
                string[] expectedAll = npc switch
                {
                    "benzene" => ["gunsmith_plastic_test", "gunsmith_scrap_plates"],
                    "peachhat" => ["typhoon_dock_run", "typhoon_powder_stock"],
                    _ => ["co_pirate_patrol", "typhoon_powder_stock", "gunsmith_scrap_plates"]
                };
                Check(filters[0].Selected && rows.Select(r => (string)r.UserData).ToHashSet().SetEquals(expectedAll), "default All scope");
                string[][] categories = [expectedAll, npc == "peachhat" ? [] : ["gunsmith_scrap_plates"], npc == null ? ["dda_route_slip"] : []];
                string[] captions = ["全部", "可交", "已归档"];
                Check(filters.Length == captions.Length, "three categories");
                foreach (int i in new[] { 1, 2, 0 })
                {
                    filters[i].OnClicked(filters[i], filters[i].UserData);
                    panelType.GetMethod("Refresh", flags)!.Invoke(panel, null);
                    Check(filters[i].Text.Value == captions[i] + " " + categories[i].Length &&
                        list.Content.Children.Select(c => (string)c.UserData).ToHashSet().SetEquals(categories[i]),
                        "category rows and count " + captions[i]);
                }
                rows = list.Content.Children.OfType<GUIButton>().ToArray();
                rows[^1].OnClicked(rows[^1], rows[^1].UserData);
                panelType.GetMethod("Refresh", flags)!.Invoke(panel, null);
                Check(ReferenceEquals(list, Field(panel, "list")) && Equals(Field(panel, "selected"), rows[^1].UserData), "selection keeps controls");
                host.RectTransform.Resize(new Point(dimensions.X + 32, dimensions.Y + 16));
                panelType.GetMethod("Refresh", flags)!.Invoke(panel, null);
                Check(Equals(Field(panel, "selected"), rows[^1].UserData), "resize keeps task selection");
                if (npc == null && dimensions.X == 1152)
                {
                    void Refresh() => panelType.GetMethod("Refresh", flags)!.Invoke(panel, null);
                    var active = new DeepDivingArmory.Quests.QuestState();
                    foreach (string id in new[] { "gunsmith_plastic_test", "co_pirate_bounty", "dda_tide_gauge", "sp_break_embargo" }) { active.Active[id] = new(); }
                    void UpdateState(int revision)
                    {
                        var snapshot = Module("QuestState").GetMethod("Read", flags)!.Invoke(null, [active.Write(true)]);
                        runtime.GetProperty("State", flags)!.SetValue(null, snapshot);
                        runtime.GetProperty("Revision", flags)!.SetValue(null, revision);
                        Refresh();
                    }
                    UpdateState(10);
                    list = (GUIListBox)Field(panel, "list")!;
                    body = (GUIListBox)Field(panel, "body")!;
                    void Select(string id)
                    {
                        var card = list.Content.Children.OfType<GUIButton>().Single(b => Equals(b.UserData, id));
                        card.OnClicked(card, card.UserData);
                        Refresh();
                    }
                    foreach (string id in new[] { "co_pirate_bounty", "dda_tide_gauge" })
                    {
                        Select(id);
                        Check(!body.Content.FindChild("objectives").GetAllChildren<GUIButton>().Any(), "no material action on " + id);
                    }
                    Select("sp_break_embargo");
                    var reputationCards = body.Content.FindChild("rewards").Children.OfType<GUIFrame>()
                        .Where(c => Equals(c.UserData, "rewardstat")).ToArray();
                    var allBreakCards = body.Content.FindChild("rewards").Children.OfType<GUIFrame>()
                        .Where(c => c.UserData is "rewardstat" or "rewarditem" or "rewardunlock").ToArray();
                    Check(allBreakCards.Length == 5 && allBreakCards[^1].Rect.Width == allBreakCards[0].Rect.Width &&
                        allBreakCards[^1].Rect.Left == allBreakCards[0].Rect.Left,
                        "odd last reward card keeps uniform two-column width instead of stretching");
                    Check(reputationCards.Length >= 4 && reputationCards[2].Rect.Height == reputationCards[3].Rect.Height &&
                        reputationCards[2].Rect.Top == reputationCards[3].Rect.Top, "two faction rewards share one row");
                    foreach (var (index, amount, faction, tone) in new[] { (2, "+4", "木星分离派", "Green"), (3, "-2", "木卫二联盟", "Red") })
                    {
                        var reward = reputationCards[index];
                        var accent = (Color)Module("QuestStyle").GetField(tone, flags)!.GetValue(null)!;
                        var labels = reward.GetAllChildren<GUITextBlock>().ToArray();
                        var flag = reward.FindChild("itemslot");
                        Check(reward.Children.First().Color == accent && flag.CountChildren == 3 && flag.Children.All(c => c.Color == accent) &&
                            labels.Any(t => t.Text.SanitizedString.Value == amount && t.TextColor == accent) && labels.Any(t => t.Text.SanitizedString.Value == faction), "flag, stripe, sign and faction " + tone);
                    }
                    Select("gunsmith_plastic_test");
                    var goals = body.Content.FindChild("objectives");
                    var hand = goals.GetAllChildren<GUIButton>().Single();
                    var materialRow = goals.FindChild("plastic");
                    var customRow = goals.FindChild("relay");
                    Check(hand.Parent == materialRow && !hand.Enabled && hand.ToolTip.SanitizedString.Value.Contains("氧化苯") &&
                        !customRow.GetAllChildren<GUIButton>().Any(), "global nonremote material button and custom row");
                    var numeric = materialRow.FindChild("count");
                    var objectiveName = materialRow.Children.OfType<GUITextBlock>().First();
                    var itemSlot = materialRow.FindChild("itemslot", true);
                    var itemInfo = materialRow.FindChild("iteminfo", true);
                    Check(itemSlot != null && itemInfo != null && itemSlot.Rect.Width == itemSlot.Rect.Height &&
                        !itemSlot.GetAllChildren<GUITextBlock>().Any() &&
                        itemInfo.GetAllChildren<GUITextBlock>().Any(t => t.Text.SanitizedString.Value.Contains("×4")) &&
                        itemSlot.Rect.Right < itemInfo.Rect.Left && itemInfo.Rect.Right < hand.Rect.Left &&
                        hand.Rect.Right <= materialRow.Rect.Right && itemSlot.Rect.Top >= numeric.Rect.Bottom &&
                        hand.Rect.Top >= numeric.Rect.Bottom && hand.Rect.Height == itemInfo.Rect.Height &&
                        hand.Rect.Contains(hand.TextBlock.Rect) &&
                        customRow.FindChild("itemslot", true) == null && customRow.FindChild("iteminfo", true) == null,
                        "Plan A material strip: icon (no badge) | info with ×count | hand-in button");
                    Check(objectiveName.Rect.Right < numeric.Rect.Left &&
                        numeric.Rect.Left == customRow.FindChild("count").Rect.Left &&
                        numeric.Rect.Right == customRow.FindChild("count").Rect.Right,
                        "objective progress column stays cleanly aligned across rows");
                    active.Active["gunsmith_plastic_test"]["plastic"] = 4;
                    UpdateState(11);
                    var complete = body.Content.FindChild("objectives").GetAllChildren<GUIButton>().Single();
                    Check(!complete.Enabled && complete.Text.Value == "已上交", "filled material disabled even with other goals outstanding");
                    // Verify debug bypass exposes Submit in TAB for in-person quests and promotes newly unlocked quests.
                    actions = (GUIFrame)Field(panel, "actions")!;
                    runtime.GetProperty("DebugBypass", flags)!.SetValue(null, true);
                    int readyCount = (int)runtime.GetMethod("ReadyAvailable", flags)!.Invoke(null, [false])!;
                    Check(readyCount >= 12, "debug mode readies all TL1 quests");
                    runtime.GetProperty("Revision", flags)!.SetValue(null, 12);
                    Refresh();
                    Select("gunsmith_plastic_test");
                    Check(actions.GetAllChildren<GUIButton>().Any(b => b.Text.Value == "提交"), "debug bypass shows Submit in TAB for in-person quest");
                    int allCount = (int)runtime.GetMethod("ReadyAvailable", flags)!.Invoke(null, [true])!;
                    Check(allCount == 48, "debug all readies all 48 quests");
                    runtime.GetProperty("DebugBypass", flags)!.SetValue(null, false);
                    UpdateState(13);
                    Check(actions.GetAllChildren<GUIButton>().All(b => b.Text.Value != "提交"), "normal mode hides Submit in TAB for in-person quest");
                    // Drive actual native scrollbars across overflow and back without changing the panel width.
                    foreach (int height in new[] { 6000, 90, 6000 })
                    {
                        foreach (var box in new[] { list, body })
                        {
                            box.RectTransform.Resize(new Point(box.Rect.Width, height));
                            box.UpdateDimensions();
                            box.ScrollBarVisible = box.BarSize < 1;
                            box.UpdateDimensions();
                        }
                        Refresh();
                        foreach (var box in new[] { list, body })
                        {
                            Check(box.ScrollBarVisible == (height == 90), "native scrollbar transitions");
                            CheckEdges(box, box.Rect.Right);
                        }
                    }
                }
                var field = runtime.GetField(npc == null ? "tabPanel" : "dialoguePanel", flags)!;
                field.SetValue(null, panel);
                Call("ClearRound");
                Check(!host.Children.Any() && field.GetValue(null) == null && portraits.Count == 0 && !(bool)runtime.GetProperty("DebugBypass", flags)!.GetValue(null)!, "ClearRound detaches panel and releases portraits");
                StubPortraits();
            }
        }
        Call("ClearRound");
        NativeHudChecks.Verify(runtime, "ClearRound");
        var finalHost = new GUIFrame(new RectTransform(new Point(86, 450)), style: null);
        var finalSidebar = new GUILayoutGroup(new RectTransform(Vector2.One, finalHost.RectTransform));
        Call("AttachSidebar", finalSidebar, false, (Action)(() => { }), null);
        NativeHudChecks.Verify(runtime, "Dispose");
        Check(finalSidebar.CountChildren == 0 && runtime.GetField("readyBadge", flags)!.GetValue(null) == null, "direct dispose releases sidebar and badge");
        var remainingRules = runtime.GetProperty("Rules", flags)!.GetValue(null)!;
        Check(((IDictionary)Field(remainingRules, "Quests")!).Count == 0 && runtime.GetField("Tracked", flags)!.GetValue(null) == null, "dispose rules and tracking");
        Console.WriteLine("PASS native sidebar, sections, cards, reward inspection, scrollbar show/hide/reflow, material-only controls, resize and cleanup");
    }

    private static void VerifyConversation(Assembly plugin, string mod, object publisher)
    {
        const BindingFlags flags = BindingFlags.Static | BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public;
        const string open = "dda.quest.dialog.open_contracts", leave = "dda.quest.dialog.leave";
        var runtime = plugin.GetType("DeepDivingArmory.Quests.QuestRuntime", true)!;
        var panel = runtime.GetField("dialoguePanel", flags)!;
        static void Check(bool ok, string message) { if (!ok) { throw new Exception(message); } }
        var manifest = XDocument.Load(Path.Combine(mod, "filelist.xml"));
        manifest.Root!.Elements().Where(e => (string?)e.Attribute("file") is not
            ("%ModDir%/Missions/quest_npcs_event.xml" or "%ModDir%/NPC/QuestNpcs.xml")).Remove();
        var package = new RegularPackage(manifest, Path.Combine(mod, "filelist.xml"));
        foreach (var file in package.Files) { file.LoadFile(); }
        var events = new List<ScriptedEvent>();
        var speaker = (Character)RuntimeHelpers.GetUninitializedObject(typeof(Character));
        speaker.CharacterHealth = (CharacterHealth)RuntimeHelpers.GetUninitializedObject(typeof(CharacterHealth));
        typeof(CharacterHealth).GetField(nameof(CharacterHealth.Character))!.SetValue(speaker.CharacterHealth, speaker);
        speaker.CharacterHealth.vitality = 100;
        foreach (var human in NPCSet.Sets["dda_quest_npcs"].Humans)
        {
            string id = human.Identifier.Value["dda_npc_".Length..];
            var set = EventSet.Prefabs["dda_quest_set_" + id];
            var prefab = set.EventPrefabs.Single().EventPrefabs.Single();
            var ev = new ScriptedEvent(prefab, 1);
            var spawn = ev.Actions.OfType<SpawnAction>().Single();
            var holdPosition = ev.Actions.OfType<NPCFollowAction>().Single();
            Check(set.SelectAlways && set.Additive && set.IsCampaignSet && !set.ChooseRandom &&
                spawn.NPCIdentifier == human.Identifier && spawn.NPCSetIdentifier == human.NpcSetIdentifier, "registered event for " + id);
            Check(holdPosition.Follow && !holdPosition.AbandonOnReset && holdPosition.NPCTag == spawn.TargetTag &&
                holdPosition.TargetTag == spawn.TargetTag && !spawn.TargetTag.IsEmpty, "hold the spawned NPC in place for " + id);
            ev.AddTarget(spawn.TargetTag, speaker);
            var root = ev.Actions.OfType<ConversationAction>().Single();
            var nested = root.Options.SelectMany(o => o.Actions).OfType<ConversationAction>().Single();
            int loop = ev.Actions.FindIndex(a => a is Label label && label.Name == "loop");
            var trigger = ev.Actions.OfType<TriggerAction>().Single();
            Check(loop >= 0 && ev.Actions.IndexOf(holdPosition) > loop && ev.Actions.IndexOf(holdPosition) < ev.Actions.IndexOf(trigger),
                "resume holding position before the next interaction for " + id);
            foreach (var page in new[] { root, nested })
            {
                foreach (string? key in new string?[] { open, leave, null })
                {
                    ev.CurrentActionIndex = ev.Actions.IndexOf(root);
                    if (page == nested) { root.selectedOption = root.Options.FindIndex(o => o.Actions.Contains(nested)); }
                    if (key == null) { page.Update(1); } // The interacting player has left.
                    else
                    {
                        page.selectedOption = page.Options.FindIndex(o => o.Text == key);
                        Check(page.selectedOption >= 0 && page.GetEndingOptions().Contains(page.selectedOption), "closing index for " + id);
                    }
                    trigger.isFinished = true;
                    ev.Update(1);
                    Check(ev.CurrentActionIndex == loop && !page.interrupt && page.selectedOption == -1, "return to loop for " + id);
                    for (int i = 0; i < ev.Actions.Count && ev.Actions[ev.CurrentActionIndex] != trigger; i++) { ev.Update(1); }
                    ev.Update(1);
                    Check(ev.Actions[ev.CurrentActionIndex] == trigger && trigger.isRunning && !trigger.isFinished,
                        "wait for a fresh interaction for " + id);
                }
            }
            events.Add(ev);
        }
        Check(events.Count == 6, "six parsed NPCs and events");

        foreach (string style in new[] { "GUIMessageBox", "UIToggleButton", "GUIButton", "GUITextBlock", "DialogBox", "GUIFrame", "ListBoxElement", "OuterGlow", "InnerFrame" })
        { GUIStyle.ComponentStyles.Add(new GUIComponentStyle(new ContentXElement(null, new XElement(style)), null), false); }
        typeof(Entity).GetField(nameof(Entity.ID))!.SetValue(speaker, (ushort)42);
        typeof(Character).GetField("Params", flags)!.SetValue(speaker, RuntimeHelpers.GetUninitializedObject(typeof(CharacterParams)));
        speaker.HumanPrefab = NPCSet.Get("dda_quest_npcs".ToIdentifier(), "dda_npc_benzene".ToIdentifier());
        var actionInstance = events.Single(e => e.Prefab.Identifier == "dda_quest_event_benzene").Actions.OfType<ConversationAction>().Single();
        var harmony = new Harmony("dda.tests.native-quest-options");
        harmony.CreateClassProcessor(plugin.GetType("DeepDivingArmory.Quests.QuestEntrances", true)!).Patch();
        try
        {
            GUIButton[] Options(params string[] keys)
            {
                var list = (GUIListBox)ConversationAction.lastMessageBox.FindChild("conversationlist", true);
                var buttons = list.Content.Children.Last().GetAllChildren<GUIButton>().ToArray();
                Check(buttons.Length == keys.Length && buttons.Select(b => b.Text.Value).SequenceEqual(keys.Select(k => TextManager.Get(k).Value)),
                    "exact native option count and order");
                return buttons;
            }
            void Click(GUIButton button) => button.OnClicked(button, button.UserData);
            void CheckPanel(bool closeWithEscape = false)
            {
                object actual = panel.GetValue(null) ?? throw new Exception("native option did not open the quest panel");
                var box = (GUIMessageBox?)runtime.GetField("dialog", flags)!.GetValue(null) ?? throw new Exception("dialogue message box missing");
                Check(!box.DrawOnTop && GUIMessageBox.MessageBoxes.Contains(box), "dialogue box renders beneath pause menu");
                Check(actual.GetType().GetField("publisher", flags)!.GetValue(actual) == publisher &&
                    Equals(actual.GetType().GetField("speaker", flags)!.GetValue(actual), speaker.ID) &&
                    Equals(actual.GetType().GetField("preview", flags)!.GetValue(actual), false), "publisher, speaker and live mode");
                if (closeWithEscape)
                {
                    var handleEscape = runtime.GetMethod("HandleEscape", flags)!;
                    Check((bool)handleEscape.Invoke(null, null)!, "escape closes open NPC quest dialogue");
                    Check(panel.GetValue(null) == null && runtime.GetField("dialog", flags)!.GetValue(null) == null &&
                        !GUIMessageBox.MessageBoxes.Contains(box), "escape cleans up NPC quest dialogue");
                    Check(!(bool)handleEscape.Invoke(null, null)!, "escape falls through once NPC quest dialogue is closed");
                }
                else { runtime.GetMethod("CloseDialogue", flags)!.Invoke(null, null); }
            }
            var keys = actionInstance.Options.Select(o => o.Text).ToArray();
            actionInstance.ShowDialog(speaker, null);
            Click(Options(keys)[0]);
            Check(actionInstance.selectedOption == 0 && actionInstance.dialogBox.Closed, "native singleplayer selection and close");
            CheckPanel(closeWithEscape: true);

            actionInstance.ShowDialog(speaker, null);
            Click(Options(keys)[1]);
            var detail = actionInstance.Options[1].Actions.OfType<ConversationAction>().Single();
            detail.ShowDialog(speaker, null);
            Click(Options(open, leave)[0]);
            Check(detail.dialogBox == actionInstance.dialogBox && detail.selectedOption == 0, "appended native follow-up page");
            CheckPanel();

            const ushort networkId = 1201;
            void NetworkDialog(ushort id) => ConversationAction.CreateDialog("Quest", speaker, new[] { leave, open }, [0, 1], "", id, false, ConversationAction.DialogTypes.Regular);
            NetworkDialog(networkId);
            Click(Options(leave, open)[0]);
            Check(ConversationAction.lastMessageBox.Closed && panel.GetValue(null) == null, "leave closes without contracts");
            NetworkDialog(networkId);
            Click(Options(leave, open)[1]);
            CheckPanel();
            NetworkDialog(networkId);
            ConversationAction.SelectOption(networkId, 1, true);
            Check(panel.GetValue(null) == null, "another client's broadcast leaves the panel closed");
            ConversationAction.lastMessageBox.Close();
            runtime.GetMethod("UpdateSide", flags)!.Invoke(null, null);
            Check(runtime.GetField("conversation", flags)!.GetValue(null) == null, "closed window releases the speaker");
            speaker.HumanPrefab = null;
            NetworkDialog(networkId + 1);
            Click(Options(leave, open)[1]);
            Check(panel.GetValue(null) == null, "ordinary speaker does not open contracts");
            speaker.HumanPrefab = NPCSet.Get("dda_quest_npcs".ToIdentifier(), "dda_npc_benzene".ToIdentifier());
            NetworkDialog(networkId + 2);
            runtime.GetMethod("ClearSide", flags)!.Invoke(null, null);
            Click(Options(leave, open)[1]);
            Check(panel.GetValue(null) == null, "round cleanup invalidates the old option");
        }
        finally
        {
            harmony.UnpatchSelf();
            GUIMessageBox.CloseAll();
            ConversationAction.lastMessageBox = null;
            ConversationAction.lastActiveAction = null;
            foreach (var file in package.Files) { file.UnloadFile(); }
        }
        Console.WriteLine("PASS six native NPC/event definitions, closing and interruption labels, local and network dialog options, remote selection and ordinary NPC");
    }
}
