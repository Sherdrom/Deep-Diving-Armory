using Barotrauma.Networking;

namespace CorpseRemover;

/// <summary>
/// Automatically despawns characters after death on the authority side (dedicated server
/// or singleplayer), driven by the "CorpseRemoval" PluginSettings toggle.
/// Ported from Lua/Scripts/AliceTechnology/CorpseRemover.lua (disabled with "do return end").
/// Kept Lua semantics: humans only (unless forced), 30 s delay, husk-infected and disconnect
/// deaths in campaign are spared, and the toggle-off window keeps queuing and retries every 5 s.
/// Lua's character.death was a KillProjSpecific postfix; we use a Kill prefix/finalizer pair
/// so a strict alive->dead transition fires even when OnDeath hooks throw.
/// </summary>
internal static class CorpseRemoverPatch
{
    private const string LogPrefix = "[CorpseRemover] ";
    private const string SettingName = "CorpseRemoval";

    private const double RemovalDelaySeconds = 30.0;
    private const double DisabledRetryDelaySeconds = 5.0;
    private const double ClientSyncPollSeconds = 0.5;

    // Authority-side removal toggle. On a dedicated server no settings are registered,
    // so this stays true until an admin client syncs a change (Lua behavior).
    private static bool removalEnabled = true;
    private static bool forceRemove;

    private sealed class PendingRemoval
    {
        internal WeakReference<Character> Character = null!;
        internal double DueTime;
    }

    private static readonly List<PendingRemoval> pending = new();
    private static double nextScanTime;

#if CLIENT
    private static double lastSyncPollTime;
    private static bool? lastSentValue;
#endif

    internal static void Install(Harmony harmony)
    {
        MethodInfo? kill = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.Kill),
            [typeof(CauseOfDeathType), typeof(Affliction), typeof(bool), typeof(bool)]);
        if (kill is null)
        {
            DebugConsole.ThrowError(LogPrefix + "Character.Kill not found; corpse removal is disabled.");
            return;
        }
        harmony.Patch(kill,
            prefix: new HarmonyMethod(typeof(CorpseRemoverPatch), nameof(OnKillPrefix)),
            finalizer: new HarmonyMethod(typeof(CorpseRemoverPatch), nameof(OnKillFinalizer)));
#if SERVER
        RegisterServerHandler();
#endif
        RegisterCommands();
        DebugConsole.NewMessage(LogPrefix + "auto corpse removal installed.");
    }

#if CLIENT
    internal static void RegisterNetwork() { }
#endif

    private static bool IsAuthoritySide()
    {
#if SERVER
        return true;
#else
        return !GameMain.IsMultiplayer;
#endif
    }

#if SERVER
    private static void RegisterServerHandler()
    {
        DeepDivingArmory.Plugin.Network.RegisterHandler<DeepDivingArmory.NetworkHeader, CorpseRemovalPacket>(
            DeepDivingArmory.NetworkHeader.CorpseRemovalSetting,
            (packet, client) =>
            {
                if (!client.HasPermission(ClientPermissions.ManageSettings)) { return; }
                if (packet.Enabled == removalEnabled) { return; }
                removalEnabled = packet.Enabled;
                DebugConsole.NewMessage(LogPrefix + "auto corpse removal " + (removalEnabled ? "enabled" : "disabled") +
                    " by " + client.Name);
            });
    }
#endif

    private static void RegisterCommands()
    {
        // IDebugConsole keeps commands across rounds and removes them on plugin unload.
        var console = PluginServiceProvider.GetService<IDebugConsole>();
        console.RegisterCommand("EnableForceCorpseRemove",
            "Force ALL characters to remove after death", CommandFlags.None,
            _ => { if (IsAuthoritySide()) { forceRemove = true; } });
        console.RegisterCommand("DisableForceCorpseRemove",
            "Only Human will remove after death", CommandFlags.None,
            _ => { if (IsAuthoritySide()) { forceRemove = false; } });
        console.RegisterCommand("RemoveAllCorpses",
            "Force remove all corpses immediately", CommandFlags.None,
            _ => { if (IsAuthoritySide()) { RemoveAllCorpses(); } });
    }

    private static void RemoveAllCorpses()
    {
        foreach (Character character in Character.CharacterList.ToArray())
        {
            if (character.IsDead && !character.Removed)
            {
                character.EnableDespawn = true;
                character.DespawnNow();
            }
        }
    }

    private static void OnKillPrefix(Character __instance, out bool __state)
    {
        __state = __instance is not null && !__instance.IsDead && !__instance.Removed;
    }

    private static Exception? OnKillFinalizer(Character __instance, bool __state, Exception? __exception)
    {
        if (__state && IsAuthoritySide() && __instance is { IsDead: true, Removed: false } && ShouldRemove(__instance))
        {
            __instance.EnableDespawn = true;
            lock (pending)
            {
                pending.Add(new PendingRemoval
                {
                    Character = new WeakReference<Character>(__instance),
                    DueTime = Timing.TotalTime + RemovalDelaySeconds,
                });
                if (nextScanTime <= 0.0)
                {
                    nextScanTime = Timing.TotalTime + RemovalDelaySeconds;
                }
            }
        }
        return __exception;
    }

    private static bool ShouldRemove(Character c)
    {
        if (forceRemove) { return true; }
        if (c.CauseOfDeath?.Type == CauseOfDeathType.Disconnected && GameMain.GameSession?.Campaign != null) { return false; }
        if (c.IsHuskInfected) { return false; }
        if (!c.IsHuman) { return false; }
        if (c.TeamID == CharacterTeamType.Team1 && GameMain.GameSession?.Campaign != null) { return false; }
        return true;
    }

    /// <summary>
    /// PluginOnPostUpdateDelegate: scans the pending queue when a corpse is due.
    /// While the toggle is off, corpses stay queued and retry every 5 s (Lua behavior).
    /// </summary>
    internal static void Update(float deltaTime)
    {
#if CLIENT
        if (!IsAuthoritySide())
        {
            SyncSettingToServer();
            return;
        }
#endif
        double now = Timing.TotalTime;
        lock (pending)
        {
            if (pending.Count == 0)
            {
                nextScanTime = 0.0;
                return;
            }
            if (now < nextScanTime) { return; }

#if CLIENT
            removalEnabled = DeepDivingArmory.PluginSettings.GetBool(SettingName, true);
#endif
            for (int i = pending.Count - 1; i >= 0; i--)
            {
                PendingRemoval entry = pending[i];
                if (!entry.Character.TryGetTarget(out Character? c))
                {
                    pending.RemoveAt(i);
                    continue;
                }
                if (c.Removed || !c.IsDead)
                {
                    pending.RemoveAt(i);
                    continue;
                }
                if (now < entry.DueTime) { continue; }
                if (!removalEnabled)
                {
                    entry.DueTime = now + DisabledRetryDelaySeconds;
                    continue;
                }
                pending.RemoveAt(i);
                c.EnableDespawn = true;
                c.DespawnNow();
            }

            double earliest = double.MaxValue;
            foreach (PendingRemoval entry in pending)
            {
                if (entry.DueTime < earliest) { earliest = entry.DueTime; }
            }
            nextScanTime = earliest == double.MaxValue ? 0.0 : earliest;
        }
    }

#if CLIENT
    private static void SyncSettingToServer()
    {
        double now = Timing.TotalTime;
        if (now - lastSyncPollTime < ClientSyncPollSeconds) { return; }
        lastSyncPollTime = now;

        GameClient? gameClient = GameMain.Client;
        if (gameClient is null || !gameClient.HasPermission(ClientPermissions.ManageSettings)) { return; }

        bool enabled = DeepDivingArmory.PluginSettings.GetBool(SettingName, true);
        if (enabled == lastSentValue) { return; }
        lastSentValue = enabled;
        DeepDivingArmory.Plugin.Network.Send(
            DeepDivingArmory.NetworkHeader.CorpseRemovalSetting, new CorpseRemovalPacket(enabled));
    }
#endif

    internal static void ClearRound()
    {
        lock (pending)
        {
            pending.Clear();
            nextScanTime = 0.0;
        }
#if CLIENT
        lastSyncPollTime = 0.0;
        // Re-send the current toggle on the next round so a server restart cannot keep a stale value.
        lastSentValue = null;
#endif
    }
}

/// <summary>
/// Setting sync: an admin client pushes its local "CorpseRemoval" toggle to the authority server.
/// </summary>
[NetworkSerialize]
internal readonly record struct CorpseRemovalPacket(bool Enabled) : INetSerializableStruct;
