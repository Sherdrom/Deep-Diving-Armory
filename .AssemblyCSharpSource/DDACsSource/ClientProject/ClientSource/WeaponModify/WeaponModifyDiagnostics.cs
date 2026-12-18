using System.Globalization;
using System.Reflection;
using System.Text;
using Barotrauma.Items.Components;

namespace WeaponModifyMod;

public sealed partial class WeaponModify
{
    private static DebugConsole.Command? diagnosticsCommand;
    private static MethodInfo? getSpreadMethod;

    internal static void RegisterDiagnostics()
    {
        if (diagnosticsCommand is not null) { return; }
        diagnosticsCommand = new DebugConsole.Command("deepweaponmodify",
            "deepweaponmodify [itemId]: print WeaponModify levels, configured bonuses and effective spread for matching items.",
            RunDiagnostics);
        DebugConsole.Commands.Add(diagnosticsCommand);
    }

    internal static void UnregisterDiagnostics()
    {
        if (diagnosticsCommand is null) { return; }
        DebugConsole.Commands.Remove(diagnosticsCommand);
        diagnosticsCommand = null;
    }

    private static void RunDiagnostics(string[] args)
    {
        Item? requested = null;
        if (args.Length > 0 && ushort.TryParse(args[0], NumberStyles.None, CultureInfo.InvariantCulture, out ushort itemId))
        {
            requested = Item.ItemList.Find(i => i.ID == itemId && !i.Removed);
            if (requested is null)
            {
                DebugConsole.NewMessage($"[WeaponModify] item {itemId} is not loaded.");
                return;
            }
        }

        Character? user = Character.Controlled;
        var report = new StringBuilder();
        int matches = 0;
        foreach (Item item in Item.ItemList)
        {
            if (item.Removed || (requested is not null && item != requested)) { continue; }
            WeaponModify? modify = item.GetComponent<WeaponModify>();
            if (modify is null) { continue; }
            matches++;
            report.AppendLine($"[WeaponModify] item {item.ID} {item.Prefab.Identifier.Value}: level={modify.WeaponModifyLevel}, quality={item.GetComponent<Quality>()?.QualityLevel ?? -1}, container={item.Container?.ID.ToString() ?? "none"};");
            foreach (StatType stat in Enum.GetValues<StatType>())
            {
                float raw = modify.statValues[(int)stat];
                float effective = modify.GetValue(stat);
                if (raw != 0f || effective != 0f)
                {
                    report.AppendLine($"  {stat}: configured={raw.ToString("0.####", CultureInfo.InvariantCulture)} effective={effective.ToString("0.####", CultureInfo.InvariantCulture)}");
                }
            }

            if (item.GetComponent<RangedWeapon>() is { } weapon)
            {
                report.AppendLine($"  base Spread={weapon.Spread.ToString("0.####", CultureInfo.InvariantCulture)}, UnskilledSpread={weapon.UnskilledSpread.ToString("0.####", CultureInfo.InvariantCulture)}.");
                if (user is not null)
                {
                    getSpreadMethod ??= AccessTools.Method(typeof(RangedWeapon), "GetSpread", [typeof(Character)]);
                    try
                    {
                        float spread = getSpreadMethod is not null && getSpreadMethod.Invoke(weapon, [user]) is float result ? result : float.NaN;
                        report.AppendLine($"  user={user.ID} GetSpread={spread.ToString("0.########", CultureInfo.InvariantCulture)} rad ({MathHelper.ToDegrees(spread).ToString("0.####", CultureInfo.InvariantCulture)} deg), user RangedSpreadReduction={user.GetStatValue(StatTypes.RangedSpreadReduction).ToString("0.####", CultureInfo.InvariantCulture)}.");
                    }
                    catch (Exception ex)
                    {
                        report.AppendLine($"  GetSpread probe failed: {(ex as TargetInvocationException)?.InnerException ?? ex}");
                    }
                }
            }
        }

        DebugConsole.NewMessage(report.Length > 0 ? report.ToString().TrimEnd() : ("[WeaponModify] no modified items found" + (requested is null ? "." : $" for item {requested.ID}.")));
        if (requested is null && user is not null) { DebugConsole.NewMessage($"[WeaponModify] inspected {matches} modified item(s) using controlled character {user.ID} ({user.Name})."); }
    }
}
