using Barotrauma.Items.Components;

namespace DDA.EnemyAI;

internal static class GuardSystem
{
    private sealed record CrewEquipment(Identifier Template);
    private static readonly ConditionalWeakTable<Character,CrewEquipment> crewEntrants = new();
    private static bool SparringEntrant(Character c) => c.HumanPrefab?.Identifier == "deep_pirate_soldier" || crewEntrants.TryGetValue(c,out _);
    private static readonly ConditionalWeakTable<Character, ShotCount> sparShots = new();
    private sealed class ShotCount { internal int Count; }
    // Test telemetry. Observe the engine result even if armor or a status effect absorbs all immediate damage.
    private sealed class ImpactReadout
    {
        internal readonly Dictionary<ushort, (int events, float damage)> Hits = new();
    }
    private static readonly ConditionalWeakTable<Character, ImpactReadout> impactReadouts = new();
    [HarmonyPatch(typeof(Attack), nameof(Attack.DoDamageToLimb))]
    private static class ObserveLimbResult
    {
        private static void Postfix(Character attacker, Limb targetLimb, AttackResult __result)
        {
            if (attacker == null || !impactReadouts.TryGetValue(targetLimb.character, out var meter)) return;
            var prior = meter.Hits.GetValueOrDefault(attacker.ID);
            meter.Hits[attacker.ID] = (prior.events + 1, prior.damage + __result.Damage);
        }
    }
    private static readonly ConditionalWeakTable<GameSession,List<Character>> stagedBots = new();
    private static readonly ConditionalWeakTable<Character, object> heldForSetup = new();
    [HarmonyPatch(typeof(HumanAIController), nameof(HumanAIController.Update))]
    private static class HoldFixtureDecision
    {
        private static bool Prefix(HumanAIController __instance) => !heldForSetup.TryGetValue(__instance.Character,out _);
    }
    // Positive current vitality penalties from effects the game attributes to a staged entrant.
    private static float EntrantVitalityLoss(Character target)
    {
        if (!impactReadouts.TryGetValue(target,out _)) return 0;
        return target.CharacterHealth.GetAllAfflictions()
            .Where(a => a.Source is { TeamID: CharacterTeamType.Team1 } source && a.Strength > 0 && impactReadouts.TryGetValue(source,out _))
            .Sum(a => Math.Max(0, a.GetVitalityDecrease(target.CharacterHealth)));
    }
    private static (int magazines, int rounds, int loadedInGun) Supply(Character actor)
    {
        int magazines=0, rounds=0, inGun=0;
        var seen = new HashSet<Item>();
        void Collect(Inventory inv)
        {
            foreach (var item in inv.AllItems)
            {
                if (!seen.Add(item)) continue;
                if (item.OwnInventory?.Container is VCE_VirtualizedMagazine.VirtualizedMagazine mag)
                {
                    magazines++;
                    rounds += mag.LoadedCount;
                    if (item.ParentInventory?.Owner is Item gun && gun.GetComponent<RangedWeapon>() != null)
                        inGun += mag.LoadedCount;
                }
                else if (item.OwnInventory is { } nested) Collect(nested);
            }
        }
        Collect(actor.Inventory);
        return (magazines, rounds, inGun);
    }
    private static readonly Dictionary<Character, GuardController> guards = new();
    private static readonly ConditionalWeakTable<Item, GearState> equipment = new();
    private sealed class GearState { internal bool NightVision, OpenMask, Scanner; }
    internal static bool HasNightVision(Item? item) => item != null && equipment.TryGetValue(item, out var s) && s.NightVision;
    internal static bool ScannerEnabled(Item item) => equipment.TryGetValue(item,out var state) && state.Scanner;
    internal static bool HasOpenMask(Item? item) => item != null && equipment.TryGetValue(item, out var s) && s.OpenMask;
    private static readonly ConditionalWeakTable<StatusEffect, object> observedEffects = new();
    private const string Usage = "ddaai [ID] | record | samples ID [offset] | steps ID | trial ID [off|rule|search|hold|return|net WEIGHTS] | duties | duty ID | combat [auto|registered|private] | breach ID on|off | optics observer subject | raidstate IDs";
    private static readonly DebugConsole.Command command = new("ddaai", Usage, Inspect, isCheat: true);
    private static DutyAction[]? missionTable;
    private static PatrolStyle missionPatrol;
    private static HandoffPolicy? missionHandoff;
    private static bool useRoundDefaults, stationMode, missionTimeBids;
    private static bool? combatOverride;
    private static bool MissionCombat => GameMain.GameSession?.Campaign != null || GameMain.GameSession?.GameMode?.Preset == GameModePreset.Mission;
    internal static bool RegisterCombat(GuardController guard) => combatOverride ??
        (MissionCombat && guard.Policy.Tier >= 8 && guard.Station?.MissionCombat == true);
    private static bool recordNext;
    private static GuardRecording? recording;
    private static GameSession? session;
    private static double nextPrune;
    private static bool Authority => GameMain.NetworkMember is not { IsClient: true };

    internal static void Init() => DebugConsole.Commands.Add(command);
    internal static void Dispose()
    {
        DebugConsole.Commands.Remove(command);
        foreach (var pair in observedEffects)
        {
            pair.Key.statusEffectActions.RemoveAll(action => action is GuardEffect);
        }
        observedEffects.Clear();
    }
    internal static void Clear()
    {
        PatrolBridge.Stop(true);
        missionTable = null;
        missionPatrol = PatrolStyle.Original;
        missionHandoff = null;
        useRoundDefaults = true;
        stationMode = false;
        missionTimeBids = false;
        combatOverride = null;
        foreach (var controller in guards.Values) controller.ReleaseCombat();
        guards.Clear();
        equipment.Clear();
        GuardSenses.Clear();
        session = null;
        nextPrune = 0;
        recordNext = false;
        recording = null;
    }
    internal static void Update(float deltaTime)
    {
        if (!Authority) { return; }
        EnsureSession();
        if (GameMain.GameSession == null) { return; }
        if (GameMain.GameSession.RoundDuration >= nextPrune)
        {
            if (useRoundDefaults && (GameMain.GameSession.Campaign != null || GameMain.GameSession.GameMode?.Preset == GameModePreset.Mission))
            {
                useRoundDefaults = false;
                if (LoadDutyNetwork("adaptive") is { } network)
                {
                    missionTable = DutyObservation.Policy(network);
                    missionPatrol = PatrolStyle.Learned;
                    stationMode = true;
                }
            }
            foreach (var pair in guards)
            {
                if (pair.Key.Removed || pair.Key.IsDead || !Eligible(pair.Key))
                {
                    guards.Remove(pair.Key);
                    pair.Value.ReleaseCombat();
                }
            }
            if (missionTable != null)
            {
                foreach (var (c, controller) in guards)
                {
                    if (controller.DutyDisabled || controller.Duty != null || controller.Station != null ||
                        controller.Trial != null || c.CurrentHull == null || MissionDuty(c) is not bool hunter) continue;
                    StationRole role = hunter ? StationRole.Hunter : StationRole.Outpost;
                    if (stationMode)
                    {
                        if (!hunter && OrdinaryGarrison(c)) role = StationRole.Ordinary;
                        controller.AssignStation(new(c,role,SpawnMission(c),timeBids:missionTimeBids && role == StationRole.Outpost));
                    }
                    if (role != StationRole.Ordinary)
                    {
                        controller.Duty = new(c, hunter, missionTable, controller.Policy.Tier >= 8 ? missionPatrol : PatrolStyle.Original,
                            controller.Policy.Tier >= 8 ? missionHandoff : null);
                        if (MissionCombat && controller.Policy.Tier >= 8) controller.EnableBreach(true);
                    }
                }
            }
            GuardSenses.PruneSmoke();
            nextPrune = GameMain.GameSession.RoundDuration + 1;
        }
        if (guards.Count > 0) { GuardSenses.SampleSteps(); }
    }
    private static void EnsureSession()
    {
        if (ReferenceEquals(session, GameMain.GameSession)) { return; }
        Clear();
        session = GameMain.GameSession;
    }
    private static bool Eligible(Character c) => Authority && c.IsBot && !c.IsOnPlayerTeam &&
        c.TeamID != CharacterTeamType.FriendlyNPC && c.HumanPrefab is { } prefab &&
        DeepDivingArmory.SupporterPack.Owns(prefab.ContentPackage, DeepDivingArmory.Plugin.Package);

    private static int Tier(Character c)
    {
        string set = c.HumanPrefab.NpcSetIdentifier.Value;
        if (set is "deep_pirate" or "deep_pirate_elite")
        {
            return SpawnMission(c) switch
            {
                "deep_destory_pirate_base_hard" => 5,
                "deep_destory_pirate_base_normal" => 4,
                _ => 3
            };
        }
        if (set == "deep_separatists_elite" && SpawnMission(c) == "deep_destory_separatist_base_normal") { return 6; }
        return set switch
        {
            "deep_separatists_moderate" => 6,
            "deep_separatists_hard" or "deep_separatists_elite" or "deep_co" or "deep_co_elite" => 7,
            "deep_ghost" or "deep_ghost_elite" => 8,
            "deep_grizzlies" or "deep_grizzlies_elite" => 9,
            _ => 0
        };
    }
    internal static bool HunterPrefab(Character c) => c.HumanPrefab.Identifier.Value.EndsWith("_hunter_elite", StringComparison.Ordinal) ||
        (c.HumanPrefab.NpcSetIdentifier == "deep_pigcat_team" && c.HumanPrefab.Identifier.Value.EndsWith("_hunter", StringComparison.Ordinal));
    private static bool? MissionDuty(Character c) => HunterPrefab(c) ? true :
        Tier(c) >= 8 && SpawnMission(c)?.StartsWith("deep_destory_", StringComparison.Ordinal) == true ? false : null;
    private static bool OrdinaryGarrison(Character c)
    {
        string id = c.HumanPrefab.Identifier.Value;
        return !id.EndsWith("_elite", StringComparison.Ordinal) && !id.EndsWith("_leader", StringComparison.Ordinal);
    }

    private static string? SpawnMission(Character c) =>
        GameMain.GameSession.Missions.FirstOrDefault(m => m.characters.Contains(c))?.Prefab.Identifier.Value;
    private static GuardController? Get(Character c)
    {
        if (!Eligible(c) || c.Removed || c.IsDead || c.AIController is not HumanAIController ai || GameMain.GameSession == null)
        {
            if (guards.Remove(c,out var previous)) previous.ReleaseCombat();
            return null;
        }
        EnsureSession();
        if (guards.TryGetValue(c, out var guard)) { return guard; }
        int tier = Tier(c);
        if (tier == 0 && missionTable != null && HunterPrefab(c)) { tier = 8; }
        if (tier == 0) { return null; }
        if (recordNext) { recording = new GuardRecording(c.ID, tier); }
        var controller = new GuardController(c, ai, tier, recordNext ? recording : null);
        recordNext = false;
        return guards[c] = controller;
    }

    internal static void Emit(Character? source, Vector2 position, Hull? hull, CueKind kind, float range)
    {
        foreach (var (listener, guard) in guards)
        {
            if (listener == source || listener.Removed || !listener.IsBot || listener.IsIncapacitated || listener.IsOnPlayerTeam) { continue; }
            if (source != null && !source.IsOnPlayerTeam && GuardSenses.CanSee(listener, source)) { continue; }
            if (GuardSenses.TryHear(listener, position, hull, kind, range, out var place))
            {
                guard.Hear(kind, place);
            }
        }
    }
    internal static void Report(Character from, GuardPlace clue)
    {
        guards.TryGetValue(from, out var origin);
        origin?.Duty?.Relay?.Offer(clue);
        WifiComponent? sender = Radio(from);
        if (sender == null) { return; }
        foreach (var (c, guard) in guards)
        {
            if (c == from || c.Removed || c.IsIncapacitated || guard.Policy.Tier < 6 || !SameSquad(from, c)) { continue; }
            var receiver = Radio(c);
            if (receiver != null && receiver.CanReceive(sender))
            {
                // Report the observed compartment, without an entity handle or a fresh target position.
                var cell = new Vector2(MathF.Round(clue.Local.X / 200) * 200, MathF.Round(clue.Local.Y / 200) * 200);
                var reported = new GuardPlace(clue.Sub, cell);
                guard.Hear(CueKind.Report, reported);
                if (origin?.Visible is { } seen && GuardSenses.CanSee(from,seen)) guard.Breach?.Heat.Report(reported,guard.Clock);
            }
        }
    }
    internal static WifiComponent? Radio(Character c) => ChatMessage.CanUseRadio(c, out var radio) &&
        radio.Item.Condition > 0 ? radio : null;
    internal static bool AccountForSquadStep(StationDuty listener, GuardPlace heard)
    {
        foreach (var guard in guards.Values)
            if (guard.Station?.CanConfirmStep(listener,heard) == true) return true;
        return false;
    }
    internal static StationDuty? FindStationPartner(StationDuty caller, Hull room, bool quiet = false)
    {
        StationDuty? best = null;
        float lowest = float.MaxValue;
        foreach (var (c,guard) in guards)
        {
            if (guard.Station is not { } peer || guard.Visible != null || guard.Trial != null ||
                !peer.CanAnswer(caller,room,quiet)) continue;
            // Each reachable volunteer bids with the room it currently occupies.
            float distance;
            if (caller.UsesTravelBids && !quiet)
            {
                distance = caller.EstimateResponse(peer,room,out _);
                if (!float.IsFinite(distance)) continue;
            }
            else
            {
                var here = c.CurrentHull!.WorldPosition;
                distance = Vector2.DistanceSquared(here,room.WorldPosition);
                if (peer.Role == StationRole.Ordinary)
                    distance = Math.Min(distance,Vector2.DistanceSquared(here,caller.Actor.CurrentHull!.WorldPosition));
            }
            if (distance < lowest || distance == lowest && c.ID < best!.Actor.ID)
            {
                lowest = distance;
                best = peer;
            }
        }
        return best;
    }
    internal static bool OfferHandoff(Character from, GuardHandoff origin, Hull room, bool near, int number)
    {
        if (Radio(from) is not { } sender) return false;
        foreach (var (c, guard) in guards)
        {
            if (guard.Duty?.Relay is not { } peer || c == from || c.Removed || c.IsIncapacitated ||
                guard.Visible != null || !SameSquad(from,c) || c.CurrentHull?.Submarine != room.Submarine) continue;
            if (Radio(c) is { } receiver && receiver.CanReceive(sender) && sender.CanReceive(receiver) &&
                peer.Receive(from,origin,room,near,number)) return true;
        }
        return false;
    }
    internal static void FinishHandoff(Character from, Character to, GuardHandoff origin, int number)
    {
        if (to.Removed || to.IsIncapacitated || !SameSquad(from,to) || !guards.TryGetValue(to,out var recipient)) return;
        if (recipient.Duty?.Relay == origin && Radio(from) is { } sender && Radio(to)?.CanReceive(sender) == true)
            origin.Checked(number);
    }
    internal static int ReportPatrol(Character from, Hull room, Hull? destination, double time)
    {
        var sender = Radio(from);
        int delivered = 0;
        foreach (var (c, guard) in guards)
        {
            var route = guard.Duty?.Route;
            bool stationListener = guard.Station?.UsesRouteReports == true;
            if ((route == null && !stationListener) || c == from || c.Removed || c.IsIncapacitated ||
                c.Submarine != from.Submarine || !SameSquad(from,c)) continue;
            bool inSight = c.CurrentHull == room && GuardSenses.CanSee(c,from);
            if (!inSight && (sender == null || Radio(c)?.CanReceive(sender) != true)) continue;
            route?.Receive(room,destination,time);
            if (stationListener) guard.Station!.ReceivePatrol(room,destination,time);
            delivered++;
        }
        return delivered;
    }
    internal static bool SameSquad(Character a, Character b) => a.TeamID == b.TeamID && b.HumanPrefab != null &&
        Faction(a.HumanPrefab.NpcSetIdentifier.Value).SequenceEqual(Faction(b.HumanPrefab.NpcSetIdentifier.Value));

    private static ReadOnlySpan<char> Faction(string set)
    {
        // Mission sets share a faction prefix, e.g. deep_separatists_moderate and deep_separatists_elite.
        var name = set.AsSpan();
        int prefix = name.IndexOf('_');
        if (prefix < 0) { return name; }
        int suffix = name[(prefix + 1)..].IndexOf('_');
        return suffix < 0 ? name : name[..(prefix + 1 + suffix)];
    }

    [HarmonyPatch(typeof(AIObjectiveManager), nameof(AIObjectiveManager.DoCurrentObjective))]
    private static class Execute
    {
        private static bool Prefix(AIObjectiveManager __instance, Character ___character, float deltaTime) =>
            Get(___character)?.Tick(__instance, deltaTime) ?? true;
    }
    [HarmonyPatch(typeof(HumanAIController), nameof(HumanAIController.AddCombatObjective))]
    private static class NativeCombat
    {
        private static bool Prefix(HumanAIController __instance) => Get(__instance.Character) == null;
    }
    [HarmonyPatch(typeof(AIObjectiveCombat), "UseWeapon")]
    private static class FireGate
    {
        private static bool Prefix(AIObjectiveCombat __instance)
        {
            bool owned = guards.TryGetValue(__instance.character,out var previous) && previous.OwnsRegistered(__instance);
            var guard = Get(__instance.character);
            return guard == null ? !owned : guard.Visible == __instance.Enemy && guard.CanFire;
        }
    }

    // Let the normal idle objective request the game's run gait only during a survey transit.
    // HumanAIController still applies ForceWalk, CanRun, equipment and movement constraints.
    [HarmonyPatch(typeof(AIObjective), nameof(AIObjective.ForceRun), MethodType.Getter)]
    private static class PatrolGait
    {
        private static void Postfix(AIObjective __instance, ref bool __result)
        {
            if (!__result && __instance is AIObjectiveIdle && guards.TryGetValue(__instance.character,out var guard) &&
                guard.Action == GuardAction.Patrol && guard.Station?.UsingFree != true && guard.Duty?.Route?.RunInTransit == true) __result = true;
        }
    }

    // Attach to the status effect that actually passed its conditions. This preserves
    // the firing weapon's own suppressed/unsuppressed sound range, including VCE weapons.
    [HarmonyPatch(typeof(StatusEffect), nameof(StatusEffect.Load))]
    private static class ReadEffects
    {
        private static void Postfix(StatusEffect __result, ContentXElement element)
        {
            var xml = element.Element;
            if (__result == null) { return; }
            bool gun = xml.Parent?.Name.LocalName.EndsWith("RangedWeapon", StringComparison.OrdinalIgnoreCase) == true &&
                       xml.GetAttributeString("type", "").Equals("OnUse", StringComparison.OrdinalIgnoreCase);
            float range = 0;
            float smokeRange = 0;
            string? gear = xml.GetAttributeString("targetitemcomponent","") == "StatusHUD" &&
                xml.GetAttributeBool("showtexts",false) ? (xml.GetAttributeBool("drawhudwhenequipped",false) ? "ScannerOn" : "ScannerOff") : null;
            foreach (var child in xml.Elements())
            {
                string name = child.Name.LocalName;
                if (name.Equals("Affliction", StringComparison.OrdinalIgnoreCase) && child.GetAttributeString("identifier", "") == "m18_smoke")
                {
                    smokeRange = xml.GetAttributeFloat("range", 0f);
                }
                if (gun && name.Equals("sound", StringComparison.OrdinalIgnoreCase))
                {
                    range = Math.Max(range, child.GetAttributeFloat("range", 1000f));
                }
                if (name is "DDA_NightVision_On" or "DDA_NightVision_Off" or "DDA_ALTYN_Open" or "DDA_ALTYN_Origin" or "DDA_MASKA_Open" or "DDA_MASKA_Origin")
                {
                    gear = name;
                }
            }
            if (range <= 0 && gear == null && smokeRange <= 0) { return; }
            observedEffects.GetOrCreateValue(__result);
            __result.statusEffectActions.Add(new GuardEffect(range, gear, smokeRange));
        }
    }
    private sealed class GuardEffect(float range, string? gear, float smokeRange) : IStatusEffectAction
    {
        public void Apply(StatusEffectParams effect)
        {
            if (!Authority || effect.Entity is not Item item) { return; }
            if (smokeRange > 0) { GuardSenses.Smoke(item, smokeRange); }
            if (gear != null)
            {
                GearState state = equipment.GetOrCreateValue(item);
                if (gear.StartsWith("DDA_NightVision", StringComparison.Ordinal)) { state.NightVision = gear.EndsWith("_On", StringComparison.Ordinal); }
                else if (gear is "ScannerOn" or "ScannerOff") { state.Scanner = gear == "ScannerOn"; }
                else { state.OpenMask = gear.EndsWith("_Open", StringComparison.Ordinal); }
            }
            if (range > 0 && guards.Count != 0)
            {
                var owner = item.GetRootInventoryOwner() as Character;
                Emit(owner, item.WorldPosition, item.CurrentHull, CueKind.Gunshot, range);
            }
        }
    }
    private sealed class DirectSound(ItemPrefab prefab)
    {
        internal readonly float Range = prefab.ConfigElement.Element.Descendants()
            .Where(e => e.Name.LocalName.Equals("Sound", StringComparison.OrdinalIgnoreCase) &&
                e.Parent?.Name.LocalName.EndsWith("RangedWeapon", StringComparison.OrdinalIgnoreCase) == true &&
                e.GetAttributeString("type", "").Equals("OnUse", StringComparison.OrdinalIgnoreCase))
            .Select(e => e.GetAttributeFloat("range", 1000f)).DefaultIfEmpty(0f).Max();
    }
    private static readonly ConditionalWeakTable<ItemPrefab, DirectSound> directSounds = new();
    [HarmonyPatch(typeof(Item), nameof(Item.UseItemComponent))]
    private static class DirectShot
    {
        private static bool Prefix(Item __instance, ItemComponent ic, Character? user) =>
            ic is not RangedWeapon || user == null || Get(user) is not { } guard || guard.CanFire || guard.Breach?.FiringWeapon == __instance;

        private static void Postfix(Item __instance, ItemComponent ic, Character? user, bool __result)
        {
            if (!__result || ic is not RangedWeapon || guards.Count == 0 || !Authority) { return; }
            float range = directSounds.GetValue(__instance.Prefab, p => new DirectSound(p)).Range;
            if (range > 0) { Emit(user, __instance.WorldPosition, __instance.CurrentHull, CueKind.Gunshot, range); }
        }
    }
    [HarmonyPatch]
    private static class ProjectileLaunched
    {
        private static IEnumerable<System.Reflection.MethodBase> TargetMethods()
        {
            yield return AccessTools.DeclaredMethod(typeof(Projectile),nameof(Projectile.Shoot));
            yield return AccessTools.DeclaredMethod(typeof(VCE_VirtualizedMagazine.VirtualizedProjectile),nameof(Projectile.Shoot));
        }

        private static void Postfix(Character user)
        {
            if (user != null && sparShots.TryGetValue(user,out var sparCount)) sparCount.Count++;
            if (user != null && guards.TryGetValue(user, out var guard)) { guard.Fired(); }
        }
    }
    private static GuardNetwork? LoadDutyNetwork(string setting)
    {
        if (setting is not ("on" or "route" or "survey" or "adaptive" or "station") && HandoffPolicy.Parse(setting) == null)
            return GuardNetwork.Load(setting, 8) ?? GuardNetwork.Load(setting, 7) ?? GuardNetwork.Load(setting);
        using var stream = typeof(GuardSystem).Assembly.GetManifestResourceStream("DDA.MissionDutyWeights");
        if (stream == null) return null;
        using var reader = new System.IO.StreamReader(stream);
        string packed = reader.ReadToEnd().Trim();
        return GuardNetwork.Load(packed, 8) ?? GuardNetwork.Load(packed, 7);
    }

    private static void InspectDuty(string[] args)
    {
        static PatrolStyle Style(string setting) => setting switch
        {
            "route" => PatrolStyle.Coordinated,
            "survey" => PatrolStyle.Survey,
            "adaptive" or "station" => PatrolStyle.Learned,
            _ when HandoffPolicy.Parse(setting) != null => PatrolStyle.Learned,
            _ => PatrolStyle.Original
        };
        const string help = "ddaai duties station|eta|on|off|route|survey|adaptive|relay:H0,H1,H2,E0,E1,E2|WEIGHTS / ddaai duty ID [off] or [hunter|outpost|ordinary|auto POLICY]";
        if (!Authority || GameMain.GameSession == null) { DebugConsole.NewMessage(help); return; }
        EnsureSession();
        if (args is ["duties", var setting])
        {
            bool useTimeBids = setting == "eta";
            if (useTimeBids) setting = "station";
            var network = LoadDutyNetwork(setting);
            if (setting != "off" && network == null) { DebugConsole.NewMessage(help); return; }
            useRoundDefaults = false;
            stationMode = setting == "station";
            missionTimeBids = useTimeBids;
            missionTable = network == null ? null : DutyObservation.Policy(network);
            missionPatrol = Style(setting);
            missionHandoff = HandoffPolicy.Parse(setting);
            foreach (var pair in guards.ToArray())
            {
                pair.Value.EnableBreach(false);
                pair.Value.Duty = null;
                pair.Value.AssignStation(null);
                pair.Value.DutyDisabled = false;
                if (!Eligible(pair.Key) || (missionTable == null && Tier(pair.Key) == 0))
                {
                    guards.Remove(pair.Key);
                    pair.Value.ReleaseCombat();
                }
            }
            DebugConsole.NewMessage(missionTable == null ? "DDADUTY disabled" : "DDADUTY enabled");
            return;
        }
        if (args.Length < 2 || !ushort.TryParse(args[1], out ushort id) || Entity.FindEntityByID(id) is not Character c ||
            Get(c) is not { } g) { DebugConsole.NewMessage(help); return; }
        if (args.Length == 2)
        {
            if (g.Duty == null && g.Station == null) { DebugConsole.NewMessage("DDADUTY off"); return; }
            string status = g.Duty?.Describe() ?? "DDADUTY role=ordinary";
            DebugConsole.NewMessage($"{status}{g.Station?.Describe()} mission={SpawnMission(c) ?? "none"}");
            return;
        }
        if (args is [_, _, "off"]) { g.DutyDisabled = true; g.EnableBreach(false); g.Duty = null; g.AssignStation(null); DebugConsole.NewMessage("DDADUTY off"); return; }
        if (args is [_, _, var role, var policy] && c.CurrentHull != null)
        {
            if (policy is "wing00" or "wing01" or "wing10" or "wing11")
            {
                if (GameMain.GameSession?.GameMode?.Preset != GameModePreset.Sandbox ||
                    GameMain.Server is not { ConnectedClients.Count: 0 } || role is not ("outpost" or "hunter")) return;
                bool covered = Character.CharacterList.Any(ally => ally != c && ally.CurrentHull == c.CurrentHull &&
                    SameSquad(c,ally) && GuardSenses.CanSee(c,ally));
                int bias = policy[4] - '0', weight = policy[5] - '0' - bias;
                bool patrol = bias + weight * (covered ? 1 : 0) > 0;
                DebugConsole.NewMessage($"DDAWING id={c.ID} role={role} bit={(covered ? 1 : 0)} bias={bias} weight={weight} patrol={(patrol ? 1 : 0)}");
                policy = patrol ? "patrol" : "station";
            }
            bool timeBids = role == "outpost" && policy == "eta";
            if (timeBids) policy = "station";
            int cadence = 0;
            bool squadSteps = policy == "sweep2" && role is "outpost" or "ordinary" or "hunter";
            bool sweep = role == "outpost" && (policy == "sweep" || squadSteps);
            if (sweep || squadSteps)
            {
                cadence = sweep ? 1 : 0;
                policy = "station";
            }
            else if (role == "outpost" && policy is "rounds00" or "rounds01" or "rounds10" or "rounds11")
            {
                cadence = policy[c.CurrentHull.Rect.Width < 700 ? 6 : 7] == '1' ? 3 : 9;
                policy = "station";
            }
            bool? hunter = role switch { "auto" => MissionDuty(c), "hunter" => true, "outpost" => false, "ordinary" when policy == "station" => false, _ => null };
            DutyAction[]? table = policy switch
            {
                "follow" => Enumerable.Repeat(DutyAction.Follow, 64).ToArray(),
                "anchor" => Enumerable.Repeat(DutyAction.Anchor, 64).ToArray(),
                "patrol" => Enumerable.Repeat(DutyAction.Patrol, 64).ToArray(),
                _ => LoadDutyNetwork(policy) is { } net ? DutyObservation.Policy(net) : null
            };
            if (hunter.HasValue && table != null)
            {
                if (policy == "station" && role == "auto" && !hunter.Value && OrdinaryGarrison(c)) role = "ordinary";
                g.Trial = null;
                g.DutyDisabled = false;
                g.AssignStation(policy == "station" ? new(c, hunter.Value ? StationRole.Hunter : role == "ordinary" ? StationRole.Ordinary : StationRole.Outpost,SpawnMission(c),cadence,sweep,squadSteps,timeBids) : null);
                g.Duty = role == "ordinary" ? null : new(c, hunter.Value, table, g.Policy.Tier >= 8 ? Style(policy) : PatrolStyle.Original,
                    g.Policy.Tier >= 8 ? HandoffPolicy.Parse(policy) : null);
                DebugConsole.NewMessage((g.Duty?.Describe() ?? "DDADUTY role=ordinary") + g.Station?.Describe());
                return;
            }
        }
        DebugConsole.NewMessage(help);
    }

    private static void Inspect(string[] args)
    {
        ushort id = 0;
        if (args is ["breach", var breachId, "on" or "off"] && Authority && GameMain.GameSession != null &&
            ushort.TryParse(breachId,out ushort bid) && Entity.FindEntityByID(bid) is Character breacher &&
            Get(breacher) is { Policy.Tier: >= 8 } b)
        {
            b.EnableBreach(args[2] == "on");
            DebugConsole.NewMessage("DDABREACH " + args[2]);
            return;
        }
        if (args.Length is 1 or 2 && args[0] == "combat" && Authority && GameMain.GameSession != null)
        {
            EnsureSession();
            if (args.Length == 2)
            {
                if (args[1] is not ("registered" or "private" or "auto")) { DebugConsole.NewMessage(Usage); return; }
                bool? enable = args[1] == "auto" ? null : args[1] == "registered";
                if (combatOverride != enable)
                {
                    foreach (var controller in guards.Values) controller.ReleaseCombat();
                    combatOverride = enable;
                }
            }
            string mode = combatOverride switch { true => "registered", false => "private", null when MissionCombat => "auto", _ => "private (auto)" };
            DebugConsole.NewMessage("DDACOMBAT " + mode);
            return;
        }
#if SERVER
        if (GameMain.Server is { ConnectedClients.Count: 0 } && GameMain.GameSession?.GameMode?.Preset == GameModePreset.Sandbox)
        {
            if (args is ["stage","actions",var tag,var arm] && stagedBots.TryGetValue(GameMain.GameSession,out var party))
            {
                PatrolBridge.Start(tag,party.Where(c=>(int)c.TeamID==0).OrderBy(c=>c.ID).ToArray());
                PatrolBridge.Arm(arm,party.ToArray());
                DebugConsole.NewMessage("DDAACTIONS "+tag);
                return;
            }
            if (args is ["stage","actionend"])
            {
                PatrolBridge.Stop(false);
                DebugConsole.NewMessage("DDAACTIONS ended");
                return;
            }
            if (args is ["stage","begin"] && !stagedBots.TryGetValue(GameMain.GameSession,out _))
            {
                stagedBots.Add(GameMain.GameSession, new List<Character>());
                DebugConsole.NewMessage("DDASTAGE begun");
                return;
            }
            if (args is ["stage","status"] && stagedBots.TryGetValue(GameMain.GameSession,out var stageCast))
            {
                foreach (var c in stageCast)
                {
                    var stagedSupply = Supply(c);
                    DebugConsole.NewMessage($"DDASTAGED id={c.ID} team={(int)c.TeamID} live={!c.Removed && !c.IsIncapacitated} held={heldForSetup.TryGetValue(c,out _)} body={c.Enabled} job={c.Info?.Job?.Prefab.Identifier} npc={c.HumanPrefab?.Identifier.Value ?? "none"} kit={(crewEntrants.TryGetValue(c,out var gear) ? gear.Template.Value : c.HumanPrefab?.Identifier.Value)} mags={stagedSupply.magazines} rounds={stagedSupply.rounds} inGun={stagedSupply.loadedInGun}");
                }
                return;
            }
            if (args is ["stage","release",var expectedCount] && int.TryParse(expectedCount,out int expectedStaged) &&
                stagedBots.TryGetValue(GameMain.GameSession,out var releaseCast) && expectedStaged > 0 && releaseCast.Count == expectedStaged &&
                releaseCast.All(c=>!c.Removed && !c.IsIncapacitated && c.IsBot && heldForSetup.TryGetValue(c,out _) && Supply(c).loadedInGun>0))
            {
                foreach (var c in releaseCast) heldForSetup.Remove(c);
                stagedBots.Remove(GameMain.GameSession);
                DebugConsole.NewMessage($"DDASTAGE released {expectedStaged}");
                return;
            }
            if (args is ["spararena", var entrantCode, "home" or "away" or "active" or "awayactive"] &&
                ushort.TryParse(entrantCode,out ushort entrantNumber) && Entity.FindEntityByID(entrantNumber) is Character sparBot &&
                sparBot.IsBot && SparringEntrant(sparBot) && sparBot.TeamID == CharacterTeamType.Team1 &&
                sparBot.Submarine != null && sparBot.Submarine == Submarine.MainSub)
            {
                sparShots.GetOrCreateValue(sparBot).Count = 0;
                var original = sparBot.Submarine.TeamID;
                if (args[2] is "away" or "awayactive") sparBot.Submarine.TeamID = CharacterTeamType.Team2;
                if (args[2] is "active" or "awayactive") sparBot.ForceOffensiveCombatBehavior = true;
                DebugConsole.NewMessage($"DDASPAR bot={sparBot.ID} prior={original} ship={sparBot.Submarine.TeamID} offensive={sparBot.ForceOffensiveCombatBehavior}");
                return;
            }
            if (args is ["spardummy", var dummyCode] && ushort.TryParse(dummyCode,out ushort dummyNumber) &&
                Entity.FindEntityByID(dummyNumber) is Character sparDummy && sparDummy.IsBot &&
                sparDummy.TeamID == CharacterTeamType.None && sparDummy.HumanPrefab?.Identifier == "deep_grizzlies_political_commissar")
            {
                heldForSetup.GetOrCreateValue(sparDummy);
                DebugConsole.NewMessage($"DDASPARDUMMY id={sparDummy.ID}");
                return;
            }
            if (args is ["spargear",var targetId,"standard" or "bare"] && ushort.TryParse(targetId,out ushort gearId) &&
                Entity.FindEntityByID(gearId) is Character gearTarget && heldForSetup.TryGetValue(gearTarget,out _) &&
                gearTarget.HumanPrefab?.Identifier == "deep_grizzlies_political_commissar")
            {
                var worn = new[] { InvSlotType.Head, InvSlotType.OuterClothes, InvSlotType.InnerClothes }
                    .Select(slot => gearTarget.Inventory.GetItemInLimbSlot(slot)).Where(i=>i != null).Distinct().ToArray();
                if (args[2] == "bare") foreach (var item in worn) item.Drop(gearTarget);
                DebugConsole.NewMessage($"DDASPARGEAR {args[2]} items={string.Join(",",worn.Select(i=>i.Prefab.Identifier.Value))}");
                return;
            }
            if (args is ["sparread", var readerCode, var partnerCode] &&
                ushort.TryParse(readerCode,out ushort readerNumber) && Entity.FindEntityByID(readerNumber) is Character readerBot &&
                SparringEntrant(readerBot) && readerBot.AIController is HumanAIController readerBrain &&
                ushort.TryParse(partnerCode,out ushort partnerNumber) && Entity.FindEntityByID(partnerNumber) is Character sparPartner)
            {
                var combat = readerBrain.ObjectiveManager.GetObjective<AIObjectiveCombat>();
                var objective = readerBrain.ObjectiveManager.CurrentObjective;
                var (magazines,rounds,inGun) = Supply(readerBot);
                var hits = impactReadouts.TryGetValue(sparPartner,out var meter) ? meter.Hits.GetValueOrDefault(readerBot.ID) : default;
                int attributedEffects = sparPartner.CharacterHealth.GetAllAfflictions().Count(a => a.Source == readerBot && a.Strength > 0);
                var offset = sparPartner.WorldPosition - readerBot.WorldPosition;
                var head = readerBot.AnimController.GetLimb(LimbType.Head);
                bool forward = head != null && MathHelper.ToDegrees(VectorExtensions.Angle(offset,VectorExtensions.Forward(head.body.TransformedRotation))) <= 70;
                DebugConsole.NewMessage(FormattableString.Invariant(
                    $"DDASPARREAD bot={readerBot.ID} other={sparPartner.ID} ship={readerBot.Submarine?.TeamID} home={readerBot.Submarine != null && readerBot.IsOnFriendlyTeam(readerBot.Submarine.TeamID)} contacts={hits.events} directDamage={hits.damage:F3} effects={attributedEffects} vitalityLoss={EntrantVitalityLoss(sparPartner):F3} effectTypes={string.Join(",",sparPartner.CharacterHealth.GetAllAfflictions().Where(a=>a.Source==readerBot && a.Strength>0).Select(a=>a.Prefab.Identifier.Value).Distinct().OrderBy(x=>x))} distance={offset.Length():F0} friendly={readerBrain.IsFriendly(sparPartner)} forward={forward} sight={readerBot.CanSeeTarget(sparPartner)} active={objective?.GetType().Name} mode={combat?.Mode.ToString() ?? "none"} enemy={combat?.Enemy?.ID ?? 0} magazines={magazines} rounds={rounds} inGun={inGun} shots={sparShots.GetOrCreateValue(readerBot).Count} weapon={combat?.Weapon?.Prefab.Identifier.Value ?? "none"} held={string.Join(",",readerBot.HeldItems.Select(i=>i.Prefab.Identifier.Value))} vitality={sparPartner.Vitality:F2} last={sparPartner.LastAttacker?.ID ?? 0} botAlive={!readerBot.IsDead && !readerBot.IsIncapacitated} otherAlive={!sparPartner.IsDead && !sparPartner.IsIncapacitated}"));
                return;
            }
            if (args is ["rolemix", var mixId, var mixLevel] &&
                ushort.TryParse(mixId, out ushort mixNumber) && Entity.FindEntityByID(mixNumber) is Character mixActor &&
                int.TryParse(mixLevel, out int level) && level >= 0 && level <= 2 &&
                Get(mixActor) is { Duty: not null, Station: { } mixStation } && mixStation.Role != StationRole.Ordinary)
            {
                mixStation.ConfigurePatrol(level);
                DebugConsole.NewMessage($"DDAROLEMIX {mixActor.ID} {mixStation.Role} {mixStation.PatrolStatus}");
                return;
            }
            if (args is ["course", var walkerId, var destinationId] &&
                ushort.TryParse(walkerId, out ushort walkerNumber) && Entity.FindEntityByID(walkerNumber) is Character courseWalker &&
                courseWalker.IsBot && courseWalker.TeamID == CharacterTeamType.Team1 && SparringEntrant(courseWalker) &&
                courseWalker.AIController is HumanAIController walkerAI &&
                ushort.TryParse(destinationId, out ushort courseNumber) && Entity.FindEntityByID(courseNumber) is Hull course &&
                courseWalker.CurrentHull is { } startingHull && startingHull != course && startingHull.Submarine == course.Submarine)
            {
                var manager = walkerAI.ObjectiveManager;
                manager.AddObjective(new AIObjectiveGoTo(course, courseWalker, manager) { OverridePriority = 15f });
                DebugConsole.NewMessage($"DDACOURSE {courseWalker.ID} {startingHull.ID} {course.ID} 15");
                return;
            }
        }
        if (args is ["handoffprobe", var senderId, var areaId] &&
            GameMain.Server is { ConnectedClients.Count: 0 } && GameMain.GameSession?.GameMode?.Preset == GameModePreset.Sandbox &&
            ushort.TryParse(senderId,out ushort emitterId) && Entity.FindEntityByID(emitterId) is Character emitter &&
            Get(emitter) is { Duty: not null, Visible: null } probeGuard &&
            ushort.TryParse(areaId,out ushort reportedId) && Entity.FindEntityByID(reportedId) is Hull reported &&
            emitter.CurrentHull?.Submarine == reported.Submarine)
        {
            // A controlled coarse observation for the empty-server exercise, using the normal reporting path.
            var observed = GuardPlace.At(reported.Submarine,reported.WorldPosition);
            probeGuard.Hear(CueKind.Report, observed);
            Report(emitter, observed);
            DebugConsole.NewMessage("DDAHANDOFF probe");
            return;
        }
        // Paired dedicated trials spawn every participant in place with a specified stock item set
        // before the first update. A random lobby spawn can leak a sighting before the trial starts.
        if (args is ["fixture", "hunter" or "entrant" or "raider" or "crew" or "crewkit" or "resident" or "ordinary" or "requiredleader" or "requiredordinary", var kit, var hullId, var dx] &&
            GameMain.Server is { } server && !server.ConnectedClients.Any() && GameMain.GameSession != null &&
            ushort.TryParse(hullId,out ushort fixtureId) && Entity.FindEntityByID(fixtureId) is Hull room &&
            int.TryParse(kit,out int set) && int.TryParse(dx,out int spawnOffset) && Math.Abs((long)spawnOffset) < room.Rect.Width/2)
        {
            bool mirror = args[1] == "crewkit";
            bool crew = mirror || args[1] == "crew";
            bool raider = crew || args[1] == "raider";
            if (raider && (GameMain.GameSession?.GameMode?.Preset != GameModePreset.Sandbox || room.Submarine == null ||
                room.Submarine != Submarine.MainSub)) return;
            bool defender = !raider && args[1] != "entrant";
            const string rosterMission = "deep_destory_grizzlies_base_hard";
            HumanPrefab? RequiredNpc(string template)
            {
                if (GameMain.GameSession?.GameMode?.Preset != GameModePreset.Sandbox) return null;
                var mission = MissionPrefab.Prefabs.FirstOrDefault(p => p.Identifier == rosterMission);
                var entry = mission?.ConfigElement.GetChildElement("Characters")?.GetChildElements("Character").FirstOrDefault(
                    e => e.GetAttributeIdentifier("identifier", Identifier.Empty) == template && e.GetAttributeBool("requirekill", false));
                return entry == null ? null : NPCSet.Get(entry.GetAttributeIdentifier("from", Identifier.Empty), template.ToIdentifier());
            }
            var fixturePrefab = args[1] switch
            {
                "hunter" when GameMain.GameSession?.GameMode?.Preset == GameModePreset.Sandbox => NPCSet.Get("deep_ghost_elite".ToIdentifier(),"deep_ghost_hunter_elite".ToIdentifier()),
                "crewkit" => RequiredNpc(set % 2 == 0 ? "deep_grizzlies_political_commissar" : "deep_grizzlies_leader_elite"),
                "requiredleader" => RequiredNpc("deep_grizzlies_leader_elite"),
                "requiredordinary" => RequiredNpc("deep_grizzlies_political_commissar"),
                "resident" => NPCSet.Get("deep_grizzlies_elite".ToIdentifier(),"deep_grizzlies_political_commissar_elite".ToIdentifier()),
                "ordinary" => NPCSet.Get("deep_grizzlies".ToIdentifier(),"deep_grizzlies_political_commissar".ToIdentifier()),
                _ => NPCSet.Get("deep_pirate".ToIdentifier(),"deep_pirate_soldier".ToIdentifier())
            };
            if (mirror)
            {
                if ((uint)set > 4) return;
                set = 0;
            }
            if (fixturePrefab == null || (uint)set >= fixturePrefab.ItemSets.Count) return;
            var position = room.WorldPosition + new Vector2(spawnOffset, 72 - room.Rect.Height / 2);
            var node = WayPoint.WayPointList.Where(w => w.CurrentHull == room && w.SpawnType == SpawnType.Path && !w.IsDisabled)
                .OrderBy(w => w.Ladders != null || w.ConnectedGap != null)
                .ThenBy(w => Vector2.DistanceSquared(position,w.WorldPosition)).FirstOrDefault();
            if (node == null) return;
            position = node.WorldPosition + new Vector2(Math.Clamp(position.X-node.WorldPosition.X,-22,22),10);
            var info = crew
                ? new CharacterInfo(CharacterPrefab.HumanSpeciesName, jobOrJobPrefab:JobPrefab.Get("securityofficer".ToIdentifier()))
                : fixturePrefab.CreateCharacterInfo();
            Entity.Spawner.AddCharacterToSpawnQueue(CharacterPrefab.HumanSpeciesName,position,info,onSpawn: actor =>
            {
                if (crew) crewEntrants.Add(actor,new CrewEquipment(fixturePrefab.Identifier));
                else actor.HumanPrefab = fixturePrefab;
                // Complete NPC equipment initialization before assigning the simulated entrant to the crew.
                actor.TeamID = defender || raider ? CharacterTeamType.None : CharacterTeamType.Team1;
                foreach (var item in fixturePrefab.ItemSets[set].element.GetChildElements("item"))
                {
                    // The physical kit is shared. NPC-only talents are not crew equipment.
                    if (crew && item.GetAttributeIdentifier("identifier",Identifier.Empty).Value is
                        "deep_pirate_talent_common" or "deep_talent_grizzlies_political_commissar" or "deep_talent_grizzlies_leader_elite") continue;
                    for (int i = 0; i < item.GetAttributeInt("amount",1); i++)
                        HumanPrefab.InitializeItem(actor,item,room.Submarine,fixturePrefab);
                }
                if (raider) actor.TeamID = CharacterTeamType.Team1;
                if (!crew) fixturePrefab.InitializeCharacter(actor);
                actor.LoadTalents();
                if (actor.AIController is { Enabled: true } stageAI && stagedBots.TryGetValue(GameMain.GameSession,out var pendingCast))
                {
                    pendingCast.Add(actor);
                    heldForSetup.Add(actor,new object());
                    impactReadouts.Add(actor,new ImpactReadout());
                }
                GameMain.NetworkMember.CreateEntityEvent(actor,new Character.UpdateTalentsEventData());
            });
            DebugConsole.NewMessage(args[1] is "requiredleader" or "requiredordinary" ? $"DDAFIXTURE queued required={fixturePrefab.Identifier} mission={rosterMission}" : "DDAFIXTURE queued");
            return;
        }
        if (args is ["lobby"] && GameMain.Server != null)
        {
            var settings = GameMain.Server.ServerSettings;
            DebugConsole.NewMessage(FormattableString.Invariant($"DDALOBBY difficulty={settings.SelectedLevelDifficulty:R} types={string.Join(",", GameMain.NetLobbyScreen.MissionTypes)}"));
            return;
        }
#endif
        if (args is ["roster", var prefab, var team] && Authority && int.TryParse(team, out int teamId))
        {
            foreach (var person in Character.CharacterList)
                if (!person.Removed && (person.HumanPrefab?.Identifier.Value == prefab || prefab == "ddacrew" && crewEntrants.TryGetValue(person,out _)) && (int)person.TeamID == teamId)
                    DebugConsole.NewMessage($"DDACAST id={person.ID}");
            return;
        }
        if (args is ["optics",var observerId,var subjectId] && Authority &&
            ushort.TryParse(observerId,out ushort observer) && Entity.FindEntityByID(observer) is Character viewer &&
            ushort.TryParse(subjectId,out ushort subject) && Entity.FindEntityByID(subject) is Character examined && GameMain.GameSession != null)
        {
            var scope = GuardOptics.HeldScope(viewer, powered: true);
            float medicalRange = GuardSenses.ScannerRange(viewer);
            var readout = GuardOptics.ReadScanner(viewer,medicalRange);
            DebugConsole.NewMessage(FormattableString.Invariant($"DDAOPTICS medical={medicalRange:F0} scanned={readout?.ID ?? 0} bleeding={readout is { IsDead: false, Bleeding: > 0 }} scope={scope.Range:F0} scopeOnTarget={scope.Covers(viewer,examined.WorldPosition - viewer.WorldPosition)} beamRange={GuardOptics.FlashlightRangeAt(examined):F0} sight={GuardSenses.CanSee(viewer,examined)}"));
            return;
        }
        if (args.Length is >= 2 and <= 9 && args[0] == "raidstate" && Authority)
        {
            foreach (string input in args.Skip(1))
            {
                if (!ushort.TryParse(input, out ushort actorId) || Entity.FindEntityByID(actorId) is not Character actor)
                { DebugConsole.NewMessage($"DDARAID id={input} removed=True"); continue; }
                string effectReading = impactReadouts.TryGetValue(actor,out _)
                    ? FormattableString.Invariant($" entrantVitalityLoss={EntrantVitalityLoss(actor):F3}") : "";
                if (GameMain.GameSession?.GameMode?.Preset == GameModePreset.Sandbox &&
                    GameMain.Server is { ConnectedClients.Count: 0 } && guards.TryGetValue(actor, out var witness))
                    effectReading += witness.SurveyTrace();
                DebugConsole.NewMessage($"DDARAID id={actor.ID} removed={actor.Removed} dead={actor.IsDead} down={actor.IsIncapacitated} " +
                    $"captured={actor.LockHands && actor.Submarine == Submarine.MainSub} lastattacker={actor.LastAttacker?.ID ?? 0} hull={actor.CurrentHull?.ID ?? 0}{effectReading}");
            }
            return;
        }
        if (args.Length > 0 && args[0] is "duty" or "duties")
        {
            InspectDuty(args);
            return;
        }
        if (args.Length >= 2 && args[0] == "trial")
        {
            if (!Authority || !ushort.TryParse(args[1], out id) || Entity.FindEntityByID(id) is not Character c ||
                Get(c) is not { Policy.Tier: >= 8 } guard) { DebugConsole.NewMessage("Trial requires a live N8/N9 guard."); return; }
            if (args.Length == 2) { DebugConsole.NewMessage(guard.Trial?.Describe() ?? "DDAEXP1 off"); return; }
            if (args is [_, _, "off"]) { guard.Trial = null; DebugConsole.NewMessage("DDAEXP1 off"); return; }
            if (args.Length <= 4 && GuardTrial.Create(args[2], args.Length == 4 ? args[3] : null) is { } trial)
            {
                guard.Trial = trial;
                DebugConsole.NewMessage(trial.Describe());
                return;
            }
            DebugConsole.NewMessage(Usage);
            return;
        }
        if (args is ["steps", var source] && ushort.TryParse(source, out id) && Entity.FindEntityByID(id) is Character walker)
        {
            DebugConsole.NewMessage(GuardSenses.DescribeSteps(walker));
            return;
        }
        if (args is ["record"] && Authority && GameMain.GameSession != null)
        {
            EnsureSession();
            recordNext = true;
            DebugConsole.NewMessage("Recording the next DDA guard from spawn.");
            return;
        }
        if (args.Length >= 2 && args[0] == "samples" && ushort.TryParse(args[1], out id) && recording?.Id == id)
        {
            int offset = 0;
            if (args.Length == 2 || (args.Length == 3 && int.TryParse(args[2], out offset) && offset >= 0))
            {
                DebugConsole.NewMessage($"tier={recording.Tier} samples={recording.Samples.Count} limit={GuardRecording.Limit}");
                for (int i = offset; i < Math.Min((long)offset + 30, recording.Samples.Count); i++)
                {
                    DebugConsole.NewMessage(recording.Samples[i].ToCsv());
                }
                return;
            }
        }
        if (args.Length > 0 && !ushort.TryParse(args[0], out id)) { DebugConsole.NewMessage(Usage); return; }
        DebugConsole.NewMessage($"DDA guards={guards.Count}");
        foreach (var pair in guards)
        {
            if (id == 0 || id == pair.Key.ID) { DebugConsole.NewMessage(pair.Value.Describe()); }
        }
    }
}
