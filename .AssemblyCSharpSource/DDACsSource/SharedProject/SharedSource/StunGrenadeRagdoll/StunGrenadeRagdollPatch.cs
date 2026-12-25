namespace StunGrenadeRagdoll;

/// <summary>
/// Knockdown + screen flash for explosions marked with deep_ragdollseconds / deep_flashseconds.
/// The postfix runs after the vanilla explosion damage: when the exploding item's prefab carries a
/// rule, every living creature inside the attack range is stunned for the configured seconds
/// (Stun > 0 makes the animation controller switch to ragdoll physics, i.e. the character
/// collapses). On the client the flash is a plain screen overlay: when the locally controlled
/// character is caught in the blast, Screen.ColorFade fills the screen with white and fades it
/// out over the configured seconds — the same mechanism the vanilla explosion screenColor
/// attribute uses, no affliction involved.
/// When <c>deep_blockbyragdoll="true"</c> is set, creatures already in ragdoll state are skipped by flash
/// and, unless <c>deep_ragdollseconds_ragdolled</c> is set, by stun as well. When
/// <c>deep_ragdollseconds_ragdolled</c> is positive, creatures already in ragdoll state receive at least
/// that many seconds of forced stun (allowStunDecrease: false, so longer existing stuns are preserved).
/// The stun only runs on the authority side (single player or server); clients get it through vanilla
/// health synchronization.
/// </summary>
internal static class StunGrenadeRagdollPatch
{
    private const string LogPrefix = "[StunGrenadeRagdoll] ";

    internal static void Install(Harmony harmony)
    {
        MethodInfo? target = AccessTools.DeclaredMethod(typeof(Explosion), "Explode",
            [typeof(Vector2), typeof(Entity), typeof(Character)]);
        if (target is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Explosion.Explode not found; ragdoll + flash explosions are disabled.");
            return;
        }

        harmony.Patch(target, postfix: new HarmonyMethod(typeof(StunGrenadeRagdollPatch), nameof(ApplyRagdollAndFlash)));
        DebugConsole.NewMessage(LogPrefix + "explosions marked with deep_ragdollseconds/deep_flashseconds knock creatures down and flash the screen.");
    }

    private static void ApplyRagdollAndFlash(Explosion __instance, Vector2 worldPosition, Entity? damageSource)
    {
        if (damageSource is not Item sourceItem || sourceItem.Removed) { return; }
        if (!StunGrenadeRagdollRules.TryGet(sourceItem.Prefab.UintIdentifier, out StunGrenadeRagdollRule rule)) { return; }

        float range = __instance.Attack?.Range ?? 0.0f;
        float rangeSqr = range * range;
        if (range <= 0.0f) { return; }

        bool hasRagdollEffect = rule.RagdollSeconds > 0.0f || rule.RagdollSecondsWhenRagdolled > 0.0f;

#if SERVER
        if (hasRagdollEffect)
        {
            ApplyRagdolls(worldPosition, rangeSqr, rule);
        }
#else
        // Multiplayer client: the server applies the stun, only the local flash below runs.
        if (!GameMain.IsMultiplayer && hasRagdollEffect)
        {
            ApplyRagdolls(worldPosition, rangeSqr, rule);
        }

        // The vanilla screen color flash only reaches 10% of the range, but the ragdoll/flash
        // deliberately uses the full damage range: it is a stun grenade, the whole point is
        // controlling everyone the blast can touch.
        if (rule.FlashSeconds > 0.0f)
        {
            Character? controlled = Character.Controlled;
            if (controlled is null || controlled.IsDead || controlled.Removed) { return; }
            if (rule.BlockByRagdoll && controlled.IsRagdolled) { return; }
            if (Vector2.DistanceSquared(controlled.WorldPosition, worldPosition) > rangeSqr) { return; }

            // Same path the vanilla screenColor attribute takes (Explosion.Explode CLIENT branch):
            // a full-screen overlay that lerps from white to transparent over the configured seconds.
            GameMain.GameScreen.ColorFade(Color.White * 0.9f, Color.Transparent, rule.FlashSeconds, ignorePausing: false);
        }
#endif
    }

    private static void ApplyRagdolls(Vector2 worldPosition, float rangeSqr, StunGrenadeRagdollRule rule)
    {
        foreach (Character c in Character.CharacterList)
        {
            if (c.IsDead || c.Removed) { continue; }
            if (Vector2.DistanceSquared(c.WorldPosition, worldPosition) > rangeSqr) { continue; }

            if (c.IsRagdolled)
            {
                if (rule.RagdollSecondsWhenRagdolled > 0.0f)
                {
                    // 卧倒目标不缩短已有更长眩晕，确保主动卧倒或短眩晕目标被强制眩晕至配置时长。
                    c.SetStun(rule.RagdollSecondsWhenRagdolled, allowStunDecrease: false, isNetworkMessage: true);
                }
                else if (!rule.BlockByRagdoll && rule.RagdollSeconds > 0.0f)
                {
                    c.SetStun(rule.RagdollSeconds, allowStunDecrease: true, isNetworkMessage: true);
                }
            }
            else if (rule.RagdollSeconds > 0.0f)
            {
                c.SetStun(rule.RagdollSeconds, allowStunDecrease: true, isNetworkMessage: true);
            }
        }
    }
}
