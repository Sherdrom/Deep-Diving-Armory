using Barotrauma.Networking;

namespace DeepHitmarker;

internal enum HitmarkerEventKind : byte
{
    None = 0,
    ArmorBlocked = 1,
    ArmorRicochet = 2,
    Kill = 3,
    ArmorBlockedAndRicochet = 4,
}

[NetworkSerialize]
internal readonly record struct HitmarkerPacket(
    byte EventKind,
    ushort TargetId,
    bool IsHeadshot) : INetSerializableStruct;

/// <summary>
/// Authoritative shared bridge for DeepHitmarker:
///   - Receives armor non-penetration / ricochet outcomes directly from DeepArmorPatch
///     (zero extra Character.DamageLimb Harmony patch, zero Lua networking);
///   - Receives authoritative kill confirmations directly from KillNotificationSync (zero duplicate
///     Character.Kill patch) and unicasts a 4-byte HitmarkerPacket ONLY to the attacker's client
///     in multiplayer, or notifies HitmarkerHud immediately on the same frame in singleplayer.
/// </summary>
internal static class HitmarkerSync
{
    private const string LogPrefix = "[DeepHitmarker] ";

    internal static void Install(Harmony harmony)
    {
#if CLIENT
        HitmarkerHud.Install(harmony);
#endif
    }

#if CLIENT
    internal static void RegisterNetwork()
    {
        DeepDivingArmory.Plugin.Network.RegisterHandler<DeepDivingArmory.NetworkHeader, HitmarkerPacket>(
            DeepDivingArmory.NetworkHeader.Hitmarker,
            packet =>
            {
                try
                {
                    HitmarkerHud.OnAuthoritativePacket(packet);
                }
                catch (Exception ex)
                {
                    DebugConsole.AddWarning(LogPrefix + "error handling Hitmarker packet: " + ex.Message);
                }
            });
    }
#endif

    internal static void ClearRound()
    {
#if CLIENT
        HitmarkerHud.ClearRound();
#endif
    }

    /// <summary>
    /// Called directly by DeepArmorPatch when an armor layer stops a hit via non-penetration and/or ricochet.
    /// </summary>
    internal static void OnArmorOutcome(Character victim, Character? attacker, bool hasBlocked, bool hasRicochet)
    {
        if (!hasBlocked && !hasRicochet) { return; }
        if (victim is null || victim.IsDead || attacker is null || attacker.Removed || ReferenceEquals(victim, attacker))
        {
            return;
        }

#if SERVER
        HitmarkerEventKind eventKind = (hasBlocked, hasRicochet) switch
        {
            (true, true) => HitmarkerEventKind.ArmorBlockedAndRicochet,
            (false, true) => HitmarkerEventKind.ArmorRicochet,
            _ => HitmarkerEventKind.ArmorBlocked,
        };
        SendToAttacker(attacker, eventKind, victim.ID, isHeadshot: false);
#else
        if (ReferenceEquals(attacker, Character.Controlled))
        {
            HitmarkerHud.OnArmorOutcome(victim.ID, hasBlocked, hasRicochet, fromServer: false);
        }
#endif
    }

    /// <summary>
    /// Called by KillNotificationSync on every living->dead transition (independent of the
    /// KillNotification HUD toggle so hitmarker kill feedback always works).
    /// </summary>
    internal static void OnAuthoritativeKill(Character victim, Character? killer, bool isHeadshot)
    {
        if (victim is null || (killer is not null && (killer.Removed || ReferenceEquals(victim, killer))))
        {
            return;
        }

#if SERVER
        if (killer is not null)
        {
            SendToAttacker(killer, HitmarkerEventKind.Kill, victim.ID, isHeadshot);
        }
#else
        HitmarkerHud.OnLocalKill(victim, killer, isHeadshot);
#endif
    }

#if SERVER
    private static void SendToAttacker(Character attacker, HitmarkerEventKind kind, ushort targetId, bool isHeadshot)
    {
        if (GameMain.Server?.ConnectedClients is not { Count: > 0 } clients) { return; }
        for (int i = 0; i < clients.Count; i++)
        {
            Client client = clients[i];
            if (ReferenceEquals(client.Character, attacker))
            {
                DeepDivingArmory.Plugin.Network.SendToClient(
                    client,
                    DeepDivingArmory.NetworkHeader.Hitmarker,
                    new HitmarkerPacket((byte)kind, targetId, isHeadshot));
                return;
            }
        }
    }
#endif
}
