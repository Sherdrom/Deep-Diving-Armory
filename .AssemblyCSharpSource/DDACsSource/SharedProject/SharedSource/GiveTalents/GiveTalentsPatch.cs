namespace GiveTalents;

/// <summary>
/// Retired (no longer installed from <c>Plugin.Init</c>): <c>deep_talent_all</c> has no active
/// abilities, and the weapon effects that used to gate on it now use the <c>team1</c> DeepEquipEffects
/// condition. Kept as historical reference only.
///
/// Grants the shared <c>deep_talent_all</c> talent to team-1 characters equipping a weapon from this
/// package or its supporter pack. Ported from Lua/Scripts/PeachTechnology/GiveTalents.lua.
///
/// The Lua guard "not SERVER and Game.IsMultiplayer" becomes a client-side multiplayer early
/// return: the authoritative server hands out the talent, so a multiplayer client must not do it
/// again. The prefab is resolved in Install and refreshed from Plugin.OnContentLoaded, and the
/// prefix re-resolves it lazily if content was not ready yet.
/// </summary>
internal static class GiveTalentsPatch
{
    private const string LogPrefix = "[GiveTalents] ";

    private static readonly Identifier TalentIdentifier = new("deep_talent_all");
    private static readonly Identifier WeaponTag = new("weapon");

    private static TalentPrefab? talent;
    private static bool announced;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(Item), "Equip", [typeof(Character), typeof(bool)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Item.Equip(Character, bool) not found; weapons no longer grant the talent.");
            return;
        }

        harmony.Patch(target, postfix: new HarmonyMethod(typeof(GiveTalentsPatch), nameof(GrantTalent)));
        // Content is usually not loaded yet when Init runs; OnContentLoaded calls Warm again.
        Warm();
    }

    /// <summary>Resolves the talent prefab; called from Install and Plugin.OnContentLoaded.</summary>
    internal static void Warm()
    {
        if (!TalentPrefab.TalentPrefabs.TryGet(TalentIdentifier, out TalentPrefab? prefab) || prefab is null) { return; }

        talent = prefab;
        if (announced) { return; }

        announced = true;
        DebugConsole.NewMessage($"{LogPrefix}team-1 weapons grant {TalentIdentifier}.");
    }

    private static void GrantTalent(Item __instance, Character? character)
    {
#if !SERVER
        // In multiplayer the server owns talents; only single player grants them on this end.
        if (GameMain.IsMultiplayer) { return; }
#endif
        if (character is null || character.Removed) { return; }
        if (character.TeamID != CharacterTeamType.Team1) { return; }
        if (!IsTalentSourcePackage(__instance)) { return; }
        if (!__instance.HasTag(WeaponTag)) { return; }
        if (character.HasTalent(TalentIdentifier)) { return; }

        TalentPrefab? prefab = talent;
        if (prefab is null)
        {
            Warm();
            prefab = talent;
            if (prefab is null) { return; }
        }

        character.GiveTalent(prefab);
    }

    /// <summary>Items from this package (supporter pack included) carry the shared talent effect.</summary>
    private static bool IsTalentSourcePackage(Item item)
    {
        ContentPackage? package = item.Prefab?.ContentPackage;
        return SupporterPack.Owns(package, Plugin.Package);
    }
}
