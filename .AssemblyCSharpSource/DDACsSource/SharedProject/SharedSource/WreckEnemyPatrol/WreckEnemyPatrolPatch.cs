namespace WreckEnemyPatrol;

/// <summary>
/// Restores patrol and intruder detection for hostile NPCs inside wrecks of missions marked
/// <c>deep_allowenemypatrol="true"</c> (see <see cref="WreckEnemyPatrolRules"/>).
/// Ported from Lua/Scripts/PeachTechnology/WreckEnemyPatrol.lua.
///
/// Vanilla HumanAIController.Update skips ReportProblems when the submarine is a wreck, and
/// AIObjectiveIdle.FindTargetHulls excludes IsWreck/IsRuin hulls, so wreck hostiles neither patrol nor
/// engage until they are hit. Two halves, like the Lua:
///   A. a 1 s tick (the vanilla reportProblemsInterval) calls ReportProblems on hostile humans in marked wrecks;
///   B. SubmarineInfo.IsWreck is spoofed to false only while FindTargetHulls runs, so the vanilla room
///      picking includes the wreck hulls with vanilla weights. The flag is reset in a finalizer so an
///      exception inside FindTargetHulls cannot leave it stuck.
/// Scope: human characters with TeamID None that are not on the player team, inside a wreck whose mission
/// is marked deep_allowenemypatrol. Player crew, escorted NPCs and unmarked wrecks are untouched.
/// Authority only (dedicated server, or the single-player client).
/// </summary>
internal static class WreckEnemyPatrolPatch
{
    private const string LogPrefix = "[WreckEnemyPatrol] ";

    /// <summary>Matches vanilla HumanAIController.reportProblemsInterval.</summary>
    private const float ReportInterval = 1.0f;

    private static double lastReportTime;
    private static bool bypassWreckCheck;
    private static Action<HumanAIController>? reportProblems;

    internal static void Install(Harmony harmony)
    {
        MethodInfo? report = AccessTools.DeclaredMethod(typeof(HumanAIController), "ReportProblems", Type.EmptyTypes);
        if (report is not null)
        {
            reportProblems = (Action<HumanAIController>)Delegate.CreateDelegate(typeof(Action<HumanAIController>), report);
        }
        else
        {
            DebugConsole.ThrowError(LogPrefix + "HumanAIController.ReportProblems not found; wreck patrol stays vanilla.");
        }

        MethodInfo? isWreck = AccessTools.DeclaredMethod(typeof(SubmarineInfo), "get_IsWreck", Type.EmptyTypes);
        if (isWreck is null)
        {
            DebugConsole.ThrowError(LogPrefix + "SubmarineInfo.IsWreck not found; wreck hulls stay excluded.");
        }
        else
        {
            harmony.Patch(isWreck, prefix: new HarmonyMethod(typeof(WreckEnemyPatrolPatch), nameof(SpoofIsWreck)));
        }

        MethodInfo? findTargetHulls = AccessTools.DeclaredMethod(typeof(AIObjectiveIdle), "FindTargetHulls", Type.EmptyTypes);
        if (findTargetHulls is null)
        {
            DebugConsole.ThrowError(LogPrefix + "AIObjectiveIdle.FindTargetHulls not found; idle patrol in wrecks stays vanilla.");
        }
        else
        {
            harmony.Patch(findTargetHulls,
                prefix: new HarmonyMethod(typeof(WreckEnemyPatrolPatch), nameof(BeginFindTargetHulls)),
                finalizer: new HarmonyMethod(typeof(WreckEnemyPatrolPatch), nameof(EndFindTargetHulls)));
        }

        if (report is null && isWreck is null && findTargetHulls is null) { return; }
        DebugConsole.NewMessage(LogPrefix + "wreck hostiles report problems and pick patrol hulls again.");
    }

    private static bool IsAuthoritative
    {
        get
        {
#if SERVER
            return true;
#else
            return !GameMain.IsMultiplayer;
#endif
        }
    }

    /// <summary>Called from the update hook; the Lua used a think hook with the same 1 s gate.</summary>
    internal static void Update(float deltaTime)
    {
        if (!IsAuthoritative || reportProblems is null) { return; }

        double now = Timing.TotalTime;
        if (now - lastReportTime < ReportInterval) { return; }
        lastReportTime = now;

        foreach (Character character in Character.CharacterList)
        {
            if (!IsWreckHostile(character)) { continue; }
            if (character.AIController is HumanAIController humanAi)
            {
                reportProblems(humanAi);
            }
        }
    }

    internal static void Clear() => lastReportTime = 0;

    private static bool IsWreckHostile(Character? character)
    {
        if (character is null || character.Removed || !character.IsHuman) { return false; }
        if (character.TeamID != CharacterTeamType.None || character.IsOnPlayerTeam) { return false; }
        return WreckEnemyPatrolRules.AllowsPatrol(character.Submarine);
    }

    /// <summary>Inside the FindTargetHulls window every IsWreck query answers false (= Lua's PreventExecution).</summary>
    private static bool SpoofIsWreck(ref bool __result)
    {
        if (!bypassWreckCheck) { return true; }
        __result = false;
        return false;
    }

    private static void BeginFindTargetHulls(AIObjectiveIdle __instance)
    {
        if (!IsAuthoritative) { return; }
        if (IsWreckHostile(__instance.character))
        {
            bypassWreckCheck = true;
        }
    }

    /// <summary>Finalizer, so an exception in the vanilla method cannot leave IsWreck spoofed.</summary>
    private static void EndFindTargetHulls(Exception? __exception) => bypassWreckCheck = false;
}
