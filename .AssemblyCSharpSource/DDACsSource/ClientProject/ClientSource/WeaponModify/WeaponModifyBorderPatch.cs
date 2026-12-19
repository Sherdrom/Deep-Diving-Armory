using Barotrauma.Items.Components;
using HarmonyLib;
using Microsoft.Xna.Framework.Graphics;

namespace WeaponModifyMod;

internal static class WeaponModifyBorderPatch
{
    private const int ModifiedQualitySentinel = int.MaxValue;
    private const string LogPrefix = "[WeaponModify] ";
    private static readonly GUIColor ModifiedGold = new("WeaponModifyBorderGold", WeaponModify.PositiveColor);

    internal static void Install(Harmony harmony)
    {
        MethodInfo? drawSlot = AccessTools.DeclaredMethod(typeof(Inventory), nameof(Inventory.DrawSlot), [
            typeof(SpriteBatch), typeof(Inventory), typeof(VisualSlot), typeof(Item),
            typeof(int), typeof(bool), typeof(InvSlotType)
        ]);
        if (drawSlot is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Inventory.DrawSlot not found; WeaponModify border colors are disabled.");
            return;
        }
        harmony.Patch(drawSlot,
            transpiler: new HarmonyMethod(typeof(WeaponModifyBorderPatch), nameof(TranspileDrawSlot)));
    }

    // Only the three quality reads inside DrawSlot are redirected, so inventory logic is untouched.
    private static IEnumerable<CodeInstruction> TranspileDrawSlot(IEnumerable<CodeInstruction> instructions)
    {
        var original = instructions.ToList();
        MethodInfo? getItemQuality = AccessTools.DeclaredMethod(typeof(Item), "get_Quality", Type.EmptyTypes);
        MethodInfo? getQualityColor = AccessTools.DeclaredMethod(typeof(GUIStyle), nameof(GUIStyle.GetQualityColor), [typeof(int)]);
        MethodInfo? getBorderQuality = AccessTools.DeclaredMethod(typeof(WeaponModifyBorderPatch), nameof(GetBorderQuality), [typeof(Item)]);
        MethodInfo? getBorderColor = AccessTools.DeclaredMethod(typeof(WeaponModifyBorderPatch), nameof(GetBorderColor), [typeof(int)]);
        if (getItemQuality is null || getQualityColor is null || getBorderQuality is null || getBorderColor is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Inventory.DrawSlot IL targets not found; WeaponModify border colors are disabled.");
            return original;
        }

        var result = new List<CodeInstruction>(original.Count);
        int qualityReads = 0;
        int colorReads = 0;
        foreach (CodeInstruction instruction in original)
        {
            if (instruction.operand is MethodInfo target)
            {
                if (target == getItemQuality)
                {
                    result.Add(ReplaceWithCall(instruction, getBorderQuality));
                    qualityReads++;
                    continue;
                }
                if (target == getQualityColor)
                {
                    result.Add(ReplaceWithCall(instruction, getBorderColor));
                    colorReads++;
                    continue;
                }
            }
            result.Add(instruction);
        }

        if (qualityReads != 3 || colorReads != 2)
        {
            DebugConsole.ThrowError(LogPrefix + $"Inventory.DrawSlot IL changed (quality reads: {qualityReads}, color reads: {colorReads}); WeaponModify border colors are disabled.");
            return original;
        }
        return result;
    }

    private static CodeInstruction ReplaceWithCall(CodeInstruction instruction, MethodInfo replacement)
    {
        var call = new CodeInstruction(OpCodes.Call, replacement);
        call.MoveLabelsFrom(instruction);
        call.MoveBlocksFrom(instruction);
        return call;
    }

    private static int GetBorderQuality(Item? item)
    {
        if (item is null) { return 0; }
        WeaponModify? modify = item.GetComponent<WeaponModify>();
        if (modify is null || modify.WeaponModifyLevel <= 0) { return item.Quality; }
        return ModifiedQualitySentinel;
    }

    private static GUIColor GetBorderColor(int quality) =>
        quality == ModifiedQualitySentinel ? ModifiedGold : GUIStyle.GetQualityColor(quality);
}
