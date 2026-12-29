using System.Xml.Linq;
using DeepDivingArmory.Quests;

static void Check(bool condition, string test)
{
    if (!condition) { throw new Exception(test); }
}
string root = AppContext.BaseDirectory;
var shippedRules = QuestRules.Load(Path.Combine(root, "Quests"));
Check(shippedRules.Quests.Count > 0 && shippedRules.Npcs.Count > 0, "shipped quest rules");
var npcXml = XElement.Parse("<Npcs><Npc id='n' tags='chief' faction='coalition'/></Npcs>");
static XElement QuestFile(string id, string requirements = "", string rewards = "<Rewards/>") =>
    XElement.Parse($"<Quests><Quest id='{id}' npc='n' category='chain'>{requirements}<Objectives><Custom id='x' target='x'/></Objectives>{rewards}</Quest></Quests>");
static void Invalid(Action action, params string[] fragments)
{
    try { action(); }
    catch (FormatException e) when (fragments.All(f => e.Message.Contains(f, StringComparison.Ordinal))) { return; }
    throw new Exception("expected FormatException containing " + string.Join(", ", fragments));
}
var temp = Directory.CreateTempSubdirectory();
try
{
    string FileAt(string name) => Path.Combine(temp.FullName, name);
    npcXml.Save(FileAt("npcs.xml"));
    QuestFile("ignored").Save(FileAt("questsOther.xml"));
    Invalid(() => QuestRules.Load(temp.FullName), "quests.xml", "quests_*.xml");
    QuestFile("later", "<Prerequisites><RequireQuest id='middle'/></Prerequisites>").Save(FileAt("quests_Z.xml"));
    QuestFile("middle", rewards: "<Rewards unlock='later'/>").Save(FileAt("quests_a.xml"));
    Check(QuestRules.Load(temp.FullName).Quests.Keys.SequenceEqual(["middle", "later"]), "split-only forward and backward references");
    QuestFile("first").Save(FileAt("quests.xml"));
    Check(QuestRules.Load(temp.FullName).Quests.Keys.SequenceEqual(["first", "middle", "later"]), "deterministic filename order");
    QuestFile("middle").Save(FileAt("quests_Z.xml"));
    Invalid(() => QuestRules.Load(temp.FullName), "quests_a.xml", "quests_Z.xml", "middle");
    new XElement("Quest").Save(FileAt("quests_Z.xml"));
    Invalid(() => QuestRules.Load(temp.FullName), "quests_Z.xml", "<Quests>");
    QuestFile("other").Save(FileAt("quests_Z.xml"));
    Invalid(() => QuestRules.Load(temp.FullName), "quests_a.xml", "middle", "later");
}
finally { temp.Delete(true); }

IReadOnlyDictionary<string, int> Reputation(string rewards) => QuestRules.Parse(npcXml, QuestFile("rep", rewards: rewards)).Quests["rep"].Rewards.Reputation;
Check(Reputation("<Rewards reputation='-3'/>")["coalition"] == -3 && Reputation("<Rewards reputation='120'/>")["coalition"] == 120 &&
    Reputation("<Rewards reputation='0'/>").Count == 0, "legacy signed, unbounded positive and zero shorthand");
var mixed = Reputation("<Rewards reputation='3'><Reputation amount='-3'/><Reputation faction='husk' amount='100'/>" +
    "<Reputation faction='HUSK' amount='-2'/><Reputation faction='modded' amount='-100'/></Rewards>");
Check(mixed.Count == 2 && mixed["husk"] == 98 && mixed["modded"] == -100, "merge factions and drop net zero");
foreach (string amount in new[] { "0", "-101", "101", "1.5", "", "bad" })
{ Invalid(() => Reputation($"<Rewards><Reputation amount='{amount}'/></Rewards>"), "rep"); }
Invalid(() => Reputation("<Rewards><Reputation/></Rewards>"), "rep");
Invalid(() => Reputation("<Rewards reputation='2147483647'><Reputation amount='1'/></Rewards>"), "rep");
var fixtureNpcs = XElement.Parse("""
    <Npcs>
      <Npc id='broker' tags='broker' faction='coalition' />
      <Npc id='rebel' tags='rebel' faction='separatists' />
    </Npcs>
    """);
var fixtureQuests = XElement.Parse("""
    <Quests>
      <Quest id='start' npc='broker' category='chain'>
        <Objectives><DeliverItem id='plastic' target='engineeringplastic' count='4' /></Objectives>
        <Rewards marks='600' trust='3' unlock='next'><Item id='deep_plate_carrier' count='1' /></Rewards>
      </Quest>
      <Quest id='next' npc='broker' category='chain'>
        <Prerequisites><RequireQuest id='start' /></Prerequisites>
        <Objectives><Custom id='done' target='done' /></Objectives>
        <Rewards />
      </Quest>
      <Quest id='watch' npc='broker' category='repeat' repeatable='true' allowRemoteTurnIn='true'>
        <Objectives><KillTag id='pirates' target='dda_pirate' count='5' /></Objectives>
        <Rewards reputation='2' />
      </Quest>
      <Quest id='arrival' npc='broker' category='side' allowRemoteTurnIn='true'>
        <Objectives>
          <ReachLocation id='port' target='deep_outpost_fight' />
          <KillTag id='pirates' target='dda_pirate' count='6' />
        </Objectives>
        <Rewards />
      </Quest>
      <Quest id='embargo' npc='rebel' category='chain'>
        <Objectives><Custom id='x' target='x' /></Objectives>
        <Rewards unlock='reload'><Reputation faction='separatists' amount='4' /><Reputation faction='coalition' amount='-2' /></Rewards>
      </Quest>
      <Quest id='reload' npc='rebel' category='chain'>
        <Prerequisites><RequireQuest id='embargo' /></Prerequisites>
        <Objectives><Custom id='x' target='x' /></Objectives>
        <Rewards />
      </Quest>
    </Quests>
    """);
var rules = QuestRules.Parse(fixtureNpcs, fixtureQuests);
Check(rules.Quests["reload"].Requires.Contains("embargo") &&
    rules.Quests["embargo"].Rewards.Unlock.Contains("reload") &&
    rules.Quests["embargo"].Rewards.Reputation["separatists"] == 4 &&
    rules.Quests["embargo"].Rewards.Reputation["coalition"] == -2, "fixture faction contract");
Console.WriteLine("PASS split catalogs, cross-file references, diagnostics and signed faction merging");

HashSet<string>? english = null;
foreach (string language in new[] { "English", "Chinese" })
{
    var pack = XElement.Load(Path.Combine(root, "text", language + "Quests.xml")).Elements().ToDictionary(e => e.Name.LocalName, e => e.Value);
    var keys = pack.Keys.ToHashSet();
    if (english != null) { Check(keys.SetEquals(english), "bilingual key parity"); }
    english = keys;
    var text = new QuestText(k => pack.GetValueOrDefault(k, ""), id => "ITEM/" + id);
    foreach (var q in shippedRules.Quests.Values)
    {
        Check(text.Title(q.Id) != q.Id && text.Field(q.Id, "desc") != "" && text.Npc(q.Npc, "role") != "", "text contract " + q.Id);
    }
    var syntheticPack = new Dictionary<string, string>(pack)
    {
        ["dda.quest.start.title"] = "Start",
        ["dda.quest.start.quote"] = "Quoted line",
    };
    var fallbackText = new QuestText(k => syntheticPack.GetValueOrDefault(k, ""), id => "ITEM/" + id);
    var delivery = rules.Quests["start"];
    Check(fallbackText.Title("missing") == "missing" && fallbackText.Field("missing", "desc") == "" && fallbackText.Field("start", "location") == "", "optional fields");
    Check(fallbackText.Field("next", "quote") == "" && fallbackText.Field("start", "quote") != "", "optional quote");
    Check(fallbackText.Objective(delivery, delivery.Objectives[0]).Contains("ITEM/engineeringplastic"), "localized delivery fallback");
}
Console.WriteLine("PASS bilingual rules, title/description/objective fallbacks and optional quote");

var state = new QuestState();
Quest start = rules.Quests["start"], next = rules.Quests["next"],
    watch = rules.Quests["watch"], arrival = rules.Quests["arrival"];
bool Apply(Quest q, QuestAction action, bool npc = true) => state.Apply(rules, q, action, npc, _ => true);
Check(!Apply(next, QuestAction.Accept) && !Apply(start, QuestAction.Accept, false), "accept gates");
Check(Apply(start, QuestAction.Accept) && !Apply(start, QuestAction.Accept), "single acceptance");
int takeCalls = 0;
int Take(string target, int remaining)
{
    takeCalls++;
    int taken = Math.Min(remaining, state.Stock.GetValueOrDefault(target));
    state.Stock[target] = state.Stock.GetValueOrDefault(target) - taken;
    return taken;
}
var plastic = start.Objectives.Single();
bool HandIn(Quest quest, string objective, bool atNpc = true) => state.Deliver(quest, objective, atNpc, Take);
state.Stock["engineeringplastic"] = 4;
Check(!Apply(start, QuestAction.Submit) && state.Progress(start, plastic) == 0, "stock alone cannot complete a legacy active objective");
Check(!HandIn(start, plastic.Id, false) && !HandIn(start, "unknown") && takeCalls == 0, "validate location and objective before taking anything");
state.Stock["engineeringplastic"] = 0;
Check(!HandIn(start, plastic.Id) && state.Progress(start, plastic) == 0, "zero stock rejected");
state.Stock["engineeringplastic"] = 1;
Check(HandIn(start, plastic.Id) && state.Stock["engineeringplastic"] == 0 && state.Progress(start, plastic) == 1 && !Apply(start, QuestAction.Submit), "partial delivery");
var partial = QuestState.Read(state.Write(true));
Check(partial.Active[start.Id][plastic.Id] == 1 && partial.Stock["engineeringplastic"] == 0, "partial snapshot");
state = QuestState.Read(state.Write());
Check(state.Progress(start, plastic) == 1 && state.Stock.Count == 0, "reload keeps delivered count independently of stock");
state.Stock["engineeringplastic"] = 6;
Check(HandIn(start, plastic.Id) && state.Stock["engineeringplastic"] == 3 && state.Status(rules, start) == QuestStatus.Ready, "take exactly the remaining three");
int callsAtReady = takeCalls;
Check(!HandIn(start, plastic.Id) && takeCalls == callsAtReady && !Apply(start, QuestAction.Submit, false), "duplicate hand-in and remote settlement rejected");
Check(!state.Apply(rules, start, QuestAction.Submit, true, _ => false) && state.Progress(start, plastic) == 4, "reward failure preserves delivery");
int marks = 0, reputation = 0, rewards = 0;
bool Settle(Quest q)
{
    marks += q.Rewards.Marks;
    if (q.Rewards.Reputation.TryGetValue("coalition", out int rep)) { reputation += rep; }
    rewards += q.Rewards.Items.Where(i => i.Id == "deep_plate_carrier").Sum(i => i.Count);
    return true;
}
Check(state.Apply(rules, start, QuestAction.Submit, true, Settle) && !state.Apply(rules, start, QuestAction.Submit, true, Settle), "settles once");
Check(state.Stock["engineeringplastic"] == 3 && takeCalls == callsAtReady && !HandIn(start, plastic.Id) && marks == 600 && rewards == 1 && state.Trust["broker"] == 3, "settlement totals");
Check(state.Unlocked.Contains(next.Id) && !Apply(start, QuestAction.Accept) && Apply(next, QuestAction.Accept), "chain unlock");
Check(Apply(watch, QuestAction.Accept) && state.Advance(rules, ObjectiveType.KillTag, x => x == "dda_pirate", 2), "shared combat counter");
state.Stock["steel"] = 10;
state.LastPort = 3;
string save = state.Write();
Check(QuestState.Read(state.Write(true)).Stock["steel"] == 10, "snapshot includes visible cargo");
state = QuestState.Read(save);
Check(state.LastPort == 3 && state.Stock.Count == 0 && state.Write() == save && state.Progress(watch, watch.Objectives[0]) == 2, "persistent progress, transient stock");
Check(!Apply(watch, QuestAction.Abandon) && state.Progress(watch, watch.Objectives[0]) == 2, "abandon disabled");
Check(state.Advance(rules, ObjectiveType.KillTag, x => x == "dda_pirate", 8) && !state.Advance(rules, ObjectiveType.KillTag, _ => true), "counter saturation");
Check(state.Apply(rules, watch, QuestAction.Submit, false, Settle) && reputation == 2 && Apply(watch, QuestAction.Accept), "remote repeatable");
Check(Apply(arrival, QuestAction.Accept) && state.Advance(rules, ObjectiveType.ReachLocation, x => x == "deep_outpost_fight") &&
    state.Advance(rules, ObjectiveType.KillTag, x => x == "dda_pirate", 6) && Apply(arrival, QuestAction.Submit, false), "arrival and remote completion");
var extra = start with
{
    Id = "extra", Remote = true,
    Requires = [],
    Objectives = [
    new("a",ObjectiveType.DeliverItem,"steel",2),new("b",ObjectiveType.DeliverItem,"STEEL",3),new("c",ObjectiveType.Custom,"relay",1)]
};
rules.Quests.Add(extra.Id, extra);
Check(Apply(extra, QuestAction.Accept), "extra accepted");
state.Stock["steel"] = 4;
Check(!HandIn(extra, "c") && takeCalls == callsAtReady && !state.Advance(rules, ObjectiveType.DeliverItem, _ => true), "only delivery objectives can take items");
Check(HandIn(extra, "b", false) && state.Progress(extra, extra.Objectives[1]) == 3 && state.Stock["steel"] == 1, "single remote hand-in in full");
Check(state.Progress(extra, extra.Objectives[0]) == 0 && HandIn(extra, "a") && state.Progress(extra, extra.Objectives[0]) == 1 &&
    !HandIn(extra, "a") && !Apply(extra, QuestAction.Submit), "same-target objectives credit only the chosen row");
state.Stock["steel"] = 2;
Check(HandIn(extra, "a") && state.Advance(rules, ObjectiveType.Custom, id => id == "relay") && Apply(extra, QuestAction.Submit, false) &&
    state.Stock["steel"] == 1, "mixed objective settlement leaves spare item untouched");
Console.WriteLine("PASS partial/full hand-in, duplicate and invalid requests, stock-independent save/snapshot, rewards, prerequisites, shared progress and repeat");

int layouts = 0;
foreach (var size in new[] { (960, 540), (1280, 720), (1920, 1080), (2560, 1440), (3440, 1440) })
    foreach (float scale in new[] { .75f, 1f, 1.5f, 2f })
        foreach (bool dialogue in new[] { false, true })
        {
            int width = (int)(size.Item1 * (dialogue ? .84f : .74f));
            int height = (int)(size.Item2 * (dialogue ? .732f : .70f));
            var l = new QuestLayout(width, height, scale);
            int gap = (int)Math.Round(5 * scale);
            int side = Math.Min(width / 12, QuestLayout.SidebarLimit(height, 6, gap));
            Check(side > 0 && 6 * side + 5 * gap <= height, "six square sidebar buttons fit");
            Check(l.Left.Y == l.Right.Y && l.Left.Bottom == l.Right.Bottom && l.Left.Right < l.Right.X, "panel bounds");
            Check(l.Summary.Bottom == l.Actions.Bottom && l.List.Bottom < l.Summary.Y && l.List.Height > 0, "footer alignment");
            var cells = Enumerable.Range(0, 3).Select(i => l.Filters.Cell(i, 3, l.Padding)).ToArray();
            Check(cells[0].X == l.List.X && cells[^1].Right == l.List.Right && cells.Max(c => c.Width) - cells.Min(c => c.Width) <= 1, "three equal filters");
            Check(l.Header.X == l.Body.X && l.Header.Right == l.Actions.Right && l.Body.Height > 0, "detail edges");
            var (a, m) = QuestLayout.Sender(l.Header.Width, l.Header.Height, l.Gap);
            Check(a.Width == a.Height && a.Right < m.X && m.Right == l.Header.Width, "avatar separation");
            foreach (int measured in new[] { 32, 64, 160 })
            {
                var (label, column) = QuestLayout.Objective(l.Body.Width, l.Row, measured, l.Padding);
                Check(label.Right + l.Padding == column.X && column.Right == l.Body.Width, "shared check column");
            }
            layouts++;
        }
Console.WriteLine($"PASS {layouts} resolution/scale/mode layouts");
Check(QuestRichText.Plain("‖color:gui.blue‖钨刚‖end‖ ×4") == "钨刚 ×4", "plain strips rich tags");
Check(QuestRichText.CleanDescription("‖color:gui.red‖（无光海原，渊洋）‖end‖\n精炼钨与刚素棒的结合体") == "精炼钨与刚素棒的结合体",
    "clean removes color-wrapped Chinese parenthetical tip line");
Check(QuestRichText.CleanDescription("严苛的CQB训练\n （‖color:gui.red‖ 室内作战时‖end‖：+20%移速）") == "严苛的CQB训练",
    "clean removes parenthetical tip with inner color tag");
Check(QuestRichText.CleanDescription("‖color:gui.yellow‖高度提纯黄金，价值连城！‖end‖") == "‖color:gui.yellow‖高度提纯黄金，价值连城！‖end‖",
    "clean preserves rich-colored lore without parentheses");
Check(QuestRichText.CleanDescription("Plate lore.\n‖color:gui.red‖(Blunt Trauma (Non-Penetrating): 0.1)‖end‖\n(-50% Speed)") == "Plate lore.",
    "clean removes nested English parenthetical tips");
Check(QuestRichText.CleanDescription("‖color:gui.red‖（仅提示）‖end‖") == "", "clean drops all-tip description completely");
Check(QuestRichText.Truncate("‖color:gui.yellow‖高度提纯黄金，价值连城！‖end‖", 4, true) == "‖color:gui.yellow‖高度提纯...‖end‖",
    "rich truncate preserves and closes color tag");
Console.WriteLine("PASS rich text parsing, truncation and item description parenthetical cleaning");
var shippedContracts = ContractRules.Load(Path.Combine(root, "Quests"));
Check(shippedContracts.OrderedGroups.Length > 0 && shippedContracts.OrderedTiers.Length > 0 && shippedContracts.OrderedContracts.Length > 0,
    "shipped contract rules load");
Check(shippedContracts.TotalScore(shippedContracts.OrderedContracts.Select(c => c.Id)) ==
    shippedContracts.OrderedContracts.Sum(shippedContracts.GetScore), "shipped contract total score consistency");
var contractRules = ContractRules.Parse(XElement.Parse("""
    <Contracts terminal="term_all" baseRewardItem="base_ssd" baseRewardCount="1">
      <Groups>
        <Group id="g1" terminal="" order="1" />
        <Group id="g2" terminal="term_g2" order="2" />
      </Groups>
      <Tiers>
        <Tier id="N1" color="#78C28A" rewardItem="crate_normal" rewardCount="1" score="1" order="1" />
        <Tier id="N2" color="#D9A95C" rewardItem="crate_exquisite" rewardCount="1" score="2" order="2" />
        <Tier id="N3" color="#C96F67" rewardItem="crate_rare" rewardCount="1" score="3" order="3" />
      </Tiers>
      <Contract id="c_n3_a" group="g1" tier="N3" />
      <Contract id="c_n3_b" group="g1" tier="N3" banTags="sniper,rifle" exemptTags="allow_me" />
      <Contract id="c_n2" group="g1" tier="N2" banTags="heavy" containerScope="armor" />
      <Contract id="c_n1" group="g1" tier="N1" banTags="sniper" containerScope="weapon" />
      <Contract id="c_var" group="g2" tier="N3" event="ev_default" requireMissionEvent="true">
        <Variant mission="m_coalition" event="ev_coalition" labelKey="lbl_coalition" />
      </Contract>
    </Contracts>
    """));
Check(contractRules.IsTerminal("term_all") && !contractRules.TryGetGroupByTerminal("term_all", out _) &&
    contractRules.IsTerminal("term_g2") && contractRules.TryGetGroupByTerminal("term_g2", out var g2) && g2!.Id == "g2" &&
    !contractRules.IsTerminal("unknown_terminal"), "contract terminal resolution");
var variantContract = contractRules.Contracts["c_var"];
Check(!contractRules.TryResolveEvent(variantContract, new HashSet<string>(StringComparer.OrdinalIgnoreCase), out _, out _),
    "requireMissionEvent disables contract without matching mission");
Check(contractRules.TryResolveEvent(variantContract, new HashSet<string>(StringComparer.OrdinalIgnoreCase) { "m_coalition" }, out string evId, out string labelKey)
    && evId == "ev_coalition" && labelKey == "lbl_coalition", "mission variant resolution");
var agg = contractRules.AggregateRewards(["c_n3_a", "c_n3_b", "c_n2", "c_n1"]);
var emptyAgg = contractRules.AggregateRewards([]);
Check(agg["crate_rare"] == 2 && agg["crate_exquisite"] == 1 && agg["crate_normal"] == 1
    && agg["base_ssd"] == 1 && emptyAgg.Count == 1 && emptyAgg["base_ssd"] == 1 && contractRules.HasAnyRewards([]),
    "reward crate and base reward aggregation");
Check(contractRules.TotalScore(["c_n3_a", "c_n3_b", "c_n2", "c_n1"]) == 9
    && contractRules.TotalScore(["c_n3_a", "C_N3_A"]) == 3, "contract total score calculation and deduplication");
Check(contractRules.Contracts["c_n1"].Event.Length == 0
    && contractRules.Contracts["c_n1"].BanTags.SequenceEqual(["sniper"])
    && contractRules.Contracts["c_n3_b"].ExemptTags.SequenceEqual(["allow_me"])
    && contractRules.Contracts["c_n2"].ContainerScope == ContractContainerScope.Armor
    && contractRules.Contracts["c_n1"].ContainerScope == ContractContainerScope.Weapon
    && contractRules.TryResolveEvent(contractRules.Contracts["c_n1"], new HashSet<string>(StringComparer.OrdinalIgnoreCase), out string emptyEv, out _)
    && emptyEv.Length == 0,
    "eventless contract ban rules");
var cState = new ContractState { Locked = true, Claimed = false, HasKeycard = true, HostAdminOnly = true };
cState.Confirmed.Add("c_var");
cState.ActiveEvents["c_var"] = "ev_coalition";
var cRoundtrip = ContractState.Read(cState.Write());
Check(cRoundtrip.Locked && !cRoundtrip.Claimed && cRoundtrip.HasKeycard && cRoundtrip.HostAdminOnly
    && cRoundtrip.Confirmed.Contains("c_var")
    && cRoundtrip.ActiveEvents["c_var"] == "ev_coalition",
    "contract state xml round-trip");
string presetTmp = Path.Combine(Path.GetTempPath(), $"dda-contract-presets-{Guid.NewGuid():N}.xml");
try
{
    var store = new ContractPresets(presetTmp);
    Check(store.TryAdd("  高难速刷  ", ["c_n3_a", "C_N3_A", "c_n1"], out _) && store.Items[0].Name == "高难速刷" && store.Items[0].ContractIds.Count == 2,
        "preset add trims name and deduplicates");
    Check(!store.TryAdd("高难速刷", [], out string dupErr) && dupErr == "preset_exists", "preset rejects duplicate name");
    Check(store.TryOverwrite("高难速刷", ["c_n2"]) && store.Find("高难速刷")!.ContractIds.SequenceEqual(["c_n2"]), "preset overwrite");
    Check(store.TryRename("高难速刷", new string('A', 40), out _) && store.Items[0].Name.Length == ContractPresets.MaxNameLength, "preset rename clamps length");
    var reloaded = new ContractPresets(presetTmp);
    reloaded.Load();
    Check(reloaded.Items.Count == 1 && reloaded.Items[0].ContractIds.SequenceEqual(["c_n2"]), "preset persistence reload");
    Check(reloaded.Delete(reloaded.Items[0].Name) && reloaded.Items.Count == 0, "preset delete");
}
finally
{
    if (File.Exists(presetTmp)) { File.Delete(presetTmp); }
}
Console.WriteLine("PASS contract rules, variant resolution, reward aggregation, state round-trip and preset CRUD");
if (args.Length > 0) { NativeChecks.Run(args); }
