using Barotrauma.Items.Components;

namespace HeadsetTeamAutoSwitch;

/// <summary>
/// Switches a headset's radio channel to the wearer's team when it is equipped.
/// Ported from Lua/Scripts/PeachTechnology/HeadsetTeamAutoSwitch.lua.
///
/// A headset's channel is its <see cref="WifiComponent.TeamID"/>; vanilla chat and voice filtering
/// compares sender and receiver TeamID and runs server-side, so writing it on the server is
/// authoritative. Every wear path (spawn loadout, AI pickup, manual equip) goes through
/// <c>Item.Equip</c>, while dropping an item into the any-slot does not.
/// </summary>
internal static class HeadsetTeamAutoSwitchPatch
{
    private const string LogPrefix = "[HeadsetTeamAutoSwitch] ";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(Item), "Equip", [typeof(Character), typeof(bool)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Item.Equip(Character, bool) not found; headset channels stay as authored.");
            return;
        }

        harmony.Patch(target, postfix: new HarmonyMethod(typeof(HeadsetTeamAutoSwitchPatch), nameof(SyncChannelTeam)));
        DebugConsole.NewMessage(LogPrefix + "headsets follow the wearer's team.");
    }

    private static void SyncChannelTeam(Item __instance, Character? character)
    {
        if (__instance is null || __instance.Removed) { return; }
        if (character is null || character.Removed || character.IsDead) { return; }

        CharacterTeamType team = character.TeamID;
        if (team == CharacterTeamType.None) { return; }

        // Same as Lua's GetComponentString("WifiComponent"): skip non-radio items.
        WifiComponent? wifi = __instance.GetComponent<WifiComponent>();
        if (wifi is null) { return; }

        if (wifi.TeamID != team)
        {
            wifi.TeamID = team;
        }
    }
}
