namespace DDA.EnemyAI;

// Linked only by verify_safety. Present a known emergency to both versions of the
// controller before its DoCurrentObjective prefix. Leave Tick and native execution intact.
internal static partial class PatrolBridge
{
    [HarmonyPatch(typeof(AIObjectiveManager),nameof(AIObjectiveManager.DoCurrentObjective))]
    private static class SafetyFixture
    {
        [HarmonyPriority(Priority.First)]
        private static void Prefix(AIObjectiveManager __instance, Character ___character)
        {
            if (frame>180 || !seats.ContainsKey(___character)) return;
            var safety=__instance.Objectives.OfType<AIObjectiveFindSafety>().Single();
            safety.Priority=AIObjectiveManager.MaxObjectivePriority;
            __instance.SortObjectives();
            if (__instance.CurrentObjective!=safety || safety.Priority<AIObjectiveManager.EmergencyObjectivePriority)
                throw new InvalidOperationException("failed to stage known emergency");
        }
    }
}
