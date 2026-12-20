using Barotrauma.Items.Components;
using FarseerPhysics.Dynamics;
using FarseerPhysics.Dynamics.Contacts;

namespace NoCollisionHoldable;

/// <summary>
/// Items whose Holdable component sets <c>deep_nocollisionholdable="true"</c> stop colliding with
/// characters: the pusher body that <c>blocksplayers</c> creates still stops projectiles, but it no
/// longer shoves people aside.
///
/// Ported from Lua/Scripts/PeachTechnology/NoCollisionHoldable.lua. The Lua version applied to every
/// holdable; this one is opt-in per item so other holdables keep vanilla collisions.
///
/// The Lua original tested <c>LuaUserData.HasMember(body.UserData, "IsHuman")</c>, which only checks
/// that the member exists, so it matched every Character, monsters included. This port keeps that
/// behaviour; use <c>c.IsHuman</c> instead to restrict it to humans.
/// </summary>
internal static class NoCollisionHoldablePatch
{
    private const string LogPrefix = "[NoCollisionHoldable] ";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(Holdable), "OnPusherCollision",
            [typeof(Fixture), typeof(Fixture), typeof(Contact)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Holdable.OnPusherCollision not found; deep_nocollisionholdable is disabled.");
            return;
        }

        harmony.Patch(target, prefix: new HarmonyMethod(typeof(NoCollisionHoldablePatch), nameof(IgnoreCharacters)));
        NoCollisionHoldableRules.Warm();
        DebugConsole.NewMessage(LogPrefix + "items with deep_nocollisionholdable no longer push characters.");
    }

    /// <summary>False skips vanilla and reports "no collision"; true lets vanilla decide.</summary>
    private static bool IgnoreCharacters(Holdable __instance, Fixture other, ref bool __result)
    {
        ItemPrefab? prefab = __instance.Item?.Prefab;
        if (prefab is null || !NoCollisionHoldableRules.IsEnabled(prefab.UintIdentifier)) { return true; }
        if (other?.Body?.UserData is not Character) { return true; }

        __result = false;
        return false;
    }
}
