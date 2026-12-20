namespace DeepDivingArmory.Quests;

public static partial class ContractRuntime
{
    static partial void RegisterSide(ISimpleHookService hooks)
    {
        Plugin.Network.RegisterHandler<NetworkHeader, ContractRequest>(NetworkHeader.ContractRequest, Receive);
        Plugin.Network.RegisterHandler<NetworkHeader, ContractSettingPacket>(NetworkHeader.ContractSetting, ReceiveSetting);
        hooks.RegisterHook<PluginClientJoinedRoundDelegate>(Sync);
    }

    private static ContractSnapshot Snapshot(bool declined = false, string reasonKey = "") =>
        new(
            Round ?? string.Empty,
            Revision,
            State.Write(),
            string.Join(',', State.Missions),
            declined,
            reasonKey ?? string.Empty);

    private static void Sync(Client client)
    {
        if (!inRound || GameMain.GameSession?.IsRunning != true) { return; }
        Plugin.Network.SendToClient(client, NetworkHeader.ContractState, Snapshot());
    }

    private static void Receive(ContractRequest request, Client client)
    {
        if (!client.InGame) { return; }
        if (request.Action == (byte)ContractAction.Sync)
        {
            Sync(client);
            return;
        }
        if (!Handle(request, client.Character, out string reasonKey, client) && inRound)
        {
            Plugin.Network.SendToClient(client, NetworkHeader.ContractState, Snapshot(declined: true, reasonKey: reasonKey));
        }
    }

    private static void ReceiveSetting(ContractSettingPacket packet, Client client)
    {
        if (client == null) { return; }
        ApplyHostAdminOnlySetting(packet.HostAdminOnly, client);
    }

    static partial void Publish() => Plugin.Network.Broadcast(NetworkHeader.ContractState, Snapshot());
}
