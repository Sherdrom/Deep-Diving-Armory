using System;
using System.Reflection;
using System.Runtime.Loader;
using System.Xml.Linq;

namespace DLCMobileBase;

/// <summary>
/// Home &amp; Harbor 的 PersistentOutpostData 是 DLC 程序集内的 internal 类型。
/// 这里用反射访问它的公开成员，避免让本插件在编译期依赖 DLC 程序集。
/// </summary>
internal static class DLCMobileBaseOutpostBridge
{
    private const string PersistentOutpostDataTypeName = "HomeAndHarbor.PersistentOutpostData";

    private static Type? dataType;
    private static MethodInfo? getDataMethod;
    private static MethodInfo? setPlayerOwnedMethod;
    private static MethodInfo? saveLocationMethod;
    private static MethodInfo? loadLocationMethod;
    private static FieldInfo? outpostEntitiesField;
    private static PropertyInfo? isPlayerOwnedProperty;
    private static MethodInfo? serverWriteStateMethod;

    internal static bool IsAvailable => Resolve();

    internal static Type? DataType => dataType;

    private static bool Resolve()
    {
        if (dataType is not null) { return true; }

        HashSet<Assembly> assemblies = new();
        foreach (Assembly assembly in AppDomain.CurrentDomain.GetAssemblies())
        {
            assemblies.Add(assembly);
        }
        foreach (AssemblyLoadContext context in AssemblyLoadContext.All)
        {
            foreach (Assembly assembly in context.Assemblies)
            {
                assemblies.Add(assembly);
            }
        }

        foreach (Assembly assembly in assemblies)
        {
            Type? candidate = assembly.GetType(PersistentOutpostDataTypeName, throwOnError: false);
            if (candidate is null) { continue; }
            dataType = candidate;
            break;
        }

        if (dataType is null)
        {
            foreach (Assembly assembly in assemblies)
            {
                string assemblyName = assembly.GetName().Name ?? string.Empty;
                if (assemblyName.Contains("Home", StringComparison.OrdinalIgnoreCase) ||
                    assemblyName.Contains("Harbor", StringComparison.OrdinalIgnoreCase))
                {
                    DebugConsole.NewMessage($"[DLCMobileBase] Loaded DLC assembly: {assemblyName}");
                }

                try
                {
                    foreach (Type type in assembly.GetTypes())
                    {
                        if (type.Name.Contains("PersistentOutpost", StringComparison.OrdinalIgnoreCase))
                        {
                            DebugConsole.NewMessage($"[DLCMobileBase] Candidate type: {assemblyName}:{type.FullName}");
                        }
                    }
                }
                catch (ReflectionTypeLoadException)
                {
                    // 某些插件程序集可能无法完整枚举类型，跳过即可。
                }
            }

            return false;
        }

        getDataMethod = dataType.GetMethod(
            "GetPersistentOutpostData",
            BindingFlags.Public | BindingFlags.Static,
            binder: null,
            types: new[] { typeof(Location) },
            modifiers: null);

        setPlayerOwnedMethod = dataType.GetMethod(
            "SetPlayerOwned",
            BindingFlags.Public | BindingFlags.Instance,
            binder: null,
            types: new[] { typeof(bool), typeof(bool), typeof(bool), typeof(bool) },
            modifiers: null);

        saveLocationMethod = dataType.GetMethod(
            "SaveLocation",
            BindingFlags.Public | BindingFlags.Static,
            binder: null,
            types: new[] { typeof(Location), typeof(Map), typeof(XElement) },
            modifiers: null);

        loadLocationMethod = dataType.GetMethod(
            "LoadLocation",
            BindingFlags.Public | BindingFlags.Static,
            binder: null,
            types: new[] { typeof(Location), typeof(CampaignMode), typeof(XElement) },
            modifiers: null);

        outpostEntitiesField = dataType.GetField(
            "OutpostEntitiesElement",
            BindingFlags.Public | BindingFlags.Instance);

        isPlayerOwnedProperty = dataType.GetProperty(
            "IsPlayerOwned",
            BindingFlags.Public | BindingFlags.Instance);

        serverWriteStateMethod = dataType.GetMethod(
            "ServerWriteState",
            BindingFlags.Public | BindingFlags.Instance,
            binder: null,
            types: Type.EmptyTypes,
            modifiers: null);

        bool resolved = getDataMethod is not null &&
                        setPlayerOwnedMethod is not null &&
                        saveLocationMethod is not null &&
                        loadLocationMethod is not null &&
                        outpostEntitiesField is not null &&
                        isPlayerOwnedProperty is not null;

        if (!resolved)
        {
            DebugConsole.NewMessage("[DLCMobileBase] PersistentOutpostData reflection API is incomplete");
            dataType = null;
        }

        return resolved;
    }

    internal static bool TryGetData(Location location, out object? data)
    {
        data = null;
        if (!Resolve() || getDataMethod is null) { return false; }

        try
        {
            data = getDataMethod.Invoke(null, new object[] { location });
        }
        catch (Exception exception)
        {
            DebugConsole.NewMessage($"[DLCMobileBase] GetPersistentOutpostData failed: {exception.GetBaseException().Message}");
            return false;
        }

        return data is not null;
    }

    internal static bool IsPlayerOwned(object data)
    {
        if (!Resolve() || isPlayerOwnedProperty is null) { return false; }

        try
        {
            return isPlayerOwnedProperty.GetValue(data) is true;
        }
        catch (Exception exception)
        {
            DebugConsole.NewMessage($"[DLCMobileBase] Read IsPlayerOwned failed: {exception.GetBaseException().Message}");
            return false;
        }
    }

    internal static bool SetPlayerOwned(object data, bool owned, bool force, bool createMessageBox, bool createNetworkEvent)
    {
        if (!Resolve() || setPlayerOwnedMethod is null) { return false; }

        try
        {
            setPlayerOwnedMethod.Invoke(data, new object[] { owned, force, createMessageBox, createNetworkEvent });
            return true;
        }
        catch (Exception exception)
        {
            DebugConsole.NewMessage($"[DLCMobileBase] SetPlayerOwned failed: {exception.GetBaseException().Message}");
            return false;
        }
    }

    internal static bool SaveLocation(Location location, Map map, XElement locationElement)
    {
        if (!Resolve() || saveLocationMethod is null) { return false; }

        try
        {
            saveLocationMethod.Invoke(null, new object[] { location, map, locationElement });
            return true;
        }
        catch (Exception exception)
        {
            DebugConsole.NewMessage($"[DLCMobileBase] SaveLocation failed: {exception.GetBaseException().Message}");
            return false;
        }
    }

    internal static bool LoadLocation(Location location, CampaignMode campaign, XElement locationElement)
    {
        if (!Resolve() || loadLocationMethod is null) { return false; }

        try
        {
            loadLocationMethod.Invoke(null, new object[] { location, campaign, locationElement });
            return true;
        }
        catch (Exception exception)
        {
            DebugConsole.NewMessage($"[DLCMobileBase] LoadLocation failed: {exception.GetBaseException().Message}");
            return false;
        }
    }

    internal static bool SetEntities(object data, XElement? entities)
    {
        if (!Resolve() || outpostEntitiesField is null) { return false; }

        try
        {
            outpostEntitiesField.SetValue(data, entities);
            return true;
        }
        catch (Exception exception)
        {
            DebugConsole.NewMessage($"[DLCMobileBase] Set OutpostEntitiesElement failed: {exception.GetBaseException().Message}");
            return false;
        }
    }

    internal static void ServerWriteState(object data)
    {
#if SERVER
        if (!Resolve() || serverWriteStateMethod is null) { return; }

        try
        {
            serverWriteStateMethod.Invoke(data, Array.Empty<object>());
        }
        catch (Exception exception)
        {
            DebugConsole.NewMessage($"[DLCMobileBase] ServerWriteState failed: {exception.GetBaseException().Message}");
        }
#endif
    }
}
