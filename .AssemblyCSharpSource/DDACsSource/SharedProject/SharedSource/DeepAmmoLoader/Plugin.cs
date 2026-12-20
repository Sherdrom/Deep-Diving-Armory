using Barotrauma.Items.Components;
using VCE_VirtualizedMagazine;

namespace DDA.AmmoLoading;

internal static class Plugin
{
    private static ContentPackage? ownerPackage;

    internal static void Init(Harmony harmony, ContentPackage package)
    {
        ownerPackage = package;
        harmony.Patch(AccessTools.DeclaredMethod(typeof(Item), nameof(Item.Combine), [typeof(Item), typeof(Character)]),
            prefix: new HarmonyMethod(typeof(DeepManualMagazineLoading), nameof(DeepManualMagazineLoading.AllowCombine)));

        // 1.15.38.1 adds deferAlwaysContainedItemSpawns as the fifth parameter.
        var itemLoadMethod = AccessTools.Method(typeof(Item), nameof(Item.Load),
            [typeof(ContentXElement), typeof(Submarine), typeof(IdRemap), typeof(bool), typeof(bool)]);
        if (itemLoadMethod is null)
        {
            DebugConsole.NewMessage("[DDA.AmmoLoading] Item.Load patch skipped: method not found");
            return;
        }

        harmony.Patch(itemLoadMethod,
            prefix: new HarmonyMethod(typeof(Plugin), nameof(MigrateSavedComponent)));
    }

    internal static void PatchWeapons(Harmony harmony)
    {
        var transpiler = new HarmonyMethod(typeof(Plugin), nameof(PatchProjectileCleanup));
        foreach (var type in DeepDivingArmory.VceEvents.HarmonyWeapons)
        {
            var useMethod = AccessTools.DeclaredMethod(type, nameof(RangedWeapon.Use), [typeof(float), typeof(Character)]);
            if (useMethod is null) { continue; }
            harmony.Patch(useMethod, transpiler: transpiler);
        }
    }

    internal static void Dispose() => ownerPackage = null;

    private static IEnumerable<CodeInstruction> PatchProjectileCleanup(IEnumerable<CodeInstruction> instructions) =>
        Transpilers.MethodReplacer(instructions, AccessTools.Method(typeof(Item), nameof(Item.RemoveContained)),
            AccessTools.Method(typeof(Plugin), nameof(RemoveFiredProjectile)));

    // VCE reuses the projectile in its magazine. RemoveContained would clear that ownership.
    internal static bool KeepFiredProjectile(Item weapon, Item projectile) =>
        projectile.Container is { } magazine && magazine != weapon &&
        DeepDivingArmory.SupporterPack.Owns(weapon.ContentPackage, ownerPackage) && projectile.GetComponent<VirtualizedProjectile>() != null;

    private static void RemoveFiredProjectile(Item weapon, Item projectile)
    {
        if (!KeepFiredProjectile(weapon, projectile)) { weapon.RemoveContained(projectile); }
    }

    internal static void MigrateSavedComponent(ContentXElement element)
    {
        if (element.GetAttributeIdentifier("identifier", Identifier.Empty) != "deep_new_ammoloader".ToIdentifier()) { return; }
        foreach (var component in element.Element.Elements())
        {
            if (component.Name.LocalName.Equals("AmmoLoader", StringComparison.OrdinalIgnoreCase))
            { component.Name = nameof(DeepAmmoLoader); }
        }
    }
}
