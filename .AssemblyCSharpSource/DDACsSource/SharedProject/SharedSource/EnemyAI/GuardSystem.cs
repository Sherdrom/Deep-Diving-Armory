using Barotrauma.Items.Components;

namespace DDA.EnemyAI;

internal static class GuardSystem
{
    private static readonly Dictionary<Character, GuardController> guards = new();
    private static readonly ConditionalWeakTable<Item, GearState> equipment = new();
    private sealed class GearState { internal bool NightVision, OpenMask; }
    internal static bool HasNightVision(Item? item) => item != null && equipment.TryGetValue(item, out var s) && s.NightVision;
    internal static bool HasOpenMask(Item? item) => item != null && equipment.TryGetValue(item, out var s) && s.OpenMask;
    private static readonly ConditionalWeakTable<StatusEffect, object> observedEffects = new();
    private const string Usage = "ddaai [ID] | record | samples ID [offset] | steps ID";
    private static readonly DebugConsole.Command command = new("ddaai", Usage, Inspect, isCheat: true);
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
            foreach (var pair in guards)
            {
                if (pair.Key.Removed || pair.Key.IsDead || !Eligible(pair.Key)) { guards.Remove(pair.Key); }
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
    private static string? SpawnMission(Character c) =>
        GameMain.GameSession.Missions.FirstOrDefault(m => m.characters.Contains(c))?.Prefab.Identifier.Value;
    private static GuardController? Get(Character c)
    {
        if (!Eligible(c) || c.Removed || c.IsDead || c.AIController is not HumanAIController ai || GameMain.GameSession == null) { return null; }
        EnsureSession();
        if (guards.TryGetValue(c, out var guard)) { return guard; }
        int tier = Tier(c);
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
                guard.Hear(CueKind.Report, new GuardPlace(clue.Sub, cell));
            }
        }
    }
    internal static WifiComponent? Radio(Character c) => ChatMessage.CanUseRadio(c, out var radio) &&
        radio.Item.Condition > 0 ? radio : null;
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
            var guard = Get(__instance.character);
            return guard == null || (guard.Visible == __instance.Enemy && guard.CanFire);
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
            string? gear = null;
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
        private static bool Prefix(ItemComponent ic, Character? user) =>
            ic is not RangedWeapon || user == null || Get(user) is not { } guard || guard.CanFire;

        private static void Postfix(Item __instance, ItemComponent ic, Character? user, bool __result)
        {
            if (!__result || ic is not RangedWeapon || guards.Count == 0 || !Authority) { return; }
            float range = directSounds.GetValue(__instance.Prefab, p => new DirectSound(p)).Range;
            if (range > 0) { Emit(user, __instance.WorldPosition, __instance.CurrentHull, CueKind.Gunshot, range); }
        }
    }
    [HarmonyPatch(typeof(Projectile), nameof(Projectile.Shoot))]
    private static class ProjectileLaunched
    {
        private static void Postfix(Character user)
        {
            if (user != null && guards.TryGetValue(user, out var guard)) { guard.Fired(); }
        }
    }
    private static void Inspect(string[] args)
    {
        ushort id = 0;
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
