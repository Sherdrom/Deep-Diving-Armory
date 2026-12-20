#if CLIENT
using System.Reflection;
using HarmonyLib;

namespace DLCMobileBase;

/// <summary>
/// DLC 在客户端同步哨站归属时会调用 PersistentOutpostData.SetPlayerOwned，
/// 且默认 createMessageBox=true，导致移动基地迁移时弹出“哨站失守”提示。
/// 该提示由 SetPlayerOwned 末尾调用的私有方法 CreateOutpostOwnershipPopup 创建，
/// 这里只拦截这个弹窗方法：哨站原始类型是移动基地时跳过弹窗。
///
/// 不能直接给 SetPlayerOwned 打 Harmony 补丁：它内部通过扩展方法调用 SetExtraField，
/// 而 SetExtraField 依赖 Assembly.GetCallingAssembly()，Harmony 的动态方法会让它
/// 误判为 MonoMod.Utils 程序集并抛出异常，导致客户端归属同步整体中断。
/// </summary>
internal static class DLCMobileBasePopupGuard
{
    private static bool installed;
    private static PropertyInfo? originalTypeProperty;

    internal static void Install(IHarmonyProvider provider, Type? dataType)
    {
        if (installed || dataType is null) { return; }

        originalTypeProperty = dataType.GetProperty("OriginalLocationType", BindingFlags.Public | BindingFlags.Instance);
        MethodInfo? popupMethod = dataType.GetMethod("CreateOutpostOwnershipPopup", BindingFlags.NonPublic | BindingFlags.Instance);

        if (popupMethod is null || originalTypeProperty is null)
        {
            DebugConsole.NewMessage("[DLCMobileBase] Popup guard skipped: DLC members not found");
            return;
        }

        provider.GetHarmony().Patch(popupMethod,
            prefix: new HarmonyMethod(typeof(DLCMobileBasePopupGuard), nameof(Prefix)));
        installed = true;
    }

    /// <summary>
    /// 返回 false 跳过原弹窗方法。只在哨站原始类型为移动基地时拦截。
    /// </summary>
    private static bool Prefix(object __instance)
    {
        return originalTypeProperty?.GetValue(__instance) is not Identifier originalType
               || originalType != DLCMobileBase.TargetTypeId;
    }
}
#endif
