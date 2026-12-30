using System.Diagnostics;
using System.Reflection;
using System.Runtime.ExceptionServices;
using Barotrauma.Items.Components;
using FarseerPhysics.Dynamics;
using HarmonyLib;

namespace EntitySpawnerBudget;

public static class Plugin
{
    internal static void OnUpdate(float deltaTime) => DeferredLoadouts.Process(BudgetGate.BudgetMilliseconds);
    internal static void ClearRound() => DeferredLoadouts.Clear();

    private sealed class LoadoutContext
    {
        public readonly Character Character;
        public readonly bool LootingIsStealing;

        public LoadoutContext(Character character, bool lootingIsStealing)
        {
            Character = character;
            LootingIsStealing = lootingIsStealing;
        }
    }

    private sealed class LoadoutScope
    {
        public readonly LoadoutContext? Previous;
        public bool Restored;

        public LoadoutScope(LoadoutContext? previous) => Previous = previous;
    }

    private sealed class DeferredItem
    {
        public readonly Character Character;
        public readonly object ItemElement;
        public readonly object HumanPrefab;
        public readonly Submarine? Submarine;
        public readonly WayPoint? SpawnPoint;
        public readonly bool CreateNetworkEvents;
        public readonly bool LootingIsStealing;

        public DeferredItem(Character character, object itemElement, object humanPrefab, Submarine? submarine,
            WayPoint? spawnPoint, bool createNetworkEvents, bool lootingIsStealing)
        {
            Character = character;
            ItemElement = itemElement;
            HumanPrefab = humanPrefab;
            Submarine = submarine;
            SpawnPoint = spawnPoint;
            CreateNetworkEvents = createNetworkEvents;
            LootingIsStealing = lootingIsStealing;
        }
    }

    private static class DeferredLoadouts
    {
        private static readonly Queue<DeferredItem> Pending = new();

        [ThreadStatic]
        private static LoadoutContext? current;

        public static LoadoutScope Push(LoadoutContext? next)
        {
            var scope = new LoadoutScope(current);
            current = next;
            return scope;
        }

        public static void Restore(LoadoutScope? scope)
        {
            if (scope is null || scope.Restored) { return; }
            current = scope.Previous;
            scope.Restored = true;
        }

        public static bool TryEnqueue(Character character, object itemElement, object humanPrefab, Submarine? submarine,
            WayPoint? spawnPoint, Item? parentItem, bool createNetworkEvents)
        {
            if (!BudgetGate.Enabled) { return false; }
            var context = current;
            if (context is null || parentItem != null || !character.IsHuman || !ReferenceEquals(character, context.Character)) { return false; }
            Pending.Enqueue(new DeferredItem(character, itemElement, humanPrefab, submarine, spawnPoint,
                createNetworkEvents, context.LootingIsStealing));
            return true;
        }

        public static void Process(double budgetMilliseconds)
        {
            bool throttled = budgetMilliseconds > 0.0;
            long startedAt = Stopwatch.GetTimestamp();
            bool processed = false;
            while (Pending.Count > 0)
            {
                double elapsedMilliseconds = (Stopwatch.GetTimestamp() - startedAt) * 1000.0 / Stopwatch.Frequency;
                if (!BudgetGate.ShouldContinue(Pending.Count, throttled, processed, elapsedMilliseconds, budgetMilliseconds)) { break; }

                var deferred = Pending.Dequeue();
                processed = true;
                if (deferred.Character.Removed || deferred.Character.Inventory == null) { continue; }

                HumanPrefabInitializeItemPatch.InvokeOriginal(deferred);
                if (deferred.LootingIsStealing && !deferred.Character.Removed && deferred.Character.Inventory != null)
                {
                    foreach (var item in deferred.Character.Inventory.FindAllItems(recursive: true))
                    {
                        item.SpawnedInNonPlayerOutpostOrSubmarine = true;
                        item.AllowStealing = false;
                    }
                }
            }
        }

        public static void Clear() => Pending.Clear();
    }

    /// <summary>
    /// 仅跟踪 EntitySpawner.ProcessAll(createNetworkEvents: false) 的执行区间（例如 EndRound 清空队列），
    /// 不再截断全局 EntitySpawner 队列，确保原版及其他模组的生物生成、实体移除和弹丸生成全部同帧完成。
    /// </summary>
    [HarmonyPatch]
    private static class EntitySpawnerProcessAllPatch
    {
        private static MethodBase? TargetMethod()
        {
            Type? type = AccessTools.TypeByName("Barotrauma.EntitySpawner");
            return type?.GetMethod("ProcessAll", [typeof(bool)]) ?? type?.GetMethod("Update", [typeof(bool)]);
        }

        private static void Prefix(bool createNetworkEvents, out BudgetGate.ProcessScope __state)
            => __state = BudgetGate.BeginProcess(createNetworkEvents);

        private static Exception? Finalizer(Exception? __exception, BudgetGate.ProcessScope __state)
        {
            BudgetGate.EndProcess(__state);
            return __exception;
        }
    }

    /// <summary>
    /// 兜底：在 ProcessAll(false)（如 GameSession.EndRound）执行期间，阻止 OnSpawned 回调里的
    /// Projectile.Shoot 发送未曾发送过 SpawnEntity 的孤立实体网络更新事件。
    /// </summary>
    [HarmonyPatch]
    private static class ProjectileShootEndRoundGuardPatch
    {
        private static MethodBase? TargetMethod()
        {
            MethodInfo? method = AccessTools.DeclaredMethod(typeof(Projectile), nameof(Projectile.Shoot),
            [
                typeof(Character), typeof(Vector2), typeof(Vector2),
                typeof(float), typeof(List<Body>), typeof(bool), typeof(float), typeof(float)
            ]);
            if (method is null)
            {
                DebugConsole.AddWarning("[EntitySpawnerBudget] Projectile.Shoot not found; EndRound launch event guard disabled.");
            }
            return method;
        }

        private static void Prefix(ref bool createNetworkEvent)
        {
            if (BudgetGate.SuppressNetworkEvents)
            {
                createNetworkEvent = false;
            }
        }
    }

    [HarmonyPatch]
    private static class CharacterSpawnInfoOnSpawnedPatch
    {
        private static MethodBase? TargetMethod()
        {
            Type? type = AccessTools.TypeByName("Barotrauma.EntitySpawner+CharacterSpawnInfo");
            return type is null ? null : AccessTools.Method(type, "OnSpawned");
        }

        private static void Prefix(object __instance, Entity spawnedCharacter, out LoadoutScope? __state)
        {
            if (!BudgetGate.Enabled)
            {
                __state = null;
                return;
            }
            var next = TryGetContext(__instance, spawnedCharacter);
            __state = DeferredLoadouts.Push(next);
        }

        private static void Postfix(LoadoutScope? __state)
            => DeferredLoadouts.Restore(__state);

        private static Exception? Finalizer(Exception? __exception, LoadoutScope? __state)
        {
            DeferredLoadouts.Restore(__state);
            return __exception;
        }

        private static LoadoutContext? TryGetContext(object instance, Entity spawnedCharacter)
        {
            if (spawnedCharacter is not Character character || !character.IsHuman) { return null; }
            FieldInfo? callbackField = instance.GetType().GetField("onSpawned", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            if (callbackField?.GetValue(instance) is not Delegate callback || callback.Target is null) { return null; }

            object? spawnAction = null;
            foreach (var field in callback.Target.GetType().GetFields(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
            {
                if (field.FieldType.FullName == "Barotrauma.SpawnAction")
                {
                    spawnAction = field.GetValue(callback.Target);
                    break;
                }
            }
            if (spawnAction is null) { return null; }

            var spawnPointTag = spawnAction.GetType().GetProperty("SpawnPointTag", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic)?.GetValue(spawnAction)?.ToString();
            if (!SpawnPointFilter.Matches(spawnPointTag)) { return null; }
            bool lootingIsStealing = spawnAction.GetType().GetProperty("LootingIsStealing", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic)?.GetValue(spawnAction) is true;
            return new LoadoutContext(character, lootingIsStealing);
        }
    }

    [HarmonyPatch]
    private static class HumanPrefabInitializeItemPatch
    {
        internal static MethodInfo? OriginalMethod { get; private set; }

        private static MethodBase? TargetMethod()
        {
            Type? type = AccessTools.TypeByName("Barotrauma.HumanPrefab");
            if (type is null) { return null; }
            OriginalMethod = AccessTools.Method(type, "InitializeItem", new[]
            {
                typeof(Character), typeof(ContentXElement), typeof(Submarine), type,
                typeof(WayPoint), typeof(Item), typeof(bool)
            });
            return OriginalMethod;
        }

        private static bool Prefix(Character character, ContentXElement itemElement, Submarine submarine, object humanPrefab,
            WayPoint spawnPoint, Item parentItem, bool createNetworkEvents)
        {
            return !DeferredLoadouts.TryEnqueue(character, itemElement, humanPrefab, submarine, spawnPoint, parentItem, createNetworkEvents);
        }

        internal static void InvokeOriginal(DeferredItem deferred)
        {
            MethodInfo? method = OriginalMethod ?? TargetMethod() as MethodInfo;
            if (method is null)
            {
                Console.Error.WriteLine("[EntitySpawnerBudget] HumanPrefab.InitializeItem was not found; deferred item dropped");
                return;
            }

            try
            {
                method.Invoke(null, new object?[]
                {
                    deferred.Character, deferred.ItemElement, deferred.Submarine, deferred.HumanPrefab,
                    deferred.SpawnPoint, null, deferred.CreateNetworkEvents
                });
            }
            catch (TargetInvocationException ex) when (ex.InnerException is not null)
            {
                ExceptionDispatchInfo.Capture(ex.InnerException).Throw();
            }
        }
    }
}
