using Barotrauma.Items.Components;
using FarseerPhysics.Dynamics;
using FarseerPhysics.Dynamics.Contacts;

namespace NoCollisionHoldable;

/// <summary>
/// Held items stop pushing characters.
/// Ported from Lua/Scripts/PeachTechnology/NoCollisionHoldable.lua.
///
/// Vanilla <c>Holdable.OnPusherCollision</c> returns true for any other character, so a carried
/// shield or crate shoves people aside. The prefix takes over the return value: a Character
/// contact means "no collision", everything else keeps the vanilla result.
///
/// The Lua original tested <c>LuaUserData.HasMember(body.UserData, "IsHuman")</c>, which only
/// checks that the member exists, so it matched every Character, monsters included. This port
/// keeps that behaviour; use <c>c.IsHuman</c> instead to restrict it to humans.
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
            DebugConsole.ThrowError(LogPrefix + "Holdable.OnPusherCollision not found; held items still push characters.");
            return;
        }

        harmony.Patch(target, prefix: new HarmonyMethod(typeof(NoCollisionHoldablePatch), nameof(IgnoreCharacters)));
        DebugConsole.NewMessage(LogPrefix + "held items no longer push characters.");
    }

    /// <summary>False skips vanilla and reports "no collision"; true lets vanilla decide.</summary>
    private static bool IgnoreCharacters(Fixture other)
        => other?.Body?.UserData is not Character;
}
