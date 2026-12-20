using Barotrauma.Items.Components;
using FarseerPhysics.Dynamics;
using VCE_SRW;
using VCE_VirtualizedMagazine;
using WeaponSyncFix;

namespace DeepDivingArmory;

// HarmonyX retains original methods after unpatching. Bind once at load time so the same
// DDA binary can still run with releases of VCE that predate the weapon events.
internal static class VceEvents
{
    private static readonly Type Weapon = typeof(SwitchableRangedWeapon);
    private static readonly Type Proxy = typeof(VirtualizedProjectile);
    private static readonly List<(EventInfo Event, Delegate Handler)> subscriptions = [];
    internal static readonly bool Available = Weapon.GetEvent("BeforeUse") != null;
    internal static readonly Type[] HarmonyWeapons = Available ? [typeof(RangedWeapon)] : [typeof(RangedWeapon), Weapon];
    internal static bool UsesEvents(Type type) => Available && type == Weapon;

    internal static void Register()
    {
        if (!Available) { return; }
        try
        {
            Subscribe(Weapon, nameof(BeforeUse));
            Subscribe(Weapon, nameof(AfterUse));
            Subscribe(Weapon, nameof(ProjectileSelected));
            Subscribe(Weapon, nameof(RemovingProjectile));
            Subscribe(Proxy, nameof(BeforeShoot));
            Subscribe(Proxy, nameof(CheckingCharacterCollision));
            Subscribe(Proxy, nameof(BeforeCollision));
            Subscribe(Proxy, nameof(AfterCollision));
#if CLIENT
            Subscribe(Proxy, nameof(ImpactApplied));
#endif
        }
        catch
        {
            Dispose();
            throw;
        }
    }

    private static void Subscribe(Type source, string name)
    {
        var evt = source.GetEvent(name) ?? throw new MissingMemberException(source.FullName, name);
        var method = typeof(VceEvents).GetMethod(name, BindingFlags.NonPublic | BindingFlags.Static)!;
        var handler = method.CreateDelegate(evt.EventHandlerType!);
        evt.AddEventHandler(null, handler);
        subscriptions.Add((evt, handler));
    }

    internal static void Dispose()
    {
        foreach (var (evt, handler) in subscriptions) { evt.RemoveEventHandler(null, handler); }
        subscriptions.Clear();
        uses?.Clear();
    }

    // A status effect can fire another weapon before this one returns.
    [ThreadStatic] private static Stack<UseFrame>? uses;
    private readonly record struct UseFrame(SwitchableRangedWeapon Weapon,
        (SwitchableRangedWeapon?, Projectile?) Handheld, WeaponUseFeedback.UseState Feedback);

    private static void BeforeUse(SwitchableRangedWeapon weapon, Character? user, ref bool cancel)
    {
        WeaponUseFeedback.Prefix(weapon, user, out var feedback);
        NoProjectileConsume.BeginHandheld(weapon, out var handheld);
        (uses ??= new()).Push(new(weapon, handheld, feedback));
        bool result = false;
        cancel = cancel || !GrenadeReload.GrenadeReloadPatch.OnRangedWeaponUsePrefix(weapon, ref result)
                        || !ShotgunReload.ShotgunReloadPatch.OnRangedWeaponUsePrefix(weapon, ref result);
    }

    private static void AfterUse(SwitchableRangedWeapon weapon, float deltaTime, Character? user, bool fired)
    {
        if (uses == null || !uses.TryPeek(out var frame) || frame.Weapon != weapon) { return; }
        uses.Pop();
        try
        {
            NoProjectileConsume.RestoreHandheld();
            if (!fired) { return; }
            GrenadeReload.GrenadeReloadPatch.OnRangedWeaponUsePostfix(weapon, fired);
            ShotgunReload.ShotgunReloadPatch.OnRangedWeaponUsePostfix(weapon, fired);
            WeaponUseFeedback.Postfix(weapon, fired, deltaTime, user, frame.Feedback);
        }
        finally
        {
            NoProjectileConsume.EndHandheld(frame.Handheld, null);
            WeaponUseFeedback.Finalizer(weapon, frame.Feedback);
        }
    }

    private static void ProjectileSelected(SwitchableRangedWeapon weapon, Projectile projectile) =>
        NoProjectileConsume.FindRound(weapon, true, projectile);

    private static void RemovingProjectile(Item weapon, Item projectile, ref bool keep) =>
        keep |= DDA.AmmoLoading.Plugin.KeepFiredProjectile(weapon, projectile);

    private static void BeforeShoot(VirtualizedProjectile projectile, Character user) =>
        FriendlyFireProjectile.Shoot(projectile, user);

    private static void CheckingCharacterCollision(VirtualizedProjectile projectile, Character target, ref bool ignore) =>
        FriendlyFireProjectile.IgnoreFriendly(projectile, target, ref ignore);

    private static void BeforeCollision(VirtualizedProjectile projectile, Fixture target, ref bool ignore)
    {
        ContractNoHighPenetration.EnterHit(projectile, out _);
        bool result = false;
        if (!ignore && !ProjectileCollisions.HandleVirtual(projectile, target, ref result)) { ignore = true; }
    }

    private static void AfterCollision(VirtualizedProjectile projectile) =>
        ContractNoHighPenetration.ExitVirtualHit(projectile);

#if CLIENT
    private static void ImpactApplied(VirtualizedProjectile projectile, ushort targetId, int limbIndex) =>
        DeepHitmarker.HitmarkerHud.OnVirtualImpact(projectile, targetId, limbIndex);
#endif
}
