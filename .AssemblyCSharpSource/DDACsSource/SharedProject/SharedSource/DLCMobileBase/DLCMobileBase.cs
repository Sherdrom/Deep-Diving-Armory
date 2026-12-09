using System.Xml.Linq;

namespace DLCMobileBase;

/// <summary>
/// DLCMobileBase 的共享逻辑：首次呼叫在附近 None 地点生成玩家所属的移动基地，
/// 后续呼叫把基地移动到潜艇当前地点相邻的 None 地点，并迁移内部持久化数据。
/// 多人客户端不是权威端，只等待服务端结果通知。
/// </summary>
internal static class DLCMobileBase
{
    internal static readonly Identifier TargetTypeId = "deep_dlc_mobile_base".ToIdentifier();
    private static readonly Identifier NoneTypeId = "None".ToIdentifier();

    internal const float NotifyDuration = 5f;
    internal const string NotifyText = "Fleet Has Arrived";
    internal const string NotifyFailureText = "Fleet Call Failed";
    internal const string NotifySound = "deep_player_kill";
    internal const float NotifySoundVolume = 0.8f;

    // 本插件执行受控类型切换时临时放行 DLCMobileBaseLocationGuard。
    internal static bool TypeChangeBypass;

    /// <summary>
    /// 尝试呼叫一次移动基地。只在服务端或单机客户端执行。
    /// </summary>
    internal static bool TryExecute()
    {
#if CLIENT
        // 多人客户端不做本地地点变更，避免与服务端地图状态不一致。
        if (!GameMain.IsSingleplayer) { return false; }
#endif

        CampaignMode? campaign = GameMain.GameSession?.Campaign;
        Location? currentLocation = campaign?.Map?.CurrentLocation;
        if (campaign is null || currentLocation is null) { return false; }

        // 防守守卫：DLC 数据结构不存在时不允许做任何地图修改。
        DLCMobileBasePlugin.EnsureDlcAvailable();
        if (!DLCMobileBaseOutpostBridge.IsAvailable)
        {
            Fail("PersistentOutpostData is unavailable");
            NotifyResult(false);
            return false;
        }

        if (!LocationType.Prefabs.TryGet(TargetTypeId, out LocationType baseType))
        {
            Fail($"Target LocationType {TargetTypeId.Value} not found");
            NotifyResult(false);
            return false;
        }

        if (!LocationType.Prefabs.TryGet(NoneTypeId, out LocationType noneType))
        {
            Fail("LocationType None not found");
            NotifyResult(false);
            return false;
        }

#if SERVER
        // 服务端标记该类型禁止被其他系统改变；客户端不设置，避免影响 DLC 的归属网络同步。
        baseType.DisallowLocationTypeChanges = true;
#endif

        Location? existingBase = FindExistingBase(campaign.Map);
        Location? target = FindNoneNeighbor(currentLocation);
        if (target is null)
        {
            Fail("No empty location nearby");
            // 没有可停靠的空地点时，基地离开旧地点进入“在途”状态：
            // 旧地点变为 None，但 PersistentOutpostData 与内部物品继续保留在该地点数据中，
            // 下次有空地点时可以再次迁移过去。
            if (existingBase is not null && existingBase.Type.Identifier == TargetTypeId)
            {
                MoveToTransit(campaign, existingBase, baseType, noneType);
            }
            NotifyResult(false);
            return false;
        }

        // 在途基地本身也是一个 None 地点，可能被选为相邻目标；此时直接原地重新停靠。
        if (existingBase is not null && target == existingBase)
        {
            bool reactivated = ReactivateTransitBase(campaign, existingBase, baseType);
            NotifyResult(reactivated);
            return reactivated;
        }

        if (target.LocationTypeChangesBlocked)
        {
            Fail($"Location type change blocked for {target.DisplayName.Value}");
            NotifyResult(false);
            return false;
        }

        bool success = existingBase is null
            ? CreateBase(campaign, target, baseType, noneType)
            : MoveBase(campaign, existingBase, target, baseType, noneType);

        NotifyResult(success);
        return success;
    }

    internal static void OnMapGenerationFinished(CampaignMode campaign, Map map, List<Location> locations)
    {
        if (campaign is null || locations is null) { return; }
        if (!LocationType.Prefabs.TryGet(NoneTypeId, out LocationType noneType)) { return; }

        foreach (Location location in locations)
        {
            if (location.Type.Identifier != TargetTypeId) { continue; }

            bool previousBypass = TypeChangeBypass;
            TypeChangeBypass = true;
            try
            {
                location.DisallowLocationTypeChanges = false;
                location.ChangeType(campaign, noneType, createNetworkEvent: false);
                location.OriginalType = noneType;
                location.OverrideIconColor = null;
            }
            finally
            {
                TypeChangeBypass = previousBypass;
            }

            DebugConsole.NewMessage($"[DLCMobileBase] Removed naturally generated mobile base at {location.DisplayName.Value}");
        }
    }

    private static Location? FindNoneNeighbor(Location currentLocation)
    {
        List<Location> candidates = new();
        foreach (LocationConnection connection in currentLocation.Connections)
        {
            Location? sibling = connection.OtherLocation(currentLocation);
            if (sibling is not null && sibling.Type.Identifier == NoneTypeId)
            {
                candidates.Add(sibling);
            }
        }

        if (candidates.Count == 0) { return null; }
        return candidates[Random.Shared.Next(candidates.Count)];
    }

    private static Location? FindExistingBase(Map map)
    {
        Location? activeBase = null;
        Location? transitBase = null;

        foreach (Location location in map.Locations)
        {
            if (location.Type.Identifier == TargetTypeId)
            {
                if (activeBase is null)
                {
                    activeBase = location;
                }
                else
                {
                    DebugConsole.NewMessage($"[DLCMobileBase] Multiple mobile bases found: {activeBase.DisplayName.Value}, {location.DisplayName.Value}");
                }
            }
            else if (location.Type.Identifier == NoneTypeId &&
                     location.OriginalType?.Identifier == TargetTypeId)
            {
                // 在途基地：类型已变成 None，但 OriginalType 仍标记为移动基地。
                transitBase ??= location;
            }
        }

        return activeBase ?? transitBase;
    }

    private static void MoveToTransit(CampaignMode campaign, Location location, LocationType baseType, LocationType noneType)
    {
        if (!DLCMobileBaseOutpostBridge.IsAvailable)
        {
            Fail("PersistentOutpostData is unavailable");
            return;
        }

        bool previousBypass = TypeChangeBypass;
        TypeChangeBypass = true;
        try
        {
            // 如果基地此刻被玩家加载着，先把当前内部实体保存进持久化数据。
            if (DLCMobileBaseOutpostBridge.IsAvailable &&
                !DLCMobileBaseOutpostBridge.SaveLocation(location, campaign.Map, new XElement("Location")))
            {
                Fail("Could not save the base data before moving to transit");
                return;
            }

            location.DisallowLocationTypeChanges = false;
            location.ChangeType(campaign, noneType, createNetworkEvent: true);
            location.DisallowLocationTypeChanges = true;
            // OriginalType 作为“在途基地”的持久化标记，物品数据仍保留在 location 的 PersistentOutpostData 中。
            location.OriginalType = baseType;
            location.OverrideIconColor = null;
        }
        finally
        {
            TypeChangeBypass = previousBypass;
        }
    }

    private static bool ReactivateTransitBase(CampaignMode campaign, Location location, LocationType baseType)
    {
        if (!DLCMobileBaseOutpostBridge.IsAvailable)
        {
            Fail("PersistentOutpostData is unavailable");
            return false;
        }

        bool previousBypass = TypeChangeBypass;
        TypeChangeBypass = true;
        try
        {
            location.DisallowLocationTypeChanges = false;
            location.ChangeType(campaign, baseType, createNetworkEvent: true);
            location.OriginalType = baseType;
            location.DisallowLocationTypeChanges = true;
            location.OverrideIconColor = Color.LightGreen;

            if (DLCMobileBaseOutpostBridge.TryGetData(location, out object? data) && data is not null)
            {
                DLCMobileBaseOutpostBridge.ServerWriteState(data);
            }

            return true;
        }
        finally
        {
            TypeChangeBypass = previousBypass;
        }
    }

    private static bool CreateBase(CampaignMode campaign, Location target, LocationType baseType, LocationType noneType)
    {
        if (!DLCMobileBaseOutpostBridge.IsAvailable)
        {
            Fail("PersistentOutpostData is unavailable");
            return false;
        }

        bool previousBypass = TypeChangeBypass;
        TypeChangeBypass = true;
        try
        {
            target.ChangeType(campaign, baseType, createNetworkEvent: true);
            target.OriginalType = baseType;
            target.DisallowLocationTypeChanges = true;

            if (!DLCMobileBaseOutpostBridge.TryGetData(target, out object? data) || data is null)
            {
                Fail("Could not get PersistentOutpostData for the new base");
                RollbackToNone(campaign, target, noneType);
                return false;
            }

            if (!DLCMobileBaseOutpostBridge.SetPlayerOwned(data, true, force: true, createMessageBox: false, createNetworkEvent: true))
            {
                Fail("Could not make the new base player-owned");
                RollbackToNone(campaign, target, noneType);
                return false;
            }

            // SetPlayerOwned 会把类型切到 PlayerOutpost，这里切回移动基地类型。
            target.ChangeType(campaign, baseType, createNetworkEvent: true);
            target.OriginalType = baseType;
            target.DisallowLocationTypeChanges = true;
            target.OverrideIconColor = Color.LightGreen;

            DLCMobileBaseOutpostBridge.ServerWriteState(data);
            return true;
        }
        finally
        {
            TypeChangeBypass = previousBypass;
        }
    }

    private static bool MoveBase(CampaignMode campaign, Location oldBase, Location target, LocationType baseType, LocationType noneType)
    {
        if (!DLCMobileBaseOutpostBridge.IsAvailable)
        {
            Fail("PersistentOutpostData is unavailable");
            return false;
        }

        if (!DLCMobileBaseOutpostBridge.TryGetData(oldBase, out object? oldData) || oldData is null)
        {
            Fail("Could not get PersistentOutpostData for the old base");
            return false;
        }

        XElement locationElement = new("Location");
        if (!DLCMobileBaseOutpostBridge.SaveLocation(oldBase, campaign.Map, locationElement))
        {
            Fail("Could not save the old base data");
            return false;
        }

        bool previousBypass = TypeChangeBypass;
        TypeChangeBypass = true;
        try
        {
            // 新地点先变为移动基地，再载入旧基地的完整持久化数据。
            target.ChangeType(campaign, baseType, createNetworkEvent: true);
            target.OriginalType = baseType;
            target.DisallowLocationTypeChanges = true;

            if (!DLCMobileBaseOutpostBridge.LoadLocation(target, campaign, locationElement))
            {
                Fail("Could not load the base data into the new location");
                RollbackToNone(campaign, target, noneType);
                return false;
            }

            if (!DLCMobileBaseOutpostBridge.TryGetData(target, out object? newData) || newData is null)
            {
                Fail("Could not get PersistentOutpostData for the new location");
                RollbackToNone(campaign, target, noneType);
                return false;
            }

            if (!DLCMobileBaseOutpostBridge.IsPlayerOwned(newData))
            {
                if (!DLCMobileBaseOutpostBridge.SetPlayerOwned(newData, true, force: true, createMessageBox: false, createNetworkEvent: true))
                {
                    Fail("Could not restore player ownership on the new base");
                    RollbackToNone(campaign, target, noneType);
                    return false;
                }

                target.ChangeType(campaign, baseType, createNetworkEvent: true);
                target.OriginalType = baseType;
                target.DisallowLocationTypeChanges = true;
                target.OverrideIconColor = Color.LightGreen;
            }

            target.OverrideIconColor = Color.LightGreen;

            // 新基地准备完成后再处理旧基地，避免迁移失败时丢失唯一一份物品数据。
            if (DLCMobileBaseOutpostBridge.IsPlayerOwned(oldData) &&
                !DLCMobileBaseOutpostBridge.SetPlayerOwned(oldData, false, force: true, createMessageBox: false, createNetworkEvent: true))
            {
                Fail("Could not remove ownership from the old base");
                return false;
            }

            if (!DLCMobileBaseOutpostBridge.SetEntities(oldData, null))
            {
                Fail("Could not clear the old base entities");
                return false;
            }

            oldBase.DisallowLocationTypeChanges = false;
            oldBase.ChangeType(campaign, noneType, createNetworkEvent: true);
            oldBase.OriginalType = noneType;
            oldBase.OverrideIconColor = null;

            DLCMobileBaseOutpostBridge.ServerWriteState(newData);
            return true;
        }
        finally
        {
            TypeChangeBypass = previousBypass;
        }
    }

    private static void RollbackToNone(CampaignMode campaign, Location location, LocationType noneType)
    {
        location.DisallowLocationTypeChanges = false;
        location.ChangeType(campaign, noneType, createNetworkEvent: true);
        location.OriginalType = noneType;
        location.OverrideIconColor = null;
    }

    private static void NotifyResult(bool success)
    {
#if SERVER
        DeepDivingArmory.Plugin.Network.Broadcast(NetworkHeader.DLCMobileBase, new DLCMobileBaseNotification(success));
#elif CLIENT
        if (GameMain.IsSingleplayer)
        {
            if (success) { DLCMobileBaseClient.NotifySuccess(); }
            else { DLCMobileBaseClient.NotifyFailure(); }
        }
#endif
    }

    private static void Fail(string reason)
    {
        DebugConsole.NewMessage($"[DLCMobileBase] Call failed: {reason}");
    }

    internal static void ClearRound()
    {
#if CLIENT
        DLCMobileBaseClient.ClearRound();
#endif
    }

    internal static void Dispose()
    {
        TypeChangeBypass = false;
#if CLIENT
        DLCMobileBaseClient.ClearRound();
#endif
    }
}

[NetworkSerialize]
internal readonly record struct DLCMobileBaseNotification(bool Success) : INetSerializableStruct;
