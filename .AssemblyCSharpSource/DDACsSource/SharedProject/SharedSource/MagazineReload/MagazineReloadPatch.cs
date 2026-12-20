namespace DeepDivingArmory;

internal static class MagazineReloadPatch
{
    [NetworkSerialize]
    internal readonly record struct Request(ushort CharacterId, ushort WeaponId, ushort MagazineId) : INetSerializableStruct;

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(AccessTools.DeclaredMethod(typeof(Character), "Control", [typeof(float), typeof(Camera)]),
            postfix: new HarmonyMethod(typeof(MagazineReloadPatch), nameof(AfterControl)));
#if SERVER
        Plugin.Network.RegisterHandler<NetworkHeader, Request>(NetworkHeader.MagazineReload, Receive);
#endif
    }

    private static void AfterControl(Character __instance)
    {
        if (__instance.Inventory is not { } inventory) { return; }
        Item? right = inventory.GetItemInLimbSlot(InvSlotType.RightHand);
        Item? left = inventory.GetItemInLimbSlot(InvSlotType.LeftHand);
        MagazineReload.Replay(right);
        if (left != right) { MagazineReload.Replay(left); }
    }

    internal static void ClearRound()
    {
        MagazineReload.ClearRound();
#if CLIENT
        DisconnectPressR();
#else
        LastRequest.Clear();
#endif
    }

#if CLIENT
    private const string EventName = "pressrtoreload.reload";
    private const string HookId = "DDA.VirtualMagazine.Reload";
    private static Action<string, string>? removeHook;

    // LuaCs loads its active copy into the default context. Subscribe there without registering
    // a collectible DDA type with MoonSharp or making the plugin depend on LuaCs at load time.
    internal static void ConnectPressR()
    {
        DisconnectPressR();
        var lua = System.Runtime.Loader.AssemblyLoadContext.Default.Assemblies
            .FirstOrDefault(a => a.GetName().Name == "LuaCsForBarotraumaPluginClient");
        if (lua == null) { return; }
        try
        {
            var setup = lua.GetType("Barotrauma.LuaCsSetup", throwOnError: true)!;
            var instance = setup.GetProperty("Instance")!.GetValue(null);
            var hooks = setup.GetProperty("EventService")!.GetValue(instance)!;
            var callback = lua.GetType("Barotrauma.LuaCsFunc", throwOnError: true)!;
            var add = hooks.GetType().GetMethod("Add", [typeof(string), typeof(string), callback, typeof(object)])!;
            var remove = hooks.GetType().GetMethod("Remove", [typeof(string), typeof(string)])!;
            var handler = ((Func<object[], object?>)OnReload).Method.CreateDelegate(callback);
            add.Invoke(hooks, [EventName, HookId, handler, null]);
            removeHook = remove.CreateDelegate<Action<string, string>>(hooks);
        }
        catch (Exception ex)
        {
            DebugConsole.ThrowError("[MagazineReload] Failed to subscribe to Press R.", ex);
        }
    }

    private static void DisconnectPressR()
    {
        try { removeHook?.Invoke(EventName, HookId); }
        catch (ObjectDisposedException) { } // LuaCs may already have unloaded.
        finally { removeHook = null; }
    }

    private static object? OnReload(object[] args)
    {
        if (args is not [object request]) { return null; }
        var index = request.GetType().GetProperty("Item", [typeof(object)]);
        if (index == null || index.GetValue(request, ["handled"]) is true ||
            index.GetValue(request, ["character"]) is not Character user || user != Character.Controlled ||
            index.GetValue(request, ["weapon"]) is not Item weapon ||
            index.GetValue(request, ["inventory"]) != weapon.OwnInventory) { return null; }
        var reload = MagazineReload.Prepare(user, weapon);
        if (reload == null) { return null; }

        // Press R 1.0.28 sends an unclaimed hand to its server-side Combine path.
        // Claim even a full magazine or a failed swap before changing inventories.
        index.SetValue(request, true, ["handled"]);
        if (GameMain.IsMultiplayer)
        {
            Plugin.Network.Send(NetworkHeader.MagazineReload, new Request(user.ID, weapon.ID, reload.MagazineId));
        }
        else { reload.Execute(); }
        return null;
    }
#else
    private static readonly Dictionary<Item, double> LastRequest = new();

    private static void Receive(Request request, Client client)
    {
        if (!client.InGame || client.Character is not { Inventory: { } inv, CanInteract: true } user ||
            request.CharacterId != user.ID) { return; }
        Item? weapon = inv.GetItemInLimbSlot(InvSlotType.RightHand);
        if (weapon?.ID != request.WeaponId) { weapon = inv.GetItemInLimbSlot(InvSlotType.LeftHand); }
        if (weapon == null || weapon.ID != request.WeaponId ||
            (LastRequest.TryGetValue(weapon, out double last) && Timing.TotalTime - last < 0.1)) { return; }
        LastRequest[weapon] = Timing.TotalTime;
        MagazineReload.Prepare(user, weapon, request.MagazineId)?.Execute();
    }
#endif
}
