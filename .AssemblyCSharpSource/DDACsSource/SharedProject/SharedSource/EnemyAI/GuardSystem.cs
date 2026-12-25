using Barotrauma.Items.Components;

namespace DDA.EnemyAI;

internal static class GuardSystem
{
    private static readonly Dictionary<Character, GuardController> guards = new();
    private static readonly ConditionalWeakTable<Item, GearState> equipment = new();
    private sealed class GearState { internal bool NightVision, OpenMask, Scanner; }
    internal static bool HasNightVision(Item? item) => item != null && equipment.TryGetValue(item, out var s) && s.NightVision;
    internal static bool ScannerEnabled(Item item) => equipment.TryGetValue(item,out var state) && state.Scanner;
    internal static bool HasOpenMask(Item? item) => item != null && equipment.TryGetValue(item, out var s) && s.OpenMask;
    private static readonly ConditionalWeakTable<StatusEffect, object> observedEffects = new();
    private const string Usage = "ddaai [ID] | record | replay [on|off|status|save] | samples ID [offset] | steps ID | trial ID [off|rule|search|hold|return|net WEIGHTS] | duties | neural [on|off|status] | duty ID | combat [auto|registered|private] | breach ID on|off | optics observer subject | raidstate IDs";
    private static readonly DebugConsole.Command command = CreateCommand();
#if SERVER
    private static Barotrauma.Networking.Client? replyClient;
#endif
    private static DebugConsole.Command CreateCommand()
    {
        var cmd = new DebugConsole.Command("ddaai", Usage, Inspect, isCheat: false);
#if CLIENT
        cmd.RelayToServer = true;
#endif
#if SERVER
        cmd.OnClientRequestExecute = (client, _, args) =>
        {
            replyClient = client;
            try { Inspect(args); }
            finally { replyClient = null; }
        };
#endif
        return cmd;
    }

    private static void Reply(string message)
    {
        DebugConsole.NewMessage(message);
#if SERVER
        if (GameMain.Server is { } server)
        {
            if (replyClient != null)
            {
                server.SendConsoleMessage(message, replyClient);
            }
            else if (server.ConnectedClients.Count > 0)
            {
                foreach (var client in server.ConnectedClients)
                {
                    if (client.HasPermission(Barotrauma.Networking.ClientPermissions.ConsoleCommands))
                        server.SendConsoleMessage(message, client);
                }
            }
        }
#endif
    }
    private static DutyAction[]? missionTable;
    private static PatrolStyle missionPatrol;
    private static HandoffPolicy? missionHandoff;
    private static bool useRoundDefaults, stationMode, missionTimeBids;
    private static bool? combatOverride;
    private static bool MissionCombat => GameMain.GameSession?.Campaign != null || GameMain.GameSession?.GameMode?.Preset == GameModePreset.Mission;
    internal static bool RegisterCombat(GuardController guard) => combatOverride ??
        (MissionCombat && guard.Policy.Tier >= 6 && guard.Station?.MissionCombat == true);
    private static bool recordNext;
    private static GuardRecording? recording;
    private static GameSession? session;
    private static double nextPrune;
    internal struct NeuralCounters
    {
        internal long Inferences, SafetySkips, SameFrameSafetyYield, BlockedReplans, ReachedRoom, ReachedPoint;
        internal long CommandCalls, SpatialPicks;
        internal long OrdReports, OrdDelivered, CmdHold, CmdPush, CmdConverge, CmdOverwatch, GrenadeFlees, SidearmSwaps, CoverDucks;
        internal long SniperOverwatch, SuppressShots, AntiStacks, GrenadeStaggers, FlashBreaches, SyncBreaches, SelfHeals, Scavenges;
        internal long DoubleStackCrouches, DoorCloses, HitTurns, BuddyDownAlerts, SensoryEvades;
        internal long HazardSeals, BloodRushes, LastStands, Callouts;
        internal long CombatHoldFrames, CombatPushFrames, CombatStopFrames;
        internal long CombatDecisions, CombatFrags, CombatSmokes, CombatCovers, NeuralBreaches;
        internal GuardMovementIntent.Counts Intent;
        internal long SwitchDec, ReloadDec, MeleeDec, SwitchDone, ReloadDone, MeleeDone, ThrowDone;
        internal long SwitchAbort, MeleeAbort;
        internal long NativeSwaps, NativeReloads, NativeSwings;
    }
    internal static NeuralCounters Neural;
    private static readonly NeuralCounters[] teamCounters = new NeuralCounters[2];
    private static readonly bool[] teamNeural = [true, true];
    private static readonly GuardNeuralModel?[] teamHuntOverride = new GuardNeuralModel?[2];
    private static readonly GuardNeuralModel?[] teamSectorOverride = new GuardNeuralModel?[2];
    private static readonly GuardNeuralModel.CombatModel?[] teamCombatOverride = new GuardNeuralModel.CombatModel?[2];
    private static readonly string?[] teamHuntPath = new string?[2];
    private static readonly string?[] teamSectorPath = new string?[2];
    private static readonly string?[] teamSectorCmdPath = new string?[2];
    private static readonly string?[] teamG2Path = new string?[2];
    private static readonly GuardTacticsConfig?[] teamTacticsOverride = new GuardTacticsConfig?[2];
    internal static bool SparringMode { get; private set; }
    private static int TeamSlot(Character c) => c.TeamID == CharacterTeamType.Team1 ? 1 : 0;
    internal static ref NeuralCounters Counters(Character c) => ref teamCounters[TeamSlot(c)];
    internal static GuardTacticsConfig Tactics(Character c) => teamTacticsOverride[TeamSlot(c)] ?? GuardTacticsConfig.Default;
    internal static GuardNeuralModel.CombatModel? GetCombatModel(Character c) =>
        teamCombatOverride[TeamSlot(c)] ?? GuardNeuralModel.CombatInstance;
    internal static int TierOf(Character c) => guards.TryGetValue(c, out var g) ? g.Policy.Tier : Tier(c);
    internal static GuardTacticalRole RoleOf(Character c) =>
        guards.TryGetValue(c, out var g) ? g.TacticalRole : GuardCombatTactics.Role(c);
    internal static bool IsManagedTeam(Character c) => !c.IsOnPlayerTeam || (SparringMode && c.IsBot && c.TeamID == CharacterTeamType.Team1);
    internal static bool IsHostile(Character observer, Character target) =>
        SparringMode ? (observer.TeamID != target.TeamID && target.TeamID != CharacterTeamType.FriendlyNPC)
                     : (target.IsOnPlayerTeam && !observer.IsOnPlayerTeam);
    internal static bool NeuralEnabledFor(Character c) => NeuralEnabled && teamNeural[TeamSlot(c)];
    internal static GuardNeuralModel? GetModel(Character c, bool sector)
    {
        int slot = TeamSlot(c);
        return sector ? (teamSectorOverride[slot] ?? GuardNeuralModel.SectorInstance)
                      : (teamHuntOverride[slot] ?? GuardNeuralModel.Instance);
    }
    private static NeuralCounters SumCounters()
    {
        var a = teamCounters[0];
        var b = teamCounters[1];
        return new NeuralCounters
        {
            Inferences = a.Inferences + b.Inferences, SafetySkips = a.SafetySkips + b.SafetySkips,
            CommandCalls = a.CommandCalls + b.CommandCalls, SpatialPicks = a.SpatialPicks + b.SpatialPicks,
            SameFrameSafetyYield = a.SameFrameSafetyYield + b.SameFrameSafetyYield, BlockedReplans = a.BlockedReplans + b.BlockedReplans,
            ReachedRoom = a.ReachedRoom + b.ReachedRoom, ReachedPoint = a.ReachedPoint + b.ReachedPoint,
            OrdReports = a.OrdReports + b.OrdReports, OrdDelivered = a.OrdDelivered + b.OrdDelivered,
            CmdHold = a.CmdHold + b.CmdHold, CmdPush = a.CmdPush + b.CmdPush,
            CmdConverge = a.CmdConverge + b.CmdConverge, CmdOverwatch = a.CmdOverwatch + b.CmdOverwatch,
            GrenadeFlees = a.GrenadeFlees + b.GrenadeFlees, SidearmSwaps = a.SidearmSwaps + b.SidearmSwaps,
            CoverDucks = a.CoverDucks + b.CoverDucks, SniperOverwatch = a.SniperOverwatch + b.SniperOverwatch,
            SuppressShots = a.SuppressShots + b.SuppressShots, AntiStacks = a.AntiStacks + b.AntiStacks,
            GrenadeStaggers = a.GrenadeStaggers + b.GrenadeStaggers, FlashBreaches = a.FlashBreaches + b.FlashBreaches,
            SyncBreaches = a.SyncBreaches + b.SyncBreaches, SelfHeals = a.SelfHeals + b.SelfHeals,
            Scavenges = a.Scavenges + b.Scavenges, DoubleStackCrouches = a.DoubleStackCrouches + b.DoubleStackCrouches,
            DoorCloses = a.DoorCloses + b.DoorCloses, HitTurns = a.HitTurns + b.HitTurns,
            BuddyDownAlerts = a.BuddyDownAlerts + b.BuddyDownAlerts, SensoryEvades = a.SensoryEvades + b.SensoryEvades,
            HazardSeals = a.HazardSeals + b.HazardSeals, BloodRushes = a.BloodRushes + b.BloodRushes,
            LastStands = a.LastStands + b.LastStands, Callouts = a.Callouts + b.Callouts,
            CombatHoldFrames = a.CombatHoldFrames + b.CombatHoldFrames,
            CombatPushFrames = a.CombatPushFrames + b.CombatPushFrames,
            CombatStopFrames = a.CombatStopFrames + b.CombatStopFrames,
            CombatDecisions = a.CombatDecisions + b.CombatDecisions, CombatFrags = a.CombatFrags + b.CombatFrags,
            Intent = a.Intent + b.Intent,
            CombatSmokes = a.CombatSmokes + b.CombatSmokes, CombatCovers = a.CombatCovers + b.CombatCovers,
            NeuralBreaches = a.NeuralBreaches + b.NeuralBreaches,
            SwitchDec = a.SwitchDec + b.SwitchDec, ReloadDec = a.ReloadDec + b.ReloadDec, MeleeDec = a.MeleeDec + b.MeleeDec,
            SwitchDone = a.SwitchDone + b.SwitchDone, ReloadDone = a.ReloadDone + b.ReloadDone,
            MeleeDone = a.MeleeDone + b.MeleeDone, ThrowDone = a.ThrowDone + b.ThrowDone,
            SwitchAbort = a.SwitchAbort + b.SwitchAbort, MeleeAbort = a.MeleeAbort + b.MeleeAbort,
            NativeSwaps = a.NativeSwaps + b.NativeSwaps, NativeReloads = a.NativeReloads + b.NativeReloads,
            NativeSwings = a.NativeSwings + b.NativeSwings,
        };
    }
    private static readonly List<StationDuty> idleOrdinaryScratch = new();
    private static readonly List<Item> activeGrenades = new();
    private static (float X, float Y)[] grenadePositions = [];
    private static readonly HashSet<ushort> reportedDown = new();
    private static readonly Dictionary<Door, double> doorOpenedAt = new();
    private static readonly Dictionary<(CharacterTeamType, Hull), double> grenades = new(64);
    private static readonly Dictionary<(CharacterTeamType, Hull), double> smokes = new(64);
    private static readonly Dictionary<Hull, double> combatHeatAt = new(64);
    private static readonly Dictionary<(CharacterTeamType, Submarine), int> squadPeakAlive = new();
    private static readonly Dictionary<(CharacterTeamType, Submarine), (double Until, GuardPlace Target)> bloodRush = new();
    private static readonly Dictionary<(CharacterTeamType, Submarine), double> squadCalloutAt = new();
    private static readonly Dictionary<(CharacterTeamType, Submarine, GuardCombatTactics.CalloutKind), double> kindCalloutAt = new();
    private static readonly Dictionary<ushort, double> selfCalloutAt = new();
    private static double nextGrenadeScan;
    internal static bool NeuralEnabled { get; private set; } = true;
    internal static bool Authority => GameMain.NetworkMember is not { IsClient: true };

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
        missionTable = null;
        missionPatrol = PatrolStyle.Original;
        missionHandoff = null;
        useRoundDefaults = true;
        stationMode = false;
        missionTimeBids = false;
        combatOverride = null;
        foreach (var controller in guards.Values) Release(controller);
        guards.Clear();
        Neural = default;
        teamCounters[0] = default;
        teamCounters[1] = default;
        teamNeural[0] = teamNeural[1] = true;
        teamHuntOverride[0] = teamHuntOverride[1] = null;
        teamSectorOverride[0] = teamSectorOverride[1] = null;
        teamHuntPath[0] = teamHuntPath[1] = null;
        teamSectorPath[0] = teamSectorPath[1] = null;
        teamSectorCmdPath[0] = teamSectorCmdPath[1] = null;
        teamG2Path[0] = teamG2Path[1] = null;
        teamTacticsOverride[0] = teamTacticsOverride[1] = null;
        SparringMode = false;
        equipment.Clear();
        GuardReplayRecorder.ClearRound();
        GuardSenses.Clear();
        activeGrenades.Clear();
        reportedDown.Clear();
        doorOpenedAt.Clear();
        grenades.Clear();
        smokes.Clear();
        combatHeatAt.Clear();
        squadPeakAlive.Clear();
        bloodRush.Clear();
        squadCalloutAt.Clear();
        kindCalloutAt.Clear();
        selfCalloutAt.Clear();
        nextGrenadeScan = 0;
        session = null;
        nextPrune = 0;
        recordNext = false;
        recording = null;
    }
    private static void Release(GuardController controller)
    {
        controller.Duty?.ResetNeural();
        controller.Station?.Cancel("released");
        controller.ReleaseCombat();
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
                    Release(pair.Value);
                }
                else if (pair.Key.IsIncapacitated) pair.Value.CancelWeapon();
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
                        if (!hunter) role = ResolveStationRole(c);
                        controller.AssignStation(new(c,role,SpawnMission(c),timeBids:missionTimeBids && role == StationRole.Outpost));
                    }
                    if (role != StationRole.Ordinary || controller.Policy.Tier >= 6)
                    {
                        int sectorRadius = controller.AlertScope == GuardCombatPolicy.AlertScope.Reinforcement
                            ? GuardCombatPolicy.ReinforceAlertMaxHops : GuardCombatPolicy.OutpostAlertMaxHops;
                        controller.Duty = new(c, hunter, missionTable, controller.Policy.Tier >= 6 ? missionPatrol : PatrolStyle.Original,
                            role == StationRole.Ordinary ? null : (controller.Policy.Tier >= 6 ? missionHandoff : null),
                            sectorRadius: sectorRadius);
                    }
                    if (MissionCombat && controller.Policy.Tier >= 6) controller.EnableBreach(true);
                }
            }
            GuardSenses.PruneSmoke();
            nextPrune = GameMain.GameSession.RoundDuration + 1;
        }
        if (GuardReplayRecorder.Enabled) GuardReplayRecorder.Tick(GameMain.GameSession.RoundDuration);
        if (guards.Count > 0)
        {
            GuardSenses.SampleSteps();
            if (GameMain.GameSession.RoundDuration >= nextGrenadeScan)
                ScanActiveGrenades(GameMain.GameSession.RoundDuration);
        }
    }
    private static void EnsureSession()
    {
        if (ReferenceEquals(session, GameMain.GameSession)) { return; }
        Clear();
        session = GameMain.GameSession;
    }
    private static bool Eligible(Character c) => Authority && c.IsBot && IsManagedTeam(c) &&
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
            "deep_grizzlies" or "deep_grizzlies_elite" or "deep_pigcat_team" or "deep_pigcat_team2" => 9,
            _ => 0
        };
    }
    internal static bool HunterPrefab(Character c) => c.HumanPrefab.Identifier.Value.EndsWith("_hunter_elite", StringComparison.Ordinal) ||
        (c.HumanPrefab.NpcSetIdentifier == "deep_pigcat_team" && c.HumanPrefab.Identifier.Value.EndsWith("_hunter", StringComparison.Ordinal));

    internal static GuardCombatPolicy.AlertScope ResolveAlertScope(Character c)
    {
        if (HunterPrefab(c)) return GuardCombatPolicy.AlertScope.FullMap;
        if (GameMain.GameSession == null) return GuardCombatPolicy.AlertScope.Garrison;
        bool hasReinforceState = false;
        foreach (var m in GameMain.GameSession.Missions)
        {
            if (!m.Prefab.Identifier.Value.StartsWith("deep_destory_", StringComparison.Ordinal)) continue;
            if (m.characters.Contains(c)) return GuardCombatPolicy.AlertScope.Garrison;
            if (m.State >= 1) hasReinforceState = true;
        }
        return hasReinforceState ? GuardCombatPolicy.AlertScope.Reinforcement : GuardCombatPolicy.AlertScope.Garrison;
    }

    internal static GuardCombatPolicy.AlertScope ScopeOf(Character actor) =>
        guards.TryGetValue(actor, out var guard) ? guard.AlertScope : ResolveAlertScope(actor);

    internal static bool WithinAlertZone(Character listener, Vector2 targetWorld, Hull? targetHull, Hull? fallbackHull = null)
    {
        if (SparringMode) return true;
        return WithinAlertZoneCore(listener.CurrentHull, listener.WorldPosition, ScopeOf(listener), targetWorld, targetHull, fallbackHull);
    }

    internal static bool WithinAlertZone(Character listener, GuardController guard, Vector2 targetWorld, Hull? targetHull, Hull? fallbackHull = null)
    {
        if (SparringMode) return true;
        return WithinAlertZoneCore(listener.CurrentHull, listener.WorldPosition, guard.AlertScope, targetWorld, targetHull, fallbackHull);
    }

    internal static bool WithinPostAlertZone(Character actor, Hull? postHull, Vector2 postWorld, Vector2 targetWorld, Hull? targetHull)
    {
        if (SparringMode) return true;
        return WithinAlertZoneCore(postHull ?? actor.CurrentHull, postWorld, ScopeOf(actor), targetWorld, targetHull, null);
    }

    private static bool WithinAlertZoneCore(Hull? originHull, Vector2 originWorld, GuardCombatPolicy.AlertScope scope,
        Vector2 targetWorld, Hull? targetHull, Hull? fallbackHull)
    {
        if (scope == GuardCombatPolicy.AlertScope.FullMap) return true;
        float distSq = Vector2.DistanceSquared(originWorld, targetWorld);
        Hull? anchor = originHull != null && targetHull != null && targetHull.Submarine == originHull.Submarine
            ? targetHull
            : (originHull != null && fallbackHull != null && fallbackHull.Submarine == originHull.Submarine ? fallbackHull : null);
        int hops = originHull != null && anchor != null ? HunterPatrol.Hops(originHull, anchor) : -1;
        return GuardCombatPolicy.WithinAlertZone(sparring: false, scope, hops, distSq);
    }
    private static bool? MissionDuty(Character c) => HunterPrefab(c) ? true :
        Tier(c) >= 6 && GuardCombatPolicy.NeuralCombatMission(SpawnMission(c)) ? false : null;
    // Low-tier pirates have no StationDuty. They still receive the mission's intruder objective.
    internal static bool IsOutpostGuard(Character c) => !HunterPrefab(c) &&
        SpawnMission(c)?.StartsWith("deep_destory_", StringComparison.Ordinal) == true;
    private static bool OrdinaryGarrison(Character c) => GuardCombatPolicy.OrdinaryGarrison(c.HumanPrefab.Identifier.Value);
    private static bool HasLiveCommander(Character actor)
    {
        var sub = actor.CurrentHull?.Submarine;
        if (sub == null) return false;
        foreach (var (peer, guard) in guards)
            if (peer != actor && !peer.Removed && !peer.IsDead && peer.TeamID == actor.TeamID &&
                peer.CurrentHull?.Submarine == sub && guard.Station is { Role: StationRole.Outpost })
                return true;
        return false;
    }
    private static StationRole ResolveStationRole(Character c)
    {
        string id = c.HumanPrefab.Identifier.Value;
        if (GuardCombatPolicy.IsSquadLeader(id)) return StationRole.Outpost;
        if (HasLiveCommander(c)) return StationRole.Ordinary;
        bool isPigcat = c.HumanPrefab.NpcSetIdentifier.Value.StartsWith("deep_pigcat_team", StringComparison.Ordinal);
        return (!OrdinaryGarrison(c) || isPigcat) ? StationRole.Outpost : StationRole.Ordinary;
    }

    private static string? SpawnMission(Character c) =>
        GameMain.GameSession?.Missions.FirstOrDefault(m => m.characters.Contains(c))?.Prefab.Identifier.Value ??
        GameMain.GameSession?.Missions.FirstOrDefault(m => GuardCombatPolicy.NeuralCombatMission(m.Prefab.Identifier.Value))?.Prefab.Identifier.Value;
    private static GuardController? Get(Character c)
    {
        if (!Eligible(c) || c.Removed || c.IsDead || c.AIController is not HumanAIController ai || GameMain.GameSession == null)
        {
            if (guards.Remove(c,out var previous)) Release(previous);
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
        if (kind == CueKind.Gunshot && hull != null && GameMain.GameSession != null)
        {
            MarkCombatHeat(hull, GameMain.GameSession.RoundDuration);
            GuardReplayRecorder.RecordPlayerAction(source, hull, "gunshot");
        }
        foreach (var (listener, guard) in guards)
        {
            if (listener == source || listener.Removed || !listener.IsBot || listener.IsIncapacitated || !IsManagedTeam(listener)) { continue; }
            // Friendly/same-squad footsteps behind closed doors or on adjacent decks must never trigger enemy alarms.
            if (source != null && kind == CueKind.Footstep && !IsHostile(listener, source)) { continue; }
            // Blind suppressive fire and breaching by our own squad must not feed another
            // gunshot -> radio -> suppression cycle. Keep audible combat with a live contact.
            if (source != null && SameSquad(listener, source) &&
                (kind == CueKind.Gunshot && guards.TryGetValue(source, out var shooter) && shooter.Visible == null ||
                 GuardSenses.CanSee(listener, source))) { continue; }
            if (!WithinAlertZone(listener, guard, position, hull, source?.CurrentHull)) { continue; }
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
        Hull? clueHull = clue.Sub != null ? Hull.FindHull(clue.World, clue.Sub == from.Submarine ? from.CurrentHull : null) : null;
        bool delivered = false;
        foreach (var (c, guard) in guards)
        {
            if (c == from || c.Removed || c.IsIncapacitated || guard.Policy.Tier < 6 || !SameSquad(from, c)) { continue; }
            if (!WithinAlertZone(c, guard, clue.World, clueHull, from.CurrentHull)) { continue; }
            var receiver = Radio(c);
            if (receiver != null && receiver.CanReceive(sender))
            {
                // Report the observed compartment, without an entity handle or a fresh target position.
                var cell = new Vector2(MathF.Round(clue.Local.X / 200) * 200, MathF.Round(clue.Local.Y / 200) * 200);
                var reported = new GuardPlace(clue.Sub, cell);
                bool visual = origin?.Visible is { } seen && GuardSenses.CanSee(from,seen);
                guard.Hear(CueKind.Report, reported,visual);
                if (visual) guard.Breach?.Heat.Report(reported,guard.Clock);
                if (guard.Station?.Role == StationRole.Outpost) delivered = true;
            }
        }
        if (delivered && origin?.Station?.Role == StationRole.Ordinary) Counters(from).OrdDelivered++;
    }
    internal static WifiComponent? Radio(Character c) => ChatMessage.CanUseRadio(c, out var radio) &&
        radio.Item.Condition > 0 ? radio : null;
    internal static bool AccountForSquadStep(StationDuty listener, GuardPlace heard)
    {
        foreach (var guard in guards.Values)
            if (guard.Station?.CanConfirmStep(listener,heard) == true) return true;
        return false;
    }
    internal static void MarkCombatHeat(Hull? room, double now)
    {
        if (room != null && !room.Removed) combatHeatAt[room] = now;
    }

    internal static double CombatHeat(Hull room, double now) =>
        combatHeatAt.TryGetValue(room, out double at) ? Math.Clamp(1 - (now - at) / 8d, 0, 1) : 0;

    internal static void QueryOrdinarySquad(StationDuty caller, HunterPatrol.Map map, int sectorHome, int targetIdx,
        double now, out int idleCount, out int bestGoalHops, out int bestHomeHops, out bool anyAlert,
        out bool hasSniper, out double squadLowAmmo)
    {
        idleCount = 0;
        bestGoalHops = 99;
        bestHomeHops = 99;
        anyAlert = false;
        hasSniper = false;
        double minReadiness = Math.Min(GuardCombatTactics.AmmoRatio(caller.Actor),
            caller.Actor.CharacterHealth != null && caller.Actor.MaxVitality > 0
                ? Math.Clamp(caller.Actor.Vitality / caller.Actor.MaxVitality, 0, 1) : 1);
        Hull? callerHull = caller.Actor.CurrentHull;
        Vector2 callerPos = caller.Actor.WorldPosition;
        foreach (var (c, guard) in guards)
        {
            if (guard.Station is not { Role: StationRole.Ordinary } peer || c == caller.Actor || c.Removed ||
                c.IsIncapacitated || c.CurrentHull is not { } hull || !peer.LinkedTo(caller) ||
                !WithinAlertZone(c, guard, callerPos, callerHull, null)) continue;
            // A linked guard who is busy fighting still contributes to squad readiness.
            minReadiness = Math.Min(minReadiness, Math.Min(GuardCombatTactics.AmmoRatio(c),
                c.CharacterHealth != null && c.MaxVitality > 0 ? Math.Clamp(c.Vitality / c.MaxVitality, 0, 1) : 1));
            if (now - peer.LastAlertAt < 4) anyAlert = true;
            if (!peer.IsIdleOrdinary || guard.Visible != null || guard.Trial != null) continue;
            idleCount++;
            if (guard.IsSniper) hasSniper = true;
            if (!map.Index.TryGetValue(hull, out int roomIdx)) continue;
            int dg = roomIdx == targetIdx ? 0 : (map.Distance[roomIdx, targetIdx] > 0 ? map.Distance[roomIdx, targetIdx] : 99);
            int dh = roomIdx == sectorHome ? 0 : (map.Distance[roomIdx, sectorHome] > 0 ? map.Distance[roomIdx, sectorHome] : 99);
            if (dg < bestGoalHops) bestGoalHops = dg;
            if (dh < bestHomeHops) bestHomeHops = dh;
        }
        squadLowAmmo = Math.Clamp(1 - minReadiness, 0, 1);
    }

    internal static List<StationDuty> CollectIdleOrdinaries(StationDuty caller)
    {
        idleOrdinaryScratch.Clear();
        Hull? callerHull = caller.Actor.CurrentHull;
        Vector2 callerPos = caller.Actor.WorldPosition;
        foreach (var (c, guard) in guards)
        {
            if (guard.Station is { IsIdleOrdinary: true } peer && c != caller.Actor &&
                guard.Visible == null && !guard.FleeingGrenade && guard.Trial == null && peer.LinkedTo(caller) &&
                WithinAlertZone(c, guard, callerPos, callerHull, null))
                idleOrdinaryScratch.Add(peer);
        }
        return idleOrdinaryScratch;
    }

    internal static StationDuty? FindStationPartner(StationDuty caller, Hull room, bool quiet = false)
    {
        StationDuty? best = null;
        float lowest = float.MaxValue;
        foreach (var (c,guard) in guards)
        {
            if (guard.Station is not { } peer || guard.Visible != null || guard.Trial != null ||
                !peer.CanAnswer(caller,room,quiet) ||
                !WithinAlertZone(c, guard, room.WorldPosition, room, caller.Actor.CurrentHull)) continue;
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
                guard.Visible != null || !SameSquad(from,c) || c.CurrentHull?.Submarine != room.Submarine ||
                !WithinAlertZone(c, guard, room.WorldPosition, room, from.CurrentHull)) continue;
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
    internal static bool IsGuardEngaging(Character c) =>
        guards.TryGetValue(c, out var g) && g.Visible != null && g.Action is GuardAction.Aim or GuardAction.Engage;

    internal static bool BreachingTo(Character c, Hull goal) =>
        guards.TryGetValue(c, out var g) && g.Breach?.BreachingTo(goal,g.Clock) == true;

    internal static bool IsSniper(Character c) => guards.TryGetValue(c, out var g) && g.IsSniper;
    internal static bool IsHeavy(Character c) => guards.TryGetValue(c, out var g) && g.IsHeavy;

    internal static int CountLocalPlayers(Submarine? sub, Vector2 anchorWorld, Character? focusTarget = null)
    {
        int localCount = 0, aliveHumans = 0;
        foreach (var c in Character.CharacterList)
        {
            if (!c.IsOnPlayerTeam || c.Removed || c.IsDead || c.IsIncapacitated) continue;
            if (!c.IsBot) aliveHumans++;
            if (c.Submarine == sub && Vector2.DistanceSquared(c.WorldPosition, anchorWorld) <= 1600f * 1600f) localCount++;
        }
        return GuardCombatPolicy.EffectiveLocalPlayers(localCount, GameMain.NetworkMember is { IsServer: true }, aliveHumans);
    }

    private static bool ExemptFromFireCap(Character actor, GuardController controller, Character target, out float distSq)
    {
        distSq = Vector2.DistanceSquared(actor.WorldPosition, target.WorldPosition);
        return distSq < 140f * 140f ||
            GuardCombatPolicy.IsLongRangeSniperAmbush(controller.IsSniper, actor.CurrentHull == target.CurrentHull, distSq);
    }

    internal static bool HasDirectFireSlot(Character guard, Character target, Item? weapon)
    {
        if (SparringMode || !guards.TryGetValue(guard, out var self)) return true;
        if (self.PressureExempt || weapon?.GetComponent<MeleeWeapon>() != null || GuardCombatTactics.IsSmokeGrenade(weapon) ||
            ExemptFromFireCap(guard, self, target, out float selfDistSq))
        {
            self.ResetStaggeredBurst();
            return true;
        }
        if (!self.ReadyForDirectFire)
        {
            self.ResetStaggeredBurst();
            return false;
        }
        double now = GameMain.GameSession.RoundDuration;
        int cap = GuardCombatPolicy.DirectFireCap(false, self.LocalPlayers);
        float priority = GuardCombatPolicy.FireSlotPriorityDist(MathF.Sqrt(selfDistSq), self.HeldDirectFireSlot(now));
        int higherPriority = 0;
        foreach (var (peer, pg) in guards)
        {
            if (peer == guard || pg.PressureExempt || pg.Visible != target || peer.Submarine != guard.Submarine ||
                peer.Removed || peer.IsDead || peer.IsIncapacitated || !SameSquad(guard, peer) ||
                ExemptFromFireCap(peer, pg, target, out float distSq) || !pg.ReadyForDirectFire) continue;
            float other = GuardCombatPolicy.FireSlotPriorityDist(MathF.Sqrt(distSq), pg.HeldDirectFireSlot(now));
            if ((other < priority || other == priority && peer.ID < guard.ID) && ++higherPriority >= cap)
                return self.AllowStaggeredBurst(now);
        }
        self.MarkDirectFireSlot(now);
        return true;
    }

    internal static bool IsSniperWatchingRoom(Character guard, Hull room)
    {
        foreach (var (peer, g) in guards)
        {
            if (peer == guard || !g.IsSniper || peer.Removed || peer.IsDead || peer.IsIncapacitated ||
                !SameSquad(guard, peer) || peer.Submarine != guard.Submarine) continue;
            if (g.Station?.Overwatch == room || g.Visible?.CurrentHull == room ||
                (g.Perch != null && g.Perch == guard.CurrentHull))
                return true;
        }
        return false;
    }

    internal static void TryCallout(Character guard, GuardCombatTactics.CalloutKind kind)
    {
        if (!Authority || guard.Submarine is not { } sub || GameMain.GameSession == null) return;
        double now = GameMain.GameSession.RoundDuration;
        var sqKey = (guard.TeamID, sub);
        var kindKey = (guard.TeamID, sub, kind);
        double sqLast = squadCalloutAt.TryGetValue(sqKey, out double sl) ? sl : double.NegativeInfinity;
        double selfLast = selfCalloutAt.TryGetValue(guard.ID, out double fl) ? fl : double.NegativeInfinity;
        double kLast = kindCalloutAt.TryGetValue(kindKey, out double kl) ? kl : double.NegativeInfinity;
        if (!GuardCombatPolicy.CalloutAllowed(now, sqLast, selfLast, kLast)) return;
        squadCalloutAt[sqKey] = now;
        selfCalloutAt[guard.ID] = now;
        kindCalloutAt[kindKey] = now;
        Counters(guard).Callouts++;
        GuardCombatTactics.SpeakCallout(guard, kind);
    }

    internal static void MarkBloodRush(Character guard, GuardPlace target)
    {
        if (!Authority || guard.Submarine is not { } sub || GameMain.GameSession == null) return;
        double now = GameMain.GameSession.RoundDuration;
        var key = (guard.TeamID, sub);
        bool fresh = !bloodRush.TryGetValue(key, out var prev) || now >= prev.Until - 2.0;
        bloodRush[key] = (now + 6.5, target);
        if (fresh)
        {
            Counters(guard).BloodRushes++;
            TryCallout(guard, GuardCombatTactics.CalloutKind.BloodRush);
        }
    }

    internal static bool IsBloodRushActive(Character guard) =>
        guard.Submarine is { } sub && GameMain.GameSession != null &&
        bloodRush.TryGetValue((guard.TeamID, sub), out var r) && GameMain.GameSession.RoundDuration < r.Until;

    internal static void QuerySquadTempo(Character guard, out int aliveCount, out int peakCount,
        out Character? nearestBuddy, out bool rushActive, out GuardPlace rushTarget)
    {
        aliveCount = 0;
        peakCount = 0;
        nearestBuddy = null;
        rushActive = false;
        rushTarget = default;
        if (guard.Submarine is not { } sub || GameMain.GameSession == null) return;
        float bestD2 = float.MaxValue;
        foreach (var (peer, _) in guards)
        {
            if (peer.Removed || peer.IsDead || peer.IsIncapacitated || peer.Submarine != sub || !SameSquad(guard, peer)) continue;
            aliveCount++;
            if (peer != guard)
            {
                float d2 = Vector2.DistanceSquared(guard.WorldPosition, peer.WorldPosition);
                if (d2 < bestD2) { bestD2 = d2; nearestBuddy = peer; }
            }
        }
        var key = (guard.TeamID, sub);
        peakCount = squadPeakAlive.TryGetValue(key, out int prevPeak) ? Math.Max(prevPeak, aliveCount) : aliveCount;
        squadPeakAlive[key] = peakCount;
        if (bloodRush.TryGetValue(key, out var r) && GameMain.GameSession.RoundDuration < r.Until)
        {
            if (!SparringMode && guards.TryGetValue(guard, out var self) && self.PressureExempt)
            {
                rushActive = true;
                rushTarget = r.Target;
                return;
            }
            // Keep the original three-rusher arena limit.
            Hull? rushHull = r.Target.Sub == sub ? Hull.FindHull(r.Target.World, guard.CurrentHull) : null;
            if (WithinAlertZone(guard, r.Target.World, rushHull, null))
            {
                float selfD2 = Vector2.DistanceSquared(guard.WorldPosition, r.Target.World);
                int closerRushers = 0;
                foreach (var (peer, pg) in guards)
                {
                    if (peer == guard || peer.Removed || peer.IsDead || peer.IsIncapacitated ||
                        peer.Submarine != sub || !SameSquad(guard, peer) || pg.IsSniper || (!SparringMode && pg.PressureExempt) ||
                        !WithinAlertZone(peer, pg, r.Target.World, rushHull, null)) continue;
                    float d2 = Vector2.DistanceSquared(peer.WorldPosition, r.Target.World);
                    if (d2 < selfD2 || (d2 == selfD2 && peer.ID < guard.ID)) closerRushers++;
                }
                int cap = SparringMode ? 3 : GuardCombatPolicy.BloodRushCap(CountLocalPlayers(sub, r.Target.World));
                if (closerRushers < cap)
                {
                    rushActive = true;
                    rushTarget = r.Target;
                }
            }
        }
    }

    private static bool IsPerimeterSniper(Character actor, GuardController controller, Hull hotspot)
    {
        if (!controller.IsSniper) return false;
        if (controller.Visible is { } target)
            return GuardCombatPolicy.IsLongRangeSniperAmbush(true, actor.CurrentHull == target.CurrentHull,
                Vector2.DistanceSquared(actor.WorldPosition, target.WorldPosition));
        return actor.CurrentHull != hotspot && (controller.Station?.WatchTarget == hotspot || controller.Perch != null ||
            GuardCombatPolicy.IsLongRangeSniperAmbush(true, false,
                Vector2.DistanceSquared(actor.WorldPosition, hotspot.WorldPosition)));
    }

    internal static bool IsHotspotSaturated(Character guard, Hull? hotspot, bool pursuing = false)
    {
        if (SparringMode || hotspot == null || guard.CurrentHull == hotspot || guard.Submarine is not { } sub ||
            hotspot.Submarine != sub) return false;
        if (guards.TryGetValue(guard, out var self) &&
            (self.PressureExempt || !pursuing && self.Visible != null || IsPerimeterSniper(guard, self, hotspot))) return false;
        float selfD2 = Vector2.DistanceSquared(guard.WorldPosition, hotspot.WorldPosition);
        int cap = GuardCombatPolicy.HotspotCap(CountLocalPlayers(sub, hotspot.WorldPosition));
        int squadAlive = 0, closerOrEngaging = 0;
        foreach (var (peer, pg) in guards)
        {
            if (peer.Removed || peer.IsDead || peer.IsIncapacitated || peer.Submarine != sub || !SameSquad(guard, peer)) continue;
            if (pg.PressureExempt || IsPerimeterSniper(peer, pg, hotspot)) continue;
            squadAlive++;
            if (peer == guard) continue;
            // Several guards can see the same room from outside. Rank them by distance
            // below instead of having them all count one another as already inside.
            bool inHotspot = peer.CurrentHull == hotspot || !pursuing &&
                (pg.CurrentGoalHull == hotspot || pg.Visible?.CurrentHull == hotspot);
            if (inHotspot) { closerOrEngaging++; continue; }
            if (pg.Cue != CueKind.None && pg.Action is GuardAction.Aim or GuardAction.Engage or GuardAction.Investigate or GuardAction.Patrol)
            {
                float d2 = Vector2.DistanceSquared(peer.WorldPosition, hotspot.WorldPosition);
                if (d2 < selfD2 || (d2 == selfD2 && peer.ID < guard.ID)) closerOrEngaging++;
            }
        }
        return GuardCombatPolicy.HotspotCapped(closerOrEngaging, squadAlive, cap);
    }

    internal static bool GrenadeReady(Character actor, Hull room) =>
        !grenades.TryGetValue((actor.TeamID,room),out double last) ||
        GuardCombatPolicy.GrenadeReady(GameMain.GameSession.RoundDuration,last);

    internal static void GrenadeThrown(Character actor, Hull room, bool pending = false) =>
        grenades[(actor.TeamID,room)] = GameMain.GameSession.RoundDuration - (pending ? 3 : 0);

    internal static bool SmokeReady(Character actor, Hull room) =>
        !smokes.TryGetValue((actor.TeamID, room), out double last) ||
        GuardCombatPolicy.SmokeReady(GameMain.GameSession.RoundDuration, last);

    internal static void SmokeThrown(Character actor, Hull room) =>
        smokes[(actor.TeamID, room)] = GameMain.GameSession.RoundDuration;

    internal static bool EntryPartner(Character actor, Hull target, out bool ready)
    {
        ready = false;
        bool approaching = false;
        foreach (var (peer,g) in guards)
        {
            if (peer == actor || peer.Removed || peer.IsIncapacitated || peer.CurrentHull is not { } room ||
                room == actor.CurrentHull || room == target || g.PatrolEntry != target || !SameSquad(actor,peer) ||
                GuardCombatTactics.Entry(room,target) is not { } door) continue;
            approaching = true;
            if (Vector2.DistanceSquared(peer.WorldPosition,door.Item.WorldPosition) >= 180 * 180) continue;
            ready = true;
            break;
        }
        return approaching;
    }

    internal static bool TryMarkDownReported(ushort id) => reportedDown.Add(id);

    private static bool ShouldBlockDoorClose(Character user, Door door)
    {
        if (!Authority || !guards.TryGetValue(user, out _)) return false;
        double now = GameMain.GameSession?.RoundDuration ?? 0;
        if (!door.IsOpen)
        {
            doorOpenedAt[door] = now;
            return false;
        }
        if (doorOpenedAt.TryGetValue(door, out double opened) && now - opened < 2.2) return true;
        return GuardCombatTactics.HasSquadNearDoor(user, door);
    }

    internal static bool IsInstantWeapon(Item? item) => item != null &&
        (GuardCombatTactics.IsGrenadeWeapon(item) || item.GetComponent<MeleeWeapon>() != null);

    private static readonly Identifier EscapeTag = "deep_ai_escape".ToIdentifier();
    private static readonly Identifier HandGrenadeTag = "handgrenade".ToIdentifier();
    private static readonly Identifier GrenadeTag = "grenade".ToIdentifier();

    private static bool IsActiveGrenade(Item item)
    {
        if (item.Removed || item.ParentInventory != null || item.Condition <= 0) return false;
        if (item.IsDangerous)
            return item.HasTag(EscapeTag) || item.HasTag(GrenadeTag) || item.HasTag(HandGrenadeTag) ||
                   item.Prefab.Subcategory == "deep_grenade" || item.GetComponent<Throwable>() != null;
        return item.HasTag(GrenadeTag) && item.GetComponent<Throwable>() != null && item.Condition < item.MaxCondition * 0.95f;
    }

    private static void ScanActiveGrenades(double now)
    {
        nextGrenadeScan = now + 0.10;
        activeGrenades.Clear();
        foreach (Item item in Item.ItemList)
        {
            if (IsActiveGrenade(item)) activeGrenades.Add(item);
        }
        if (grenadePositions.Length < activeGrenades.Count)
            grenadePositions = new (float, float)[activeGrenades.Capacity];
    }

    // Scratch is consumed synchronously by this guard before the next guard's scan.
    internal static ReadOnlySpan<(float X, float Y)> FindGrenadeThreats(Character guard, Item? previous, out Item? threat)
    {
        threat = null;
        if (activeGrenades.Count == 0 || guard.Removed || guard.IsIncapacitated) return [];
        int count = 0;
        float previousSq = float.MaxValue;
        float bestD2 = 460f * 460f;
        var eye = guard.AnimController.GetLimb(LimbType.Head) ?? guard.AnimController.MainLimb;
        for (int i = 0; i < activeGrenades.Count; i++)
        {
            var item = activeGrenades[i];
            if (item.Removed || item.ParentInventory != null || item.Condition <= 0 || item.Submarine != guard.Submarine) continue;
            float d2 = Vector2.DistanceSquared(guard.WorldPosition, item.WorldPosition);
            if (d2 >= 460f * 460f) continue;
            if (item.CurrentHull != guard.CurrentHull &&
                !ISpatialEntity.CheckVisibility(item, eye, seeThroughWindows: false)) continue;
            grenadePositions[count++] = (item.WorldPosition.X, item.WorldPosition.Y);
            if (item == previous) previousSq = d2;
            if (d2 >= bestD2) continue;
            bestD2 = d2;
            threat = item;
        }
        if (previous != null && GuardCombatPolicy.KeepGrenade(previousSq, bestD2)) threat = previous;
        return grenadePositions.AsSpan(0, count);
    }

    [HarmonyPatch(typeof(AIObjectiveCombat), "UseWeapon")]
    private static class FireGate
    {
        private static bool Prefix(AIObjectiveCombat __instance)
        {
            bool owned = guards.TryGetValue(__instance.character,out var previous) && previous.OwnsRegistered(__instance);
            var guard = Get(__instance.character);
            if (guard == null) return !owned;
            if (guard.Visible != __instance.Enemy || !guard.CanFireWeapon(__instance.Weapon)) return false;
            // Throwable starts an asynchronous animation. Reserve its room until the actual drop.
            if (__instance.Weapon is { } item && guard.Visible?.CurrentHull is { } room)
            {
                if (GuardCombatTactics.IsSmokeGrenade(item) && !guard.ControlsWeapon) SmokeThrown(__instance.character, room);
                else if (item.GetComponent<Throwable>() != null && GuardCombatTactics.IsLethalGrenade(item))
                    guard.BeginThrow(item, room);
            }
            return true;
        }
    }

    [HarmonyPatch(typeof(Item), nameof(Item.Drop))]
    private static class ThrowRelease
    {
        private static void Prefix(Item __instance, Character dropper)
        {
            if (dropper != null && guards.TryGetValue(dropper,out var g) &&
                __instance.GetComponent<Throwable>()?.CurrentThrower == dropper) g.Thrown(__instance);
        }
    }

    // TryArm can reject an ignored or newly unusable item before Equip runs.
    [HarmonyPatch(typeof(AIObjectiveCombat), "TryArm")]
    private static class ObserveArm
    {
        private static void Postfix(AIObjectiveCombat __instance, bool __result)
        {
            if (Authority && guards.TryGetValue(__instance.character, out var guard) && guard.Controls(__instance) &&
                (!__result || !guard.Wants(__instance.Weapon))) guard.RejectWeapon();
        }
    }

    [HarmonyPatch(typeof(AIObjectiveCombat), "Equip")]
    private static class ObserveEquip
    {
        // A failed native equip can clear Weapon before the postfix.
        private static void Prefix(AIObjectiveCombat __instance, out (Item? weapon, bool nativeSwap) __state)
        {
            var actor = __instance.character;
            var weapon = __instance.Weapon;
            __state = (weapon, false);
            if (!Authority || weapon == null || actor.Inventory == null ||
                !guards.TryGetValue(actor, out var guard) || !guard.NativeWeapons ||
                GuardCombatTactics.InHand(actor, weapon) || weapon.GetComponent<RangedWeapon>() == null ||
                GuardCombatTactics.IsGrenadeWeapon(weapon)) return;
            for (int hand = 0; hand < 2; hand++)
                if (GuardCombatTactics.Hand(actor, hand) is { } held && held.GetComponent<RangedWeapon>() != null &&
                    !GuardCombatTactics.IsGrenadeWeapon(held)) __state.nativeSwap = true;
        }
        private static void Postfix(AIObjectiveCombat __instance, (Item? weapon, bool nativeSwap) __state, bool __result)
        {
            if (!Authority || !guards.TryGetValue(__instance.character, out var guard)) return;
            if (guard.Controls(__instance)) guard.Equipped(__state.weapon, __result);
            else if (__state.nativeSwap && __result && GuardCombatTactics.InHand(__instance.character, __state.weapon))
                Counters(__instance.character).NativeSwaps++;
        }
    }

    [HarmonyPatch(typeof(AIObjectiveCombat), "Reload")]
    private static class ReloadGate
    {
        private static bool Prefix(AIObjectiveCombat __instance, ref bool seekAmmo, out Item? __state)
        {
            __state = null;
            if (!Authority || !guards.TryGetValue(__instance.character, out var guard) ||
                __instance.Weapon is not { } gun || gun.GetComponent<RangedWeapon>() == null ||
                GuardCombatTactics.IsGrenadeWeapon(gun) || GuardCombatTactics.HasLoadedRound(gun)) return true;
            if (!guard.Controls(__instance))
            {
                if (guard.NativeWeapons) __state = gun;
                return true;
            }
            if (!guard.WantsReload(gun)) return false;
            seekAmmo = false;
            __state = gun;
            return true;
        }

        private static void Postfix(AIObjectiveCombat __instance, Item? __state, bool __result)
        {
            if (__result && __state != null && GuardCombatTactics.HasLoadedRound(__state) &&
                guards.TryGetValue(__instance.character, out var guard))
            {
                if (guard.Controls(__instance)) guard.Reloaded(__state);
                else if (guard.NativeWeapons) Counters(__instance.character).NativeReloads++;
            }
        }
    }

    // MeleeWeapon.Use returns false even when a swing starts. Observe the transition itself.
    [HarmonyPatch(typeof(MeleeWeapon), nameof(MeleeWeapon.Use))]
    private static class ObserveSwing
    {
        private static void Prefix(bool ___hitting, out bool __state) => __state = ___hitting;
        private static void Postfix(MeleeWeapon __instance, Character character, bool ___hitting, bool __state)
        {
            if (__state || !___hitting || character == null || !Authority ||
                !guards.TryGetValue(character, out var guard)) return;
            if (guard.NativeWeapons) Counters(character).NativeSwings++;
            else if (guard.ControlsWeapon && guard.NeuralCombatAction == GuardCombatAction.Melee &&
                     guard.Wants(__instance.Item)) guard.SwingStarted(__instance.Item);
        }
    }

    // Observe animation completion during Update. Drop also calls EndHit and is not a completion.
    [HarmonyPatch(typeof(MeleeWeapon), nameof(MeleeWeapon.Update))]
    private static class ObserveSwingEnd
    {
        private static void Prefix(MeleeWeapon __instance, out Character? __state) =>
            __state = __instance.Hitting ? __instance.User : null;
        private static void Postfix(MeleeWeapon __instance, Character? __state)
        {
            if (__state != null && __instance.User == __state && !__instance.Hitting &&
                Authority && guards.TryGetValue(__state, out var guard))
                guard.SwingEnded(__instance.Item);
        }
    }

    [HarmonyPatch(typeof(AIObjectiveCombat), "GetWeaponPriority")]
    private static class WeaponPriority
    {
        private static void Postfix(AIObjectiveCombat __instance, ItemComponent weapon, ref float __result)
        {
            if (!Authority || !guards.TryGetValue(__instance.character, out var guard)) return;
            if (guard.Controls(__instance))
            {
                // Native TryArm can score an empty gun at zero in close quarters.
                // Only an explicit reload with a compatible spare may revive that priority.
                if (!guard.Wants(weapon.Item) || weapon.CombatPriority <= 0) { __result = 0; return; }
                if (guard.WantsReload(weapon.Item) && weapon is RangedWeapon) __result = weapon.CombatPriority;
                if (__result > 0 && !GuardCombatTactics.IsGrenadeWeapon(weapon.Item)) return;
            }
            if (__result <= 0f) return;
            if (GuardCombatTactics.IsSmokeGrenade(weapon.Item) && __instance.Enemy?.CurrentHull is { } smokeTarget &&
                !SmokeReady(__instance.character, smokeTarget))
            {
                __result = 0;
                return;
            }
            if (GuardCombatTactics.IsLethalGrenade(weapon.Item) && __instance.Enemy?.CurrentHull is { } target &&
                !GrenadeReady(__instance.character,target))
            {
                __result = 0;
                guard.Stagger();
                return;
            }
            __result = GuardCombatTactics.AdjustWeaponPriority(__instance.character, __instance.Enemy, weapon, __result, guard);
        }
    }

    private static GuardController? CombatDriver(Character actor) =>
        Authority && guards.TryGetValue(actor, out var guard) && !guard.EnvironmentalEmergency ? guard : null;

    // TryComplete runs concurrent children before Act. Detach only routes inherited on
    // takeover, never a GetItem / ContainItem or its own navigation children.
    [HarmonyPatch(typeof(AIObjective), nameof(AIObjective.TryComplete))]
    private static class CombatRoutes
    {
        private static void Prefix(AIObjective __instance)
        {
            if (__instance is not AIObjectiveCombat c ||
                c.followTargetObjective == null && c.retreatObjective == null || CombatDriver(c.character) == null) return;
            c.RemoveFollowTarget();
            c.RemoveSubObjective(ref c.retreatObjective);
            c.retreatTarget = null;
        }
    }

    [HarmonyPatch(typeof(AIObjectiveCombat), "Move")]
    private static class CombatMovement
    {
        private static bool Prefix(AIObjectiveCombat __instance, float deltaTime)
        {
            if (CombatDriver(__instance.character) is not { } guard) return true;
            __instance.isMoving = guard.SteerCombat(__instance, deltaTime);
            return false;
        }
    }

    // Only the held-item cleanup loop reads this flag. Leave gear management and explicit swaps alone.
    [HarmonyPatch(typeof(HumanAIController), "UnequipUnnecessaryItems")]
    private static class AlertWeaponCleanup
    {
        private static bool ShouldUnequip(Item item)
        {
            if (!item.UnequipAutomatically) return false;
            return !Authority || item.ParentInventory?.Owner is not Character actor ||
                !guards.TryGetValue(actor, out var guard) || !guard.IsAlert ||
                item.Removed || item.Condition <= 0 || !item.HasTag(Tags.Weapon) ||
                item.GetComponent<RangedWeapon>() is not { CombatPriority: > 0 } ||
                GuardCombatTactics.IsGrenadeWeapon(item) || item.GetComponent<MeleeWeapon>() != null;
        }

        private static IEnumerable<CodeInstruction> Transpiler(IEnumerable<CodeInstruction> instructions)
        {
            var flag = AccessTools.Field(typeof(Item), nameof(Item.UnequipAutomatically));
            var check = AccessTools.Method(typeof(AlertWeaponCleanup), nameof(ShouldUnequip));
            foreach (var op in instructions)
            {
                // Same Item -> bool stack effect on all targets, preserving labels and exception blocks.
                if (op.opcode == OpCodes.Ldfld && Equals(op.operand, flag))
                {
                    op.opcode = OpCodes.Call;
                    op.operand = check;
                }
                yield return op;
            }
        }
    }

    // Only these two combat methods test for a humanoid in order to crouch.
    // Skip the entire melee crouch branch, including its 0.25 s wait before swinging.
    [HarmonyPatch]
    private static class CombatPosture
    {
        private static IEnumerable<MethodBase> TargetMethods()
        {
            yield return AccessTools.DeclaredMethod(typeof(AIObjectiveCombat), "Attack");
            yield return AccessTools.DeclaredMethod(typeof(AIObjectiveCombat), "UseWeapon");
        }

        private static HumanoidAnimController? NativeCroucher(AnimController animation) =>
            animation is HumanoidAnimController human && CombatDriver(human.Character) == null ? human : null;

        private static void ResetAfterStrike(SteeringManager steering)
        {
            if (steering.host is not HumanAIController ai || CombatDriver(ai.Character) == null) steering.Reset();
        }

        private static IEnumerable<CodeInstruction> Transpiler(IEnumerable<CodeInstruction> instructions)
        {
            var croucher = AccessTools.Method(typeof(CombatPosture), nameof(NativeCroucher));
            var reset = AccessTools.Method(typeof(SteeringManager), nameof(SteeringManager.Reset));
            var strike = AccessTools.Method(typeof(CombatPosture), nameof(ResetAfterStrike));
            foreach (var op in instructions)
            {
                if (op.opcode == OpCodes.Isinst && Equals(op.operand, typeof(HumanoidAnimController)))
                {
                    op.opcode = OpCodes.Call;
                    op.operand = croucher;
                }
                else if (op.Calls(reset))
                {
                    op.opcode = OpCodes.Call;
                    op.operand = strike;
                }
                yield return op;
            }
        }
    }

    [HarmonyPatch(typeof(Door), "ToggleState")]
    private static class DoorThrashGuard
    {
        private static bool Prefix(Door __instance, Character user, out bool? __state)
        {
            __state = null;
            if (user != null && ShouldBlockDoorClose(user, __instance)) return false;
            if (Authority && user != null && GuardReplayRecorder.Enabled) __state = __instance.IsOpen;
            return true;
        }

        private static void Postfix(Door __instance, Character user, bool? __state)
        {
            if (__state is bool wasOpen && __instance.IsOpen != wasOpen)
                GuardReplayRecorder.RecordPlayerAction(user, user.CurrentHull, wasOpen ? "door_close" : "door_open");
        }
    }

    // Observe attempts without changing their results, including failed native ladder interactions.
    [HarmonyPatch(typeof(Item), nameof(Item.TryInteract))]
    private static class PatrolInteraction
    {
        private static void Prefix(Item __instance, Character __0)
        {
            if (__0 != null && Authority && guards.TryGetValue(__0, out var guard) && NeuralEnabledFor(__0))
                guard.Duty?.Route?.Brain?.Interacted(__instance.ID);
        }
    }

    // Let the normal idle objective request the game's run gait during alert patrol transit.
    [HarmonyPatch(typeof(AIObjective), nameof(AIObjective.ForceRun), MethodType.Getter)]
    private static class PatrolGait
    {
        private static void Postfix(AIObjective __instance, ref bool __result)
        {
            if (!Authority || !guards.TryGetValue(__instance.character, out var guard)) return;
            // Players cannot sprint while crouched; never allow ForceRun when crouching.
            if (__instance.character.AnimController is HumanoidAnimController { Crouching: true })
            {
                __result = false;
                return;
            }
            if (__result) return;
            if (__instance is AIObjectiveCombat && guard.IsTakingCover) { __result = true; return; }
            if (__instance is AIObjectiveIdle && guard.WantsSprint) __result = true;
        }
    }

    // Player-fair gait invariant: crouching allows crouch-walk (forward or back), never crouch-sprint.
    [HarmonyPatch(typeof(HumanAIController), nameof(HumanAIController.Update), typeof(float))]
    private static class FairCrouchGait
    {
        private static void Postfix(HumanAIController __instance)
        {
            if (!Authority || __instance.Character is not { Removed: false } c || !guards.TryGetValue(c, out var guard)) return;
            if (c.AnimController is not HumanoidAnimController human) return;
            if (!human.Crouching && !c.IsKeyDown(InputType.Crouch)) return;
            bool wantsSprint = guard.WantsSprint;
            if (GuardCombatPolicy.ShouldStandUpFromCrouch(wantsSprint) || human.Stairs != null)
            {
                c.ClearInput(InputType.Crouch);
                human.Crouching = false;
            }
            else
            {
                // Keep crouching (crouch-walk is legal), but forbid sprinting while crouched.
                c.ClearInput(InputType.Run);
            }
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
            ic is not RangedWeapon || user == null || Get(user) is not { } guard || guard.SpecialUse == __instance ||
            guard.Breach?.FiringWeapon == __instance || guard.CanFireWeapon(__instance);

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
                    Release(pair.Value);
                }
            }
            Reply(missionTable == null ? "DDADUTY disabled" : "DDADUTY enabled");
            return;
        }
        if (args.Length < 2 || !ushort.TryParse(args[1], out ushort id) || Entity.FindEntityByID(id) is not Character c ||
            Get(c) is not { } g) { Reply(help); return; }
        if (args.Length == 2)
        {
            if (g.Duty == null && g.Station == null) { Reply("DDADUTY off"); return; }
            string status = g.Duty?.Describe() ?? "DDADUTY role=ordinary";
            Reply($"{status}{g.Station?.Describe()} mission={SpawnMission(c) ?? "none"}");
            return;
        }
        if (args is [_, _, "off"]) { g.DutyDisabled = true; g.EnableBreach(false); g.Duty = null; g.AssignStation(null); Reply("DDADUTY off"); return; }
        if (args is [_, _, var role, var policy] && c.CurrentHull != null)
        {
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
                g.Duty = role == "ordinary" && g.Policy.Tier < 6 ? null
                    : new(c, hunter.Value, table, g.Policy.Tier >= 6 ? Style(policy) : PatrolStyle.Original,
                        role == "ordinary" ? null : (g.Policy.Tier >= 6 ? HandoffPolicy.Parse(policy) : null));
                Reply((g.Duty?.Describe() ?? "DDADUTY role=ordinary") + g.Station?.Describe());
                return;
            }
        }
        Reply(help);
    }

    private static void Inspect(string[] args)
    {
        ushort id = 0;
        if (args is ["replay"] or ["replay", "on" or "off" or "status" or "save"])
        {
            if (!Authority) { Reply("DDAREPLAY server only"); return; }
            string verb = args.Length == 2 ? args[1] : "status";
            Reply(verb switch
            {
                "on" => GuardReplayRecorder.SetEnabled(true),
                "off" => GuardReplayRecorder.SetEnabled(false),
                "save" => "DDAREPLAY " + GuardReplayRecorder.Flush(),
                _ => GuardReplayRecorder.Status()
            });
            return;
        }
        if (args is ["neural"] or ["neural", "on" or "off" or "status"] or ["neural", "team0" or "team1", "on" or "off" or "status"])
        {
            if (!Authority) { Reply("DDANEURAL server only"); return; }
            int filterTeam = args.Length == 3 ? (args[1] == "team1" ? 1 : 0) : -1;
            string verb = args.Length >= 2 ? args[^1] : "status";
            if (verb is "on" or "off")
            {
                bool enable = verb == "on";
                if (filterTeam < 0)
                {
                    NeuralEnabled = enable;
                    teamNeural[0] = teamNeural[1] = enable;
                }
                else teamNeural[filterTeam] = enable;
                foreach (var (actor, guard) in guards)
                {
                    if (filterTeam >= 0 && TeamSlot(actor) != filterTeam) continue;
                    guard.Duty?.ResetNeural();
                    if (!NeuralEnabledFor(actor)) guard.Station?.Cancel("neural_off");
                }
            }
            int active = 0, sectorActive = 0;
            foreach (var (actor, guard) in guards)
                if (!actor.Removed && !actor.IsDead && (filterTeam < 0 || TeamSlot(actor) == filterTeam) &&
                    guard.Duty?.Route?.Brain is { } brain)
                {
                    active++;
                    if (brain.IsSector) sectorActive++;
                }
            var c = filterTeam < 0 ? SumCounters() : teamCounters[filterTeam];
            bool modeOn = filterTeam < 0 ? NeuralEnabled : (NeuralEnabled && teamNeural[filterTeam]);
            var huntM = filterTeam < 0 ? GuardNeuralModel.Instance : (teamHuntOverride[filterTeam] ?? GuardNeuralModel.Instance);
            var secM = filterTeam < 0 ? GuardNeuralModel.SectorInstance : (teamSectorOverride[filterTeam] ?? GuardNeuralModel.SectorInstance);
            string weights = huntM == null ? "fallback-v6" : (filterTeam >= 0 && teamHuntOverride[filterTeam] != null ? "override" : "loaded");
            string sectorWeights = secM == null ? "fallback-rule" :
                (secM.HasCommand ? (filterTeam >= 0 && teamSectorOverride[filterTeam] != null ? "override+cmd" : "loaded+cmd") : "loaded");
            var combM = filterTeam < 0 ? GuardNeuralModel.CombatInstance : (teamCombatOverride[filterTeam] ?? GuardNeuralModel.CombatInstance);
            string combatWeights = combM == null ? "rule" : (filterTeam >= 0 && teamCombatOverride[filterTeam] != null ? "override" : "loaded");
            Reply($"DDANEURAL mode={(modeOn ? "on" : "off")} weights={weights} sector={sectorWeights} combat={combatWeights}" +
                $" active={active} sectorActive={sectorActive} inferences={c.Inferences}" +
                $" g2Override={(filterTeam >= 0 && teamG2Path[filterTeam] != null ? 1 : 0)} commandCalls={c.CommandCalls} spatialPicks={c.SpatialPicks}" +
                $" preUrgentSkipped={c.SafetySkips} sameFrameSafetyYield={c.SameFrameSafetyYield}" +
                $" blockedReplans={c.BlockedReplans} reachedRoom={c.ReachedRoom} reachedPoint={c.ReachedPoint}" +
                $" ordReports={c.OrdReports} ordDelivered={c.OrdDelivered} cmdHold={c.CmdHold} cmdPush={c.CmdPush} cmdConverge={c.CmdConverge} cmdOverwatch={c.CmdOverwatch} grenadeFlees={c.GrenadeFlees} sidearmSwaps={c.SidearmSwaps} coverDucks={c.CoverDucks}" +
                $" doubleStack={c.DoubleStackCrouches} doorCloses={c.DoorCloses} hitTurns={c.HitTurns} buddyDown={c.BuddyDownAlerts} sensoryEvades={c.SensoryEvades}" +
                $" sniperOverwatch={c.SniperOverwatch} suppressShots={c.SuppressShots} antiStacks={c.AntiStacks} grenadeStaggers={c.GrenadeStaggers}" +
                $" flashBreaches={c.FlashBreaches} syncBreaches={c.SyncBreaches} selfHeals={c.SelfHeals} scavenges={c.Scavenges}" +
                $" hazardSeals={c.HazardSeals} bloodRushes={c.BloodRushes} lastStands={c.LastStands} callouts={c.Callouts}" +
                $" combatHoldFrames={c.CombatHoldFrames} combatPushFrames={c.CombatPushFrames} combatStopFrames={c.CombatStopFrames}" +
                $" combatDec={c.CombatDecisions} combatFrag={c.CombatFrags} combatSmoke={c.CombatSmokes} combatCover={c.CombatCovers} neuralBreach={c.NeuralBreaches}" +
                $" intentChoices={c.Intent.Choices} intentHeld={c.Intent.Held} intentEarly={c.Intent.Early}" +
                $" intentForced={c.Intent.Forced} intentSafety={c.Intent.Safety} intentIllegal={c.Intent.Illegal}" +
                $" switchDec={c.SwitchDec} reloadDec={c.ReloadDec} meleeDec={c.MeleeDec} switchDone={c.SwitchDone} reloadDone={c.ReloadDone} meleeDone={c.MeleeDone} throwDone={c.ThrowDone} switchAbort={c.SwitchAbort} meleeAbort={c.MeleeAbort}" +
                $" nativeSwaps={c.NativeSwaps} nativeReloads={c.NativeReloads} nativeSwings={c.NativeSwings}");
            return;
        }
#if SERVER
        if (args is ["sparring", "on" or "off"] && GameMain.Server is { ConnectedClients.Count: 0 } && GameMain.GameSession != null)
        {
            SparringMode = args[1] == "on";
            DebugConsole.NewMessage("DDASPARRING " + (SparringMode ? "on" : "off"));
            return;
        }
        if (args is ["weights", "reset"] && GameMain.Server is { ConnectedClients.Count: 0 })
        {
            teamHuntOverride[0] = teamHuntOverride[1] = null;
            teamSectorOverride[0] = teamSectorOverride[1] = null;
            teamCombatOverride[0] = teamCombatOverride[1] = null;
            teamHuntPath[0] = teamHuntPath[1] = null;
            teamSectorPath[0] = teamSectorPath[1] = null;
            teamSectorCmdPath[0] = teamSectorCmdPath[1] = null;
            teamG2Path[0] = teamG2Path[1] = null;
            foreach (var g in guards.Values) g.Duty?.ResetNeural();
            DebugConsole.NewMessage("DDAWEIGHTS reset");
            return;
        }
        if (args is ["weights", "team0" or "team1", "combat", var combatPath] && GameMain.Server is { ConnectedClients.Count: 0 })
        {
            int slot = args[1] == "team1" ? 1 : 0;
            var loaded = GuardNeuralModel.LoadCombatFromFile(combatPath);
            if (loaded == null) { DebugConsole.NewMessage("DDAWEIGHTS error"); return; }
            teamCombatOverride[slot] = loaded;
            DebugConsole.NewMessage($"DDAWEIGHTS ok team={slot} kind=combat");
            return;
        }
        if (args is ["weights", "team0" or "team1", "g2", var g2Path] && GameMain.Server is { ConnectedClients.Count: 0 })
        {
            int slot = args[1] == "team1" ? 1 : 0;
            var loadedHunt = GuardNeuralModel.LoadFromFiles(teamHuntPath[slot], null, g2Path, sectorDefault: false);
            var loadedSec = GuardNeuralModel.LoadFromFiles(teamSectorPath[slot], teamSectorCmdPath[slot], g2Path, sectorDefault: true);
            if (loadedHunt == null || loadedSec == null) { DebugConsole.NewMessage("DDAWEIGHTS error"); return; }
            teamG2Path[slot] = g2Path;
            teamHuntOverride[slot] = loadedHunt;
            teamSectorOverride[slot] = loadedSec;
            foreach (var (actor, g) in guards)
                if (TeamSlot(actor) == slot) g.Duty?.ResetNeural();
            DebugConsole.NewMessage($"DDAWEIGHTS ok team={slot} kind=g2");
            return;
        }
        if (args.Length is 4 or 5 && args[0] == "weights" && args[1] is "team0" or "team1" && args[2] is "sector" or "hunt" &&
            GameMain.Server is { ConnectedClients.Count: 0 })
        {
            int slot = args[1] == "team1" ? 1 : 0;
            bool isSector = args[2] == "sector";
            string? cmdPath = args.Length == 5 ? args[4] : null;
            var loaded = GuardNeuralModel.LoadFromFiles(args[3], cmdPath, teamG2Path[slot], sectorDefault: isSector);
            if (loaded == null) { DebugConsole.NewMessage("DDAWEIGHTS error"); return; }
            if (isSector) { teamSectorPath[slot] = args[3]; teamSectorCmdPath[slot] = cmdPath; teamSectorOverride[slot] = loaded; }
            else { teamHuntPath[slot] = args[3]; teamHuntOverride[slot] = loaded; }
            foreach (var (actor, g) in guards)
                if (TeamSlot(actor) == slot) g.Duty?.ResetNeural();
            DebugConsole.NewMessage($"DDAWEIGHTS ok team={slot} kind={args[2]} cmd={loaded.HasCommand}");
            return;
        }
        if (args is ["tactics", "reset"] && GameMain.Server is { ConnectedClients.Count: 0 })
        {
            teamTacticsOverride[0] = teamTacticsOverride[1] = null;
            DebugConsole.NewMessage("DDATACTICS reset");
            return;
        }
        if (args is ["tactics", "team0" or "team1", var tacPath] && GameMain.Server is { ConnectedClients.Count: 0 })
        {
            int slot = args[1] == "team1" ? 1 : 0;
            if (!System.IO.File.Exists(tacPath)) { DebugConsole.NewMessage("DDATACTICS error"); return; }
            teamTacticsOverride[slot] = GuardTacticsConfig.LoadFromFile(tacPath);
            DebugConsole.NewMessage($"DDATACTICS ok team={slot}");
            return;
        }
        if (args is ["arenastate"] && GameMain.Server is { ConnectedClients.Count: 0 } && GameMain.GameSession != null)
        {
            foreach (var (actor, g) in guards)
            {
                if (actor.Removed) continue;
                double hp = actor.CharacterHealth != null && actor.MaxVitality > 0 ? Math.Clamp(actor.Vitality / actor.MaxVitality, 0, 1) : 0;
                double ammo = GuardCombatTactics.AmmoRatio(actor);
                DebugConsole.NewMessage(FormattableString.Invariant(
                    $"DDAARENA id={actor.ID} team={TeamSlot(actor)} role={g.RoleName} x={actor.Position.X:F1} combatAct={(int)g.NeuralCombatAction} steer={g.CombatSteering?.ToString() ?? "native"} hull={actor.CurrentHull?.ID ?? 0} goal={g.CurrentGoalHull?.ID ?? 0} dir={g.CurrentDirective} hp={hp:F2} ammo={ammo:F2} eng={(g.Visible != null ? 1 : 0)} alive={(!actor.IsDead && !actor.IsIncapacitated ? 1 : 0)}"));
            }
            return;
        }
        if (args is ["spawn5", var npcSet, var npcId, "team0" or "team1", var hullStr, var dxStr] &&
            GameMain.Server is { ConnectedClients.Count: 0 } && GameMain.GameSession != null &&
            ushort.TryParse(hullStr, out ushort spawnHullId) && Entity.FindEntityByID(spawnHullId) is Hull spawnRoom &&
            int.TryParse(dxStr, out int spawnDx) && Math.Abs((long)spawnDx) < spawnRoom.Rect.Width / 2)
        {
            var spawnPrefab = NPCSet.Get(npcSet.ToIdentifier(), npcId.ToIdentifier());
            if (spawnPrefab == null || spawnPrefab.ItemSets.Count == 0) { DebugConsole.NewMessage("DDASPAWN5 missing"); return; }
            bool isTeam1 = args[3] == "team1";
            var position = spawnRoom.WorldPosition + new Vector2(spawnDx, 72 - spawnRoom.Rect.Height / 2);
            var node = WayPoint.WayPointList.Where(w => w.CurrentHull == spawnRoom && w.SpawnType == SpawnType.Path && !w.IsDisabled)
                .OrderBy(w => w.Ladders != null || w.ConnectedGap != null)
                .ThenBy(w => Vector2.DistanceSquared(position, w.WorldPosition)).FirstOrDefault();
            if (node == null) { DebugConsole.NewMessage("DDASPAWN5 nowaypoint"); return; }
            position = node.WorldPosition + new Vector2(Math.Clamp(position.X - node.WorldPosition.X, -22, 22), 10);
            Entity.Spawner.AddCharacterToSpawnQueue(CharacterPrefab.HumanSpeciesName, position, spawnPrefab.CreateCharacterInfo(), onSpawn: actor =>
            {
                actor.HumanPrefab = spawnPrefab;
                actor.TeamID = CharacterTeamType.None;
                // Use the native weighted ItemSet and SpawnBlindBox path. The arena
                // seeds both random streams before queuing the two squads.
                spawnPrefab.GiveItems(actor, spawnRoom.Submarine, null, Rand.RandSync.ServerAndClient, true);
                if (isTeam1) actor.TeamID = CharacterTeamType.Team1;
                spawnPrefab.InitializeCharacter(actor);
                actor.LoadTalents();
                GameMain.NetworkMember.CreateEntityEvent(actor, new Character.UpdateTalentsEventData());
            });
            DebugConsole.NewMessage("DDASPAWN5 queued");
            return;
        }
#endif
        if (args is ["breach", var breachId, "on" or "off"] && Authority && GameMain.GameSession != null &&
            ushort.TryParse(breachId,out ushort bid) && Entity.FindEntityByID(bid) is Character breacher &&
            Get(breacher) is { Policy.Tier: >= 6 } b)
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
        if (args is ["fixture", "hunter" or "entrant" or "resident" or "ordinary" or "sniper" or
            "sep_leader" or "sep_sniper" or "sep_striker" or "co_entrant", var kit, var hullId, var dx] &&
            GameMain.Server is { } server && !server.ConnectedClients.Any() && GameMain.GameSession != null &&
            ushort.TryParse(hullId,out ushort fixtureId) && Entity.FindEntityByID(fixtureId) is Hull room &&
            int.TryParse(kit,out int set) && int.TryParse(dx,out int spawnOffset) && Math.Abs((long)spawnOffset) < room.Rect.Width/2)
        {
            bool defender = args[1] is not ("entrant" or "co_entrant");
            var fixturePrefab = args[1] switch
            {
                "hunter" => NPCSet.Get("deep_grizzlies_elite".ToIdentifier(),"deep_grizzlies_hunter_elite".ToIdentifier()),
                "resident" => NPCSet.Get("deep_co_elite".ToIdentifier(),"deep_co_leader_elite".ToIdentifier()),
                "ordinary" or "co_entrant" => NPCSet.Get("deep_co".ToIdentifier(),"deep_co_soldier".ToIdentifier()),
                "sniper" => NPCSet.Get("deep_co".ToIdentifier(),"deep_co_sniper".ToIdentifier()),
                "sep_leader" => NPCSet.Get("deep_separatists_hard".ToIdentifier(),"deep_separatist_leader_hard".ToIdentifier()),
                "sep_sniper" => NPCSet.Get("deep_separatists_moderate".ToIdentifier(),"deep_separatist_sniper_moderate".ToIdentifier()),
                "sep_striker" => NPCSet.Get("deep_separatists_moderate".ToIdentifier(),"deep_separatist_striker_moderate".ToIdentifier()),
                _ => NPCSet.Get("deep_separatists_hard".ToIdentifier(),"deep_separatist_soldier_hard".ToIdentifier())
            };
            if (fixturePrefab == null || (uint)set >= fixturePrefab.ItemSets.Count) return;
            var position = room.WorldPosition + new Vector2(spawnOffset, 72 - room.Rect.Height / 2);
            var node = WayPoint.WayPointList.Where(w => w.CurrentHull == room && w.SpawnType == SpawnType.Path && !w.IsDisabled)
                .OrderBy(w => w.Ladders != null || w.ConnectedGap != null)
                .ThenBy(w => Vector2.DistanceSquared(position,w.WorldPosition)).FirstOrDefault();
            if (node == null) return;
            position = node.WorldPosition + new Vector2(Math.Clamp(position.X-node.WorldPosition.X,-22,22),10);
            Entity.Spawner.AddCharacterToSpawnQueue(CharacterPrefab.HumanSpeciesName,position,fixturePrefab.CreateCharacterInfo(),onSpawn: actor =>
            {
                actor.HumanPrefab = fixturePrefab;
                // NPC magazine initialization queues only non-crew kits. Join Team1 after the kit is issued.
                actor.TeamID = CharacterTeamType.None;
                foreach (var item in fixturePrefab.ItemSets[set].element.GetChildElements("item"))
                    for (int i = 0; i < item.GetAttributeInt("amount",1); i++)
                        HumanPrefab.InitializeItem(actor,item,room.Submarine,fixturePrefab);
                if (!defender) actor.TeamID = CharacterTeamType.Team1;
                fixturePrefab.InitializeCharacter(actor);
                actor.LoadTalents();
                GameMain.NetworkMember.CreateEntityEvent(actor,new Character.UpdateTalentsEventData());
            });
            DebugConsole.NewMessage("DDAFIXTURE queued");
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
                if (!person.Removed && person.HumanPrefab?.Identifier.Value == prefab && (int)person.TeamID == teamId)
                    DebugConsole.NewMessage($"DDACAST id={person.ID} tier={Tier(person)}");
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
                DebugConsole.NewMessage($"DDARAID id={actor.ID} removed={actor.Removed} dead={actor.IsDead} down={actor.IsIncapacitated} " +
                    $"captured={actor.LockHands && actor.Submarine == Submarine.MainSub} lastattacker={actor.LastAttacker?.ID ?? 0} hull={actor.CurrentHull?.ID ?? 0}");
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
                Get(c) is not { Policy.Tier: >= 6 } guard) { DebugConsole.NewMessage("Trial requires a live N6+ guard."); return; }
            if (args.Length == 2) { DebugConsole.NewMessage(guard.Trial?.Describe() ?? "DDAEXP1 off"); return; }
            if (args is [_, _, "off"]) { guard.Trial = null; DebugConsole.NewMessage("DDAEXP1 off"); return; }
            if (args.Length <= 4 && GuardTrial.Create(args[2], args.Length == 4 ? args[3] : null) is { } trial)
            {
                guard.Duty?.ResetNeural();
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
        if (args.Length > 0 && !ushort.TryParse(args[0], out id)) { Reply(Usage); return; }
        Reply($"DDA guards={guards.Count}");
        foreach (var pair in guards)
        {
            if (id == 0 || id == pair.Key.ID) { Reply(pair.Value.Describe()); }
        }
    }
}
