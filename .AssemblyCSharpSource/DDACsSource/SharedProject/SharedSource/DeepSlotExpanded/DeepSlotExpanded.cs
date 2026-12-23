using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Reflection.Emit;
using System.Runtime.CompilerServices;
using System.Xml.Linq;
using Barotrauma.Items.Components;
using HarmonyLib;

namespace DeepSlotExpanded
{
    /// <summary>
    /// 自定义服装槽框架（DDA 原生零反射极速版）。
    /// 全部槽位由已启用内容包根目录的 DeepSlotExpandedSlots.xml 声明注册。
    ///
    /// 极致性能优化要点：
    ///  - 彻底移除运行时反射（FldInt / FldFloat / GetProperty / ConstructorInfo.Invoke / Enum.Parse）：
    ///    全部热路径直接访问编译期 publicized Barotrauma / XNA 成员，每帧零堆分配、零装箱；
    ///  - ItemCtorPostfix 改用按 ItemPrefab.UintIdentifier 索引的 O(1) 缓存表（冷启动预热 + 懒填充），
    ///    99% 普通物品生成仅做 1 次字典查询（~3 ns，零 Item.Tags 字符串分配、零 Split、零锁、零排序）；
    ///  - 全部热路径掩码（AllBitsFast / DeclaredBitsFast）与只读快照数组无锁 volatile 读取，
    ///    消除 AI HasEquippedItem/GetEquippedItem 与 HideSlot 每次调用的 lock；
    ///  - CreateSlots 仅补丁 CharacterInventory.CreateSlots（不再拦截普通储物柜/箱子容器）；
    ///  - SetSlotPositions 使用 Prefix + Finalizer + 零分配静态暂存缓冲，异常安全且不 Clone 整个数组；
    ///  - 实例布局缓存按 CharacterInventory 实例隔离（ConditionalWeakTable，回合结束清空防 ALC 泄漏），
    ///    彻底消除互动双面板同时打开时的缓存抖动；
    ///  - 原生整合原 Lua/Scripts/PeachTechnology/DdaRefreshUI.lua 的角色切换 0.1s CreateSlots 刷新逻辑，
    ///    消除每帧 Lua ControlLocalPlayer 互操作开销。
    /// </summary>
    public static class FrameworkInfo
    {
        public const string Version = "2.0.0";
        public const int VanillaPersonalSlotsMask = 504; // Head|InnerClothes|OuterClothes|Headset|Card|Bag
        public const int FirstCustomBit = 16384;         // 1024~8192 为原版/义肢预留位
        public const int MaxCustomBit = 1 << 30;         // bit31 为符号位，不可用
    }

    /// <summary>
    /// 一个自定义服装槽的声明（加载期预计算匹配用 Identifier 与布局用 AlignMask）。
    /// </summary>
    public sealed class SlotDef
    {
        public int Bit;
        public string Id = string.Empty;
        public string[]? Tags;
        public string[]? Identifiers;
        public int FromMask;
        public int Priority;
        public int Row = 1;
        public int Col = 0;
        public int YOff = 0;
        public string? Align;
        public bool IsBuiltin;

        // 预计算高速字段（Register 时一次性初始化，热路径零分配）
        internal string BitString = string.Empty;
        internal string[] FromSlotNames = Array.Empty<string>();
        internal InvSlotType[] FromSlotTypes = Array.Empty<InvSlotType>();
        internal Identifier[] TagIds = Array.Empty<Identifier>();
        internal Identifier[] PrefabIds = Array.Empty<Identifier>();
        internal int AlignMask;

        internal void Bake()
        {
            BitString = Bit.ToString();

            var fromNames = new List<string>(4);
            var fromTypes = new List<InvSlotType>(4);
            foreach (int b in SlotRegistry.BitsOf(FromMask))
            {
                InvSlotType st = (InvSlotType)b;
                fromTypes.Add(st);
                string? name = Enum.GetName(typeof(InvSlotType), st);
                fromNames.Add(string.IsNullOrEmpty(name) ? b.ToString() : name);
            }
            FromSlotNames = fromNames.ToArray();
            FromSlotTypes = fromTypes.ToArray();

            if (Tags is { Length: > 0 })
            {
                TagIds = new Identifier[Tags.Length];
                for (int i = 0; i < Tags.Length; i++) { TagIds[i] = new Identifier(Tags[i]); }
            }
            else
            {
                TagIds = Array.Empty<Identifier>();
            }

            if (Identifiers is { Length: > 0 })
            {
                PrefabIds = new Identifier[Identifiers.Length];
                for (int i = 0; i < Identifiers.Length; i++) { PrefabIds[i] = new Identifier(Identifiers[i]); }
            }
            else
            {
                PrefabIds = Array.Empty<Identifier>();
            }

            AlignMask = 0;
            if (!string.IsNullOrWhiteSpace(Align) &&
                Enum.TryParse<InvSlotType>(Align.Trim(), ignoreCase: true, out InvSlotType alignSlot))
            {
                AlignMask = (int)alignSlot;
            }
        }
    }

    /// <summary>
    /// 槽位声明注册表。采用写时复制快照数组 + volatile 掩码，热路径读取 100% 无锁零分配。
    /// </summary>
    public static class SlotRegistry
    {
        private static readonly List<SlotDef> Slots = new();
        private static readonly object Lock = new();

        private static volatile int _revision;
        private static volatile int _allBitsFast;
        private static volatile int _declaredBitsFast;
        private static volatile SlotDef[] _slotsByBitSnapshot = Array.Empty<SlotDef>();
        private static volatile SlotDef[] _slotsByPrioritySnapshot = Array.Empty<SlotDef>();
        private static volatile SlotDef[] _declaredSnapshot = Array.Empty<SlotDef>();

        public static bool DebugMode = false;
        internal static bool debugFileChecked;

        public static int Revision => _revision;
        internal static bool HasSlots => _allBitsFast != 0;
        internal static int AllBitsFast => _allBitsFast;
        internal static int DeclaredBitsFast => _declaredBitsFast;
        internal static SlotDef[] SlotsByBitSnapshot => _slotsByBitSnapshot;
        internal static SlotDef[] SlotsByPrioritySnapshot => _slotsByPrioritySnapshot;
        internal static SlotDef[] DeclaredSnapshot => _declaredSnapshot;

        /// <summary>注册一个槽位声明。bit 冲突/非法时拒绝并告警。</summary>
        public static bool Register(SlotDef def)
        {
            if (def is null) { return false; }
            bool hasTags = def.Tags is { Length: > 0 };
            bool hasIds = def.Identifiers is { Length: > 0 };
            if (!hasTags && !hasIds) { return false; }
            if (!IsValidBit(def.Bit))
            {
                Warn("[框架] 拒绝非法 bit=" + def.Bit + " (id=" + def.Id + ")，必须为 16384~2^30 的 2 的幂");
                return false;
            }

            def.Bake();

            lock (Lock)
            {
                for (int i = 0; i < Slots.Count; i++)
                {
                    if (Slots[i].Bit == def.Bit)
                    {
                        Warn("[框架] 拒绝重复 bit=" + def.Bit + " (id=" + def.Id + ")，已存在：" + Slots[i].Id);
                        return false;
                    }
                }
                Slots.Add(def);
                Slots.Sort(static (a, b) => a.Bit.CompareTo(b.Bit));
                RebuildSnapshotsLocked();
                Log("[框架] 已注册槽位 bit=" + def.Bit + " id=" + def.Id
                    + " tags=" + string.Join(",", def.Tags ?? Array.Empty<string>())
                    + " identifiers=" + string.Join(",", def.Identifiers ?? Array.Empty<string>())
                    + " from=" + def.FromMask + " row=" + def.Row + " col=" + def.Col);
                return true;
            }
        }

        /// <summary>插件卸载时清除已扫描的 XML 槽位声明与所有缓存。</summary>
        public static void ClearForReload()
        {
            lock (Lock)
            {
                int n = Slots.Count;
                Slots.Clear();
                RebuildSnapshotsLocked();
                DeepSlotExpandedPlugin.ClearPrefabCache();
                if (n > 0)
                {
                    Log("[框架] 声明注册表已清空（" + n + " 条），等待下次会话重新扫描");
                }
            }
        }

        private static void RebuildSnapshotsLocked()
        {
            SlotDef[] byBit = Slots.Count > 0 ? Slots.ToArray() : Array.Empty<SlotDef>();
            SlotDef[] byPrio = Slots.Count > 0 ? Slots.ToArray() : Array.Empty<SlotDef>();
            Array.Sort(byPrio, static (a, b) =>
            {
                int c = a.Priority.CompareTo(b.Priority);
                return c != 0 ? c : a.Bit.CompareTo(b.Bit);
            });

            var declaredList = new List<SlotDef>(Slots.Count);
            int allMask = 0;
            int declaredMask = 0;
            for (int i = 0; i < byBit.Length; i++)
            {
                SlotDef s = byBit[i];
                allMask |= s.Bit;
                if (!s.IsBuiltin)
                {
                    declaredMask |= s.Bit;
                    declaredList.Add(s);
                }
            }

            _slotsByBitSnapshot = byBit;
            _slotsByPrioritySnapshot = byPrio;
            _declaredSnapshot = declaredList.Count > 0 ? declaredList.ToArray() : Array.Empty<SlotDef>();
            _allBitsFast = allMask;
            _declaredBitsFast = declaredMask;
            _revision++;
        }

        public static bool IsValidBit(int bit)
        {
            if (bit < FrameworkInfo.FirstCustomBit || bit > FrameworkInfo.MaxCustomBit) { return false; }
            return (bit & (bit - 1)) == 0;
        }

        public static int AllBits() => _allBitsFast;
        public static int AllBitsCached() => _allBitsFast;
        public static int PersonalSlotMask() => FrameworkInfo.VanillaPersonalSlotsMask | _allBitsFast;

        public static List<SlotDef> GetSlotsByBit() => new(_slotsByBitSnapshot);
        public static List<SlotDef> GetSlotsByPriority() => new(_slotsByPrioritySnapshot);
        public static List<SlotDef> GetDeclaredSlots() => new(_declaredSnapshot);
        public static IReadOnlyList<SlotDef> GetDeclaredSlotsCached() => _declaredSnapshot;

        /// <summary>按 (Priority, Bit) 匹配 ItemPrefab（零字符串拆分、零锁）。</summary>
        internal static SlotDef? MatchPrefab(ItemPrefab prefab)
        {
            SlotDef[] defs = _slotsByPrioritySnapshot;
            if (defs.Length == 0) { return null; }

            Identifier prefabId = prefab.Identifier;
            var prefabTags = prefab.Tags;

            for (int i = 0; i < defs.Length; i++)
            {
                SlotDef def = defs[i];

                Identifier[] ids = def.PrefabIds;
                for (int j = 0; j < ids.Length; j++)
                {
                    if (prefabId == ids[j]) { return def; }
                }

                Identifier[] tagIds = def.TagIds;
                if (tagIds.Length > 0 && prefabTags is not null)
                {
                    for (int j = 0; j < tagIds.Length; j++)
                    {
                        if (prefabTags.Contains(tagIds[j])) { return def; }
                    }
                }
            }
            return null;
        }

        /// <summary>兼容旧接口：按 (Priority, Bit) 匹配 identifier/tags 字符串列表。</summary>
        public static SlotDef? Match(string? identifier, IList<string>? tags)
        {
            SlotDef[] defs = _slotsByPrioritySnapshot;
            for (int i = 0; i < defs.Length; i++)
            {
                SlotDef def = defs[i];
                if (def.Identifiers is { Length: > 0 } && !string.IsNullOrEmpty(identifier))
                {
                    for (int j = 0; j < def.Identifiers.Length; j++)
                    {
                        if (string.Equals(identifier, def.Identifiers[j], StringComparison.OrdinalIgnoreCase)) { return def; }
                    }
                }
                if (def.Tags is { Length: > 0 } && tags is { Count: > 0 })
                {
                    for (int t = 0; t < tags.Count; t++)
                    {
                        for (int j = 0; j < def.Tags.Length; j++)
                        {
                            if (string.Equals(tags[t], def.Tags[j], StringComparison.OrdinalIgnoreCase)) { return def; }
                        }
                    }
                }
            }
            return null;
        }

        public static IEnumerable<int> BitsOf(int mask)
        {
            for (int i = 0; i < 31; i++)
            {
                int bit = 1 << i;
                if ((mask & bit) != 0) { yield return bit; }
            }
        }

        public static bool IsFromName(string s, int fromMask)
        {
            foreach (int bit in BitsOf(fromMask))
            {
                string? name = Enum.GetName(typeof(InvSlotType), (InvSlotType)bit);
                if (string.IsNullOrEmpty(name)) { name = bit.ToString(); }
                if (string.Equals(s, name, StringComparison.OrdinalIgnoreCase)) { return true; }
            }
            return false;
        }

        internal static bool MatchesFromName(string s, SlotDef def)
        {
            string[] names = def.FromSlotNames;
            for (int i = 0; i < names.Length; i++)
            {
                if (string.Equals(s, names[i], StringComparison.OrdinalIgnoreCase)) { return true; }
            }
            return false;
        }

        private static void CheckDebugFile()
        {
            if (debugFileChecked) { return; }
            debugFileChecked = true;
            try
            {
                string p = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "dda_debug.txt");
                if (File.Exists(p)) { DebugMode = true; }
            }
            catch { }
        }

        public static void Log(string msg)
        {
            try
            {
                DebugConsole.NewMessage("[DeepSlotExpanded] " + msg);
                return;
            }
            catch { }
            try { Console.WriteLine("[DeepSlotExpanded] " + msg); } catch { }
        }

        /// <summary>Warnings bypass the ModuleMonitor startup filter and stay visible in the console.</summary>
        public static void Warn(string msg)
        {
            try
            {
                DebugConsole.AddWarning("[DeepSlotExpanded] " + msg);
                return;
            }
            catch { }
            try { Console.WriteLine("[DeepSlotExpanded] WARNING: " + msg); } catch { }
        }

        public static void LogDebug(string msg)
        {
            CheckDebugFile();
            if (!DebugMode) { return; }
            Log(msg);
        }

        public static void DiagLog(string msg)
        {
            CheckDebugFile();
            if (!DebugMode) { return; }
            try
            {
                string path = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "dda_layout_diag.txt");
                File.AppendAllText(path, DateTime.Now.ToString("HH:mm:ss.fff") + " " + msg + Environment.NewLine);
            }
            catch { }
        }
    }

    /// <summary>
    /// XML 槽位声明发现：扫描所有已启用内容包根目录的 DeepSlotExpandedSlots.xml，注册 &lt;Slot&gt; 声明。
    /// </summary>
    public static class SlotXmlDiscovery
    {
        public const string FileName = "DeepSlotExpandedSlots.xml";

        public static void ScanEnabledPackages()
        {
            try
            {
                int total = 0;
                foreach (var pkg in ContentPackageManager.EnabledPackages.Regular)
                {
                    string? dir = pkg?.Dir;
                    if (string.IsNullOrEmpty(dir)) { continue; }
                    string path = Path.Combine(dir, FileName);
                    if (!File.Exists(path)) { continue; }

                    int loaded = 0;
                    try
                    {
                        var doc = XDocument.Load(path);
                        var root = doc.Root;
                        if (root is null || root.Name.LocalName != "DeepSlotExpandeds")
                        {
                            SlotRegistry.LogDebug("[发现] " + path + " 根元素不是 <DeepSlotExpandeds>，跳过");
                            continue;
                        }
                        foreach (var el in root.Elements("Slot"))
                        {
                            if (!int.TryParse((string?)el.Attribute("bit"), out int bit))
                            {
                                SlotRegistry.Warn("[发现] " + path + " 中 bit 属性非法，跳过一条");
                                continue;
                            }
                            string[] tags = SplitCsv((string?)el.Attribute("tags"));
                            string[] identifiers = SplitCsv((string?)el.Attribute("identifiers"));
                            if (tags.Length == 0 && identifiers.Length == 0)
                            {
                                SlotRegistry.Warn("[发现] " + path + " 中 bit=" + bit + " 既无 tags 也无 identifiers，跳过");
                                continue;
                            }
                            string? fromStr = (string?)el.Attribute("from");
                            int fromMask = string.IsNullOrEmpty(fromStr)
                                ? (int)InvSlotType.OuterClothes
                                : ParseMask(fromStr);
                            if (fromMask == 0) { fromMask = (int)InvSlotType.OuterClothes; }

                            _ = int.TryParse((string?)el.Attribute("priority") ?? "0", out int priority);
                            if (!int.TryParse((string?)el.Attribute("row") ?? "1", out int row)) { row = 1; }
                            if (!int.TryParse((string?)el.Attribute("col") ?? "0", out int col)) { col = 0; }
                            if (!int.TryParse((string?)el.Attribute("yoff") ?? "0", out int yoff)) { yoff = 0; }
                            string? alignStr = (string?)el.Attribute("align");
                            string? align = string.IsNullOrWhiteSpace(alignStr) ? null : alignStr.Trim();
                            string id = (string?)el.Attribute("id") ?? ("bit" + bit);

                            if (SlotRegistry.Register(new SlotDef
                            {
                                Bit = bit,
                                Id = id,
                                Tags = tags.Length > 0 ? tags : null,
                                Identifiers = identifiers.Length > 0 ? identifiers : null,
                                FromMask = fromMask,
                                Priority = priority,
                                Row = row,
                                Col = col,
                                YOff = yoff,
                                Align = align,
                            }))
                            {
                                loaded++;
                            }
                        }
                    }
                    catch (Exception e)
                    {
                        SlotRegistry.Warn("[发现] 解析失败 " + path + ": " + e.Message);
                        continue;
                    }
                    if (loaded > 0)
                    {
                        SlotRegistry.Log("[发现] 已从 " + (pkg?.Name ?? dir) + " 加载 " + loaded + " 条槽位声明");
                        total += loaded;
                    }
                }
                if (total > 0) { SlotRegistry.Log("[发现] XML 扫描完成，共加载 " + total + " 条外部声明"); }
            }
            catch (Exception e)
            {
                SlotRegistry.Warn("[发现] 扫描启用包失败: " + e);
            }
        }

        private static string[] SplitCsv(string? raw)
        {
            if (string.IsNullOrWhiteSpace(raw)) { return Array.Empty<string>(); }
            return raw.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        }

        public static int ParseMask(string s)
        {
            int mask = 0;
            string[] parts = s.Split('|', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
            for (int i = 0; i < parts.Length; i++)
            {
                if (int.TryParse(parts[i], out int num))
                {
                    mask |= num;
                    continue;
                }
                if (Enum.TryParse<InvSlotType>(parts[i], ignoreCase: true, out InvSlotType v))
                {
                    mask |= (int)v;
                }
            }
            return mask;
        }
    }

    public static class DeepSlotExpandedPlugin
    {
        private static bool mismatchDiagLogged;

        // O(1) Prefab 匹配缓存（key = ItemPrefab.UintIdentifier），仅存储命中的 Prefab -> SlotDef，
        // 避免存储无匹配的普通物品并在 ItemCtorPostfix 中实现 ~3ns 零分配短路。
        private static readonly Dictionary<uint, SlotDef> PrefabMatchCache = new();
        private static volatile bool _prefabCacheWarmed;
        private static int _prefabCacheRev = -1;

#if CLIENT
        private sealed class InstanceLayoutState
        {
            internal Rectangle DeclaredArea;
            internal bool HasDeclaredArea;
            internal int MinBottomCustomSlotTop;
            internal bool HasBottomCustomSlot;
        }

        // 每实例隔离的布局状态，防止 G 互动双面板并存时静态字段互踩（ClearRound 清空防 ALC 泄漏）
        private static readonly ConditionalWeakTable<CharacterInventory, InstanceLayoutState> InstanceStates = new();

        // SetSlotPositions Prefix -> Finalizer 零分配暂存表（按线程隔离，仅记录被临时替换为 HealthInterface 的槽索引与原值）
        [ThreadStatic]
        private static (int Index, InvSlotType Original)[]? _swapScratch;

        private static int c_slotW = 80;
        private static int c_slotH = 80;
        private static int c_spacing = 5;
        private static bool c_metricsLocked;
        private static readonly object SlotIconsLock = new();
        private static volatile bool slotIconsDone;
        private static readonly List<(Dictionary<InvSlotType, Sprite> Icons, InvSlotType Key, Sprite Icon, bool Owned)> installedIcons = new();

        // 原生整合原 Lua/Scripts/PeachTechnology/DdaRefreshUI.lua：
        // 角色切换后延时 0.1s 强制 CreateSlots()，确保新槽拥有完整 VisualSlot，零 Lua 每帧开销。
        private const double UiRefreshDelaySeconds = 0.1;
        private static Character? _lastControlled;
        private static double _pendingCreateSlotsTime;
#endif

        internal static void Init(Harmony harmony)
        {
            SlotXmlDiscovery.ScanEnabledPackages();
            PatchShared(harmony);
#if CLIENT
            PatchClientOnly(harmony);
#endif
        }

        /// <summary>在 OnContentLoaded / RoundStarted 时预热 Prefab -> SlotDef O(1) 缓存。</summary>
        internal static void WarmPrefabCache()
        {
            int rev = SlotRegistry.Revision;
            if (!SlotRegistry.HasSlots)
            {
                PrefabMatchCache.Clear();
                _prefabCacheRev = rev;
                _prefabCacheWarmed = true;
                return;
            }

            PrefabMatchCache.Clear();
            foreach (ItemPrefab prefab in ItemPrefab.Prefabs)
            {
                if (SlotRegistry.MatchPrefab(prefab) is { } matched)
                {
                    PrefabMatchCache[prefab.UintIdentifier] = matched;
                }
            }
            _prefabCacheRev = rev;
            _prefabCacheWarmed = true;
        }

        internal static void ClearPrefabCache()
        {
            PrefabMatchCache.Clear();
            _prefabCacheRev = -1;
            _prefabCacheWarmed = false;
        }

        internal static void ClearRound()
        {
            mismatchDiagLogged = false;
#if CLIENT
            ResetAfflictionIconLift();
            RemoveSlotIcons();
            c_metricsLocked = false;
            InstanceStates.Clear();
            _lastControlled = null;
            _pendingCreateSlotsTime = 0.0;
#endif
        }

#if CLIENT
        /// <summary>
        /// 替代原 Lua/Scripts/PeachTechnology/DdaRefreshUI.lua：
        /// 由 PluginOnPostUpdateDelegate 驱动（仅 1 次引用比较），当本地控制角色变化时
        /// 延时 0.1 秒调用一次 CreateSlots()，确保所有自定义槽拥有 VisualSlot 且布局完整。
        /// </summary>
        internal static void UpdateClient(float deltaTime)
        {
            if (!SlotRegistry.HasSlots) { return; }

            Character? current = Character.Controlled;
            if (current is null)
            {
                _lastControlled = null;
                _pendingCreateSlotsTime = 0.0;
                return;
            }

            if (!ReferenceEquals(current, _lastControlled))
            {
                _lastControlled = current;
                _pendingCreateSlotsTime = Timing.TotalTime + UiRefreshDelaySeconds;
                EnsureSlotIcons();
                if (current.Inventory is { } existingInv &&
                    existingInv.CurrentLayout == CharacterInventory.Layout.Default &&
                    InstanceStates.TryGetValue(existingInv, out InstanceLayoutState? existingState))
                {
                    SyncAfflictionIconLift(current, existingState);
                }
                return;
            }

            if (_pendingCreateSlotsTime > 0.0 && Timing.TotalTime >= _pendingCreateSlotsTime)
            {
                _pendingCreateSlotsTime = 0.0;
                if (!current.Removed && current.Inventory is { } inv)
                {
                    EnsureSlotIcons();
                    inv.CreateSlots();
                }
            }
        }
#endif

        // ===================== 客户端+服务端共用的补丁 =====================

        private static void PatchShared(Harmony harmony)
        {
            // 1) CharacterInventory.ParseSlotTypes: 按注册表追加自定义槽位
            MethodInfo? parse = FindMethodByName(typeof(CharacterInventory), "ParseSlotTypes");
            if (parse is not null)
            {
                harmony.Patch(parse, postfix: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(ParseSlotTypesPostfix)));
            }

            // 2) Item 主构造函数（首参数为 Rectangle）: 命中声明的物品槽位迁移
            ConstructorInfo? ctor = typeof(Item)
                .GetConstructors(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic)
                .FirstOrDefault(static c =>
                {
                    ParameterInfo[] p = c.GetParameters();
                    return p.Length == 5 && p[0].ParameterType == typeof(Rectangle);
                });
            if (ctor is not null)
            {
                harmony.Patch(ctor, postfix: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(ItemCtorPostfix)));
            }

            // 3) AI 槽位识别补丁（HasEquippedItem + GetEquippedItem）
            MethodInfo? hasEquippedItem = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.HasEquippedItem),
                [typeof(Item), typeof(InvSlotType?), typeof(Func<InvSlotType, bool>)]);
            if (hasEquippedItem is not null)
            {
                harmony.Patch(hasEquippedItem, prefix: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(HasEquippedItemPrefix)));
            }

            MethodInfo? getEquippedItem = AccessTools.DeclaredMethod(typeof(Character), nameof(Character.GetEquippedItem),
                [typeof(Identifier), typeof(InvSlotType?)]);
            if (getEquippedItem is not null)
            {
                harmony.Patch(getEquippedItem, prefix: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(GetEquippedItemPrefix)));
            }

            if (hasEquippedItem is not null && getEquippedItem is not null)
            {
                SlotRegistry.Log("AI 槽位识别补丁已应用 (HasEquippedItem + GetEquippedItem)");
            }

            // 4) Inventory.SharedRead 越界防护（双端）
            MethodInfo? sharedRead = AccessTools.Method(typeof(Inventory), "SharedRead");
            if (sharedRead is not null)
            {
                harmony.Patch(sharedRead, prefix: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(SharedReadPrefix)));
                SlotRegistry.Log("物品栏同步容错补丁已应用 (Inventory.SharedRead)");
            }
        }

        // ===================== 仅客户端的补丁（服务端无 UI） =====================

#if CLIENT
        private static void PatchClientOnly(Harmony harmony)
        {
            Type ciType = typeof(CharacterInventory);

            MethodInfo? ssp = FindMethodByName(ciType, "SetSlotPositions");
            MethodInfo? hide = AccessTools.DeclaredMethod(ciType, nameof(CharacterInventory.HideSlot), [typeof(int)]);
            MethodInfo? cbf = FindMethodByName(ciType, "CalculateBackgroundFrame");
            MethodInfo? createSlots = AccessTools.DeclaredMethod(ciType, nameof(CharacterInventory.CreateSlots), Type.EmptyTypes);

            PatchTranspiler(harmony, ssp);
            PatchTranspiler(harmony, hide);

            // SetSlotPositions：Prefix 临时隔离声明槽计数，Finalizer 保证必然恢复类型并应用声明槽布局
            if (ssp is not null)
            {
                harmony.Patch(ssp,
                    prefix: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(SetSlotPositionsLayoutPrefix)),
                    finalizer: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(SetSlotPositionsLayoutFinalizer)));
            }

            // CreateSlots：仅挂 CharacterInventory.CreateSlots（不再拦截普通储物箱/柜子的 Inventory.CreateSlots）
            if (createSlots is not null)
            {
                harmony.Patch(createSlots, postfix: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(CreateSlotsPostfix)));
            }

            // CalculateBackgroundFrame：重算背景框后并入声明槽区域
            if (cbf is not null)
            {
                harmony.Patch(cbf, postfix: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(CalculateBackgroundFramePostfix)));
            }

            // HideSlot：兜底防止声明槽被误隐藏
            if (hide is not null)
            {
                harmony.Patch(hide, postfix: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(HideSlotPostfix)));
            }

            // SetSlotPositions 内编译器生成的 <>c 静态 lambda 中的 504 掩码替换
            foreach (Type nt in ciType.GetNestedTypes(BindingFlags.Public | BindingFlags.NonPublic))
            {
                if (nt.Name != "<>c") { continue; }
                foreach (MethodInfo m in nt.GetMethods(BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic))
                {
                    if (m.Name.Contains("SetSlotPositions", StringComparison.Ordinal))
                    {
                        PatchTranspiler(harmony, m);
                        SlotRegistry.LogDebug("已补丁 lambda 方法: " + m.Name);
                    }
                }
            }

            MethodInfo? dummyChar = FindMethodByName(typeof(SubEditorScreen), "CreateDummyCharacter");
            PatchTranspiler(harmony, dummyChar);
        }

        private static void PatchTranspiler(Harmony harmony, MethodBase? method)
        {
            if (method is null) { return; }
            harmony.Patch(method, transpiler: new HarmonyMethod(typeof(DeepSlotExpandedPlugin), nameof(MaskTranspiler)));
        }

        public static IEnumerable<CodeInstruction> MaskTranspiler(IEnumerable<CodeInstruction> instructions)
        {
            var list = instructions.ToList();
            MethodInfo? maskGetter = typeof(DeepSlotExpandedPlugin).GetMethod(
                nameof(GetPersonalSlotMaskAtRuntime), BindingFlags.Public | BindingFlags.Static);
            if (maskGetter is null) { return list; }

            for (int i = 0; i < list.Count - 1; i++)
            {
                CodeInstruction code = list[i];
                CodeInstruction next = list[i + 1];
                if (code.opcode == OpCodes.Ldc_I4 && code.operand is int v && v == 504
                    && next.opcode == OpCodes.Box && next.operand is Type boxedType
                    && boxedType == typeof(InvSlotType))
                {
                    var call = new CodeInstruction(OpCodes.Call, maskGetter);
                    call.MoveLabelsFrom(code);
                    call.MoveBlocksFrom(code);
                    list[i] = call;
                }
            }
            return list;
        }

        /// <summary>无锁运行时个人装备区掩码（被 transpiler 注入原版布局代码）。</summary>
        public static int GetPersonalSlotMaskAtRuntime() =>
            FrameworkInfo.VanillaPersonalSlotsMask | SlotRegistry.AllBitsFast;

        private static void UpdateMetricsIfNeeded(CharacterInventory ci)
        {
            if (c_metricsLocked) { return; }
            if (Character.Controlled is not { } controlled || !ReferenceEquals(controlled.Inventory, ci)) { return; }

            Sprite? spr = Inventory.SlotSpriteSmall;
            if (spr is null) { return; }
            float sx = spr.size.X;
            float sy = spr.size.Y;
            if (sx <= 0f || sy <= 0f) { return; }

            float mult = Inventory.UIScale * GUI.AspectRatioAdjustment;
            c_slotW = Math.Max(1, (int)(sx * mult));
            c_slotH = Math.Max(1, (int)(sy * mult));
            c_spacing = Math.Max(1, (int)(5f * GUI.Scale));
            c_metricsLocked = true;
        }

        private static void SetSlotPositionsLayoutPrefix(CharacterInventory __instance, out int __state)
        {
            __state = 0;
            int declaredMask = SlotRegistry.DeclaredBitsFast;
            if (declaredMask == 0 || __instance is null) { return; }

            InvSlotType[]? types = __instance.SlotTypes;
            if (types is null) { return; }

            var scratch = _swapScratch ??= new (int, InvSlotType)[8];
            int count = 0;
            for (int i = 0; i < types.Length; i++)
            {
                InvSlotType t = types[i];
                if (((int)t & declaredMask) != 0)
                {
                    if (count >= scratch.Length)
                    {
                        Array.Resize(ref scratch, scratch.Length * 2);
                        _swapScratch = scratch;
                    }
                    scratch[count++] = (i, t);
                    types[i] = InvSlotType.HealthInterface;
                }
            }
            __state = count;
        }

        private static Exception? SetSlotPositionsLayoutFinalizer(CharacterInventory __instance, int __state, Exception? __exception)
        {
            if (__state > 0 && __instance?.SlotTypes is { } types && _swapScratch is { } scratch)
            {
                int restoreCount = Math.Min(__state, scratch.Length);
                for (int k = 0; k < restoreCount; k++)
                {
                    (int idx, InvSlotType orig) = scratch[k];
                    if ((uint)idx < (uint)types.Length)
                    {
                        types[idx] = orig;
                    }
                }
            }

            if (__exception is null && __instance is not null)
            {
                ApplyDeclaredSlotLayout(__instance);
            }
            return __exception;
        }

        private static void CreateSlotsPostfix(CharacterInventory __instance)
        {
            if (__instance is null) { return; }
            ApplyDeclaredSlotLayout(__instance);
        }

        private static void ApplyDeclaredSlotLayout(CharacterInventory ci)
        {
            SlotDef[] declared = SlotRegistry.DeclaredSnapshot;
            if (declared.Length == 0 || Character.Controlled is null) { return; }

            InvSlotType[]? types = ci.SlotTypes;
            Vector2[]? positions = ci.SlotPositions;
            if (types is null || positions is null) { return; }

            UpdateMetricsIfNeeded(ci);

            int len = Math.Min(types.Length, positions.Length);
            int declaredMask = SlotRegistry.DeclaredBitsFast;
            int slotW = c_slotW;
            int slotH = c_slotH;
            int spacing = c_spacing;

            VisualSlot[]? vsArr = ci.visualSlots;

            // 单次栈上扫描原版 6 个个人装备槽（Head=8, Inner=16, Outer=32, Headset=64, Card=128, Bag=256）：
            // 零 Dictionary、零 List、零装箱、零反射！
            float maxY = float.MinValue;
            float minX = float.MaxValue;
            int boxW = slotW;
            int boxH = slotH;

            // 6 个原版个人槽的 X/Y 与已收集标记（按位索引 0..5 对应 8,16,32,64,128,256）
            Span<float> vColX = stackalloc float[6];
            Span<float> vColY = stackalloc float[6];
            int vColMask = 0;

            Span<float> xs = stackalloc float[16];
            int xsCount = 0;

            for (int i = 0; i < len; i++)
            {
                int v = (int)types[i];
                if ((v & FrameworkInfo.VanillaPersonalSlotsMask) == 0) { continue; }

                Vector2 p = positions[i];
                if (p.X < minX) { minX = p.X; }
                if (p.Y > maxY) { maxY = p.Y; }

                int slotIdx = VanillaPersonalSlotIndex(v);
                if (slotIdx >= 0 && (vColMask & (1 << slotIdx)) == 0)
                {
                    vColMask |= 1 << slotIdx;
                    vColX[slotIdx] = p.X;
                    vColY[slotIdx] = p.Y;
                }

                if (xsCount < xs.Length) { xs[xsCount++] = p.X; }

                if (vsArr is not null && (uint)i < (uint)vsArr.Length && vsArr[i] is { } vs)
                {
                    int w = vs.Rect.Width;
                    int h = vs.Rect.Height;
                    if (w > 0 && w < boxW) { boxW = w; }
                    if (h > 0 && h < boxH) { boxH = h; }
                }
            }

            // 原版槽位坐标尚未初始化（回合构建早期）直接跳过
            if (maxY <= 0f) { return; }

            Rectangle vanillaArea = ci.personalSlotArea;
            int firstRowBottom = maxY > -1e8f ? (int)(maxY + slotH) : (vanillaArea.Y + vanillaArea.Height);
            int gridLeft = minX < 1e8f ? (int)minX : vanillaArea.X;

            // 插入排序 6~12 个 X 坐标求最小正步距（栈上零分配）
            for (int a = 1; a < xsCount; a++)
            {
                float key = xs[a];
                int b = a - 1;
                while (b >= 0 && xs[b] > key)
                {
                    xs[b + 1] = xs[b];
                    b--;
                }
                xs[b + 1] = key;
            }

            int stepW = 0;
            for (int a = 1; a < xsCount; a++)
            {
                float d = xs[a] - xs[a - 1];
                if (d > 0.5f && (stepW == 0 || d < stepW)) { stepW = (int)d; }
            }
            if (stepW == 0) { stepW = slotW + spacing; }
            int sp = stepW > boxW ? (stepW - boxW) : spacing;

            if (boxW > 0 && boxH > 0 && (boxW != c_slotW || boxH != c_slotH))
            {
                c_slotW = boxW;
                c_slotH = boxH;
            }
            int pad = sp / 2 + 1;

            bool hasCard = (vColMask & (1 << 4)) != 0; // Card = 128 -> idx 4
            int cardX = hasCard ? (int)vColX[4] : 0;
            int cardY = hasCard ? (int)vColY[4] : 0;

            // 布局方向检测：Headset(idx 3) 在 Card(idx 4) 右侧 -> 个人槽行向右增长 -> colDir = -1
            int colDir = (hasCard && (vColMask & (1 << 3)) != 0 && vColX[3] > vColX[4]) ? -1 : 1;

            int halfScreenH = GameMain.GraphicsHeight / 2;

            // 覆写所有声明槽的位置、VisualSlot 矩形、交互矩形、展开方向，并同步累加并集区域
            int vax = vanillaArea.X;
            int ux = vax;
            int uy = vanillaArea.Y;
            int ur = ux + vanillaArea.Width;
            int ub = uy + vanillaArea.Height;
            bool hasU = ur > ux && ub > uy;
            int minBottomCustomTop = int.MaxValue;

            for (int i = 0; i < len; i++)
            {
                int bit = (int)types[i] & declaredMask;
                if (bit == 0) { continue; }

                SlotDef? def = FindDeclaredByBit(declared, bit);
                if (def is null) { continue; }

                int row = Math.Max(0, def.Row);
                int col = def.Col;
                int yoff = def.YOff;
                int px, py;

                int alignIdx = def.AlignMask != 0 ? VanillaPersonalSlotIndex(def.AlignMask) : -1;
                if (alignIdx >= 0 && (vColMask & (1 << alignIdx)) != 0)
                {
                    px = (int)vColX[alignIdx] + col * colDir * stepW;
                    py = row <= 0
                        ? ((int)vColY[alignIdx] + yoff)
                        : (hasCard
                            ? (cardY - row * (boxH + sp) - 7 * sp + yoff)
                            : (firstRowBottom + sp + (row - 1) * (boxH + sp) + yoff));
                }
                else if (hasCard)
                {
                    px = cardX + col * colDir * stepW;
                    py = cardY - row * (boxH + sp) - 7 * sp + yoff;
                }
                else
                {
                    px = gridLeft + col * stepW;
                    py = firstRowBottom + sp + (row - 1) * (boxH + sp) + yoff;
                }

                positions[i] = new Vector2(px, py);

                int subDir = Math.Sign(halfScreenH - (py + boxH / 2));
                if (subDir < 0 && py < minBottomCustomTop)
                {
                    minBottomCustomTop = py;
                }

                if (vsArr is not null && (uint)i < (uint)vsArr.Length && vsArr[i] is { } vs)
                {
                    vs.Rect = new Rectangle(px, py, boxW, boxH);
                    vs.InteractRect = new Rectangle(px - pad, py - pad, boxW + 2 * pad, boxH + 2 * pad);
                    vs.SubInventoryDir = subDir;
                }

                if (!hasU)
                {
                    ux = px; uy = py; ur = px + boxW; ub = py + boxH;
                    hasU = true;
                }
                else
                {
                    if (px < ux) { ux = px; }
                    if (py < uy) { uy = py; }
                    if (px + boxW > ur) { ur = px + boxW; }
                    if (py + boxH > ub) { ub = py + boxH; }
                }
            }

            if (!hasU) { return; }

            Rectangle fullUnion = new(ux, uy, ur - ux, ub - uy);
            InstanceLayoutState state = InstanceStates.GetOrCreateValue(ci);
            state.DeclaredArea = fullUnion;
            state.HasDeclaredArea = true;
            state.HasBottomCustomSlot = minBottomCustomTop < int.MaxValue;
            state.MinBottomCustomSlotTop = minBottomCustomTop;

            int writeUX = Math.Max(ux, vax);
            ci.personalSlotArea = new Rectangle(writeUX, uy, ur - writeUX, ub - uy);
            ExpandFrame(ci);
            EnsureSlotIcons();

            if (ci.CurrentLayout == CharacterInventory.Layout.Default &&
                Character.Controlled is { } controlled &&
                ReferenceEquals(controlled.Inventory, ci))
            {
                SyncAfflictionIconLift(controlled, state);
            }
        }

        /// <summary>
        /// 将右下角 HUD 伤病图标行（主栏 + 折叠溢出栏）整体上移至自定义槽位及其顶部绿条（EquipButtonRect）之上，
        /// 仅修改 RectTransform.AbsoluteOffset（与原版 UpdateHUD 每帧写入的 ScreenSpaceOffset 正交且幂等），
        /// 零分配、零反射、自适应分辨率/UI 缩放与多行自定义槽位。
        /// </summary>
        private static void SyncAfflictionIconLift(Character character, InstanceLayoutState state)
        {
            if (character.CharacterHealth is not { } health) { return; }
            GUIComponent? mainContainer = health.afflictionIconContainer;
            GUIComponent? hiddenContainer = health.hiddenAfflictionIconContainer;
            if (mainContainer?.RectTransform is not { } mainRt) { return; }

            int liftY = 0;
            if (state.HasBottomCustomSlot)
            {
                // 精确复用原版 Inventory.VisualSlot.EquipButtonRect (SubInventoryDir == -1) 顶边公式：
                // equipTop = slotTop - 15 * Inventory.UIScale - sizeY * 0.5f
                float equipIndicatorH = Inventory.UnequippedIndicator is { } ind
                    ? ind.size.Y * Inventory.UIScale
                    : 14f * Inventory.UIScale;
                int equipTop = state.MinBottomCustomSlotTop
                    - (int)MathF.Ceiling(15f * Inventory.UIScale + equipIndicatorH * 0.5f);

                // 标准 HUD 间距 + 3px 缩放余量，为重伤脉冲放大/外发光留出清爽呼吸空间
                int gap = HUDLayoutSettings.Padding + GUI.IntScale(3);
                int desiredBottom = equipTop - gap;

                // 反推不含本插件偏移与 ShouldLockHud 偏移的原版基准底边（确保重复调用 100% 幂等）
                int baseBottom = mainRt.Rect.Bottom - mainRt.AbsoluteOffset.Y - mainRt.ScreenSpaceOffset.Y;
                if (desiredBottom < baseBottom)
                {
                    liftY = baseBottom - desiredBottom;
                    int baseTop = baseBottom - mainRt.Rect.Height;
                    int maxLift = Math.Max(0, baseTop - HUDLayoutSettings.ButtonAreaTop.Bottom - HUDLayoutSettings.Padding);
                    if (liftY > maxLift) { liftY = maxLift; }
                }
            }

            Point targetOffset = new(0, -liftY);
            if (mainRt.AbsoluteOffset != targetOffset)
            {
                mainRt.AbsoluteOffset = targetOffset;
                if (mainContainer is GUILayoutGroup mainGroup)
                {
                    mainGroup.NeedsToRecalculate = true;
                }
            }

            if (hiddenContainer?.RectTransform is { } hiddenRt && hiddenRt.AbsoluteOffset != targetOffset)
            {
                hiddenRt.AbsoluteOffset = targetOffset;
                if (hiddenContainer is GUILayoutGroup hiddenGroup)
                {
                    hiddenGroup.NeedsToRecalculate = true;
                }
            }
        }

        private static void ResetAfflictionIconLift()
        {
            foreach (Character c in Character.CharacterList)
            {
                if (c?.CharacterHealth is not { } health) { continue; }
                if (health.afflictionIconContainer?.RectTransform is { } mainRt && mainRt.AbsoluteOffset != Point.Zero)
                {
                    mainRt.AbsoluteOffset = Point.Zero;
                    if (health.afflictionIconContainer is GUILayoutGroup mainGroup)
                    {
                        mainGroup.NeedsToRecalculate = true;
                    }
                }
                if (health.hiddenAfflictionIconContainer?.RectTransform is { } hiddenRt && hiddenRt.AbsoluteOffset != Point.Zero)
                {
                    hiddenRt.AbsoluteOffset = Point.Zero;
                    if (health.hiddenAfflictionIconContainer is GUILayoutGroup hiddenGroup)
                    {
                        hiddenGroup.NeedsToRecalculate = true;
                    }
                }
            }
        }

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        private static int VanillaPersonalSlotIndex(int bit) => bit switch
        {
            8 => 0,   // Head
            16 => 1,  // InnerClothes
            32 => 2,  // OuterClothes
            64 => 3,  // Headset
            128 => 4, // Card
            256 => 5, // Bag
            _ => -1,
        };

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        private static SlotDef? FindDeclaredByBit(SlotDef[] declared, int bit)
        {
            for (int i = 0; i < declared.Length; i++)
            {
                if (declared[i].Bit == bit) { return declared[i]; }
            }
            return null;
        }

        private static void EnsureSlotIcons()
        {
            if (slotIconsDone) { return; }
            lock (SlotIconsLock)
            {
                if (slotIconsDone) { return; }
                var icons = CharacterInventory.LimbSlotIcons;
                if (icons is null || icons.Count == 0) { return; }

                Sprite? fallback = null;
                foreach (Sprite s in icons.Values)
                {
                    fallback = s;
                    break;
                }
                if (fallback is null) { return; }

                string uiDir = Path.Combine(DeepDivingArmory.Plugin.Package.Dir, "UI");
                SlotDef[] declared = SlotRegistry.DeclaredSnapshot;
                for (int i = 0; i < declared.Length; i++)
                {
                    SlotDef slot = declared[i];
                    InvSlotType key = (InvSlotType)slot.Bit;
                    if (icons.ContainsKey(key)) { continue; }

                    string file = "slot_" + slot.Id + ".png";
                    string path = Path.Combine(uiDir, "SlotIcon", file);
                    if (!File.Exists(path)) { path = Path.Combine(uiDir, file); }
                    bool owned = File.Exists(path);
                    Sprite sprite = owned ? new Sprite(path, sourceRectangle: null) : fallback;
                    if (icons.TryAdd(key, sprite))
                    {
                        installedIcons.Add((icons, key, sprite, owned));
                    }
                    else if (owned)
                    {
                        sprite.Remove();
                    }
                }
                slotIconsDone = true;
            }
        }

        internal static void RemoveSlotIcons()
        {
            lock (SlotIconsLock)
            {
                for (int i = 0; i < installedIcons.Count; i++)
                {
                    var (icons, key, icon, owned) = installedIcons[i];
                    if (icons.TryGetValue(key, out Sprite? current) && ReferenceEquals(current, icon))
                    {
                        icons.Remove(key);
                    }
                    if (owned) { icon.Remove(); }
                }
                installedIcons.Clear();
                slotIconsDone = false;
            }
        }

        private static void CalculateBackgroundFramePostfix(CharacterInventory __instance)
        {
            if (__instance is null || Character.Controlled is null) { return; }
            ExpandFrame(__instance);
        }

        private static void ExpandFrame(CharacterInventory ci)
        {
            if (!InstanceStates.TryGetValue(ci, out InstanceLayoutState? state) ||
                !state.HasDeclaredArea || state.DeclaredArea.Height <= 0)
            {
                return;
            }

            Rectangle declared = state.DeclaredArea;
            Rectangle oldFrame = ci.BackgroundFrame;
            if (oldFrame.Left <= declared.Left &&
                oldFrame.Top <= declared.Top &&
                oldFrame.Right >= declared.Right &&
                oldFrame.Bottom >= declared.Bottom)
            {
                return;
            }

            int nx = Math.Min(oldFrame.Left, declared.Left);
            int ny = Math.Min(oldFrame.Top, declared.Top);
            int nr = Math.Max(oldFrame.Right, declared.Right);
            int nb = Math.Max(oldFrame.Bottom, declared.Bottom);
            if (nr > nx && nb > ny)
            {
                ci.BackgroundFrame = new Rectangle(nx, ny, nr - nx, nb - ny);
            }
        }

        private static void HideSlotPostfix(CharacterInventory __instance, int i, ref bool __result)
        {
            if (!__result || __instance is null || Character.Controlled is null) { return; }
            int all = SlotRegistry.AllBitsFast;
            if (all == 0) { return; }
            InvSlotType[]? types = __instance.SlotTypes;
            if (types is null || (uint)i >= (uint)types.Length) { return; }
            if (((int)types[i] & all) != 0)
            {
                __result = false;
            }
        }
#endif

        // ===================== 双端前缀/后缀实现 =====================

        private static MethodInfo? FindMethodByName(Type t, string name)
        {
            MethodInfo[] methods = t.GetMethods(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static);
            for (int i = 0; i < methods.Length; i++)
            {
                if (methods[i].Name == name) { return methods[i]; }
            }
            return null;
        }

        public static bool SharedReadPrefix(
            Inventory __instance,
            Barotrauma.Networking.IReadMessage msg,
            List<ushort>[] receivedItemIds,
            out bool readyToApply)
        {
            byte start = msg.ReadByte();
            byte end = msg.ReadByte();
            if (start == 0)
            {
                Array.Clear(receivedItemIds, 0, receivedItemIds.Length);
            }
            for (int j = start; j < end; j++)
            {
                int itemCount = msg.ReadRangedInteger(0, 63);
                var newItemIds = new List<ushort>(itemCount);
                for (int k = 0; k < itemCount; k++)
                {
                    newItemIds.Add(msg.ReadUInt16());
                }
                if (j < receivedItemIds.Length)
                {
                    receivedItemIds[j] = newItemIds;
                }
                else if (!mismatchDiagLogged)
                {
                    mismatchDiagLogged = true;
                    SlotRegistry.Log("[同步] 物品栏状态槽位区间超出本地容量: 本地槽位数=" + receivedItemIds.Length
                        + " 消息区间=[" + start + "," + end + ") 实例=" + (__instance?.GetType().Name ?? "null")
                        + " (超界槽位已忽略并继续消费消息字节; 请确认双端启用同一份槽位声明)");
                }
            }

            bool allReady = true;
            for (int i = 0; i < receivedItemIds.Length; i++)
            {
                if (receivedItemIds[i] is null)
                {
                    allReady = false;
                    break;
                }
            }
            readyToApply = allReady;
            return false;
        }

        private static void HasEquippedItemPrefix(ref InvSlotType? slotType) => NormalizeSlotMask(ref slotType);
        private static void GetEquippedItemPrefix(ref InvSlotType? slotType) => NormalizeSlotMask(ref slotType);

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        private static void NormalizeSlotMask(ref InvSlotType? slotType)
        {
            if (!slotType.HasValue) { return; }
            int all = SlotRegistry.AllBitsFast;
            if (all == 0) { return; }
            int v = (int)slotType.Value;
            if ((v & (int)InvSlotType.OuterClothes) != 0 && (v & all) != all)
            {
                slotType = (InvSlotType)(v | all);
            }
        }

        private static void ParseSlotTypesPostfix(ref string[]? __result)
        {
            if (__result is null || __result.Length == 0) { return; }
            SlotDef[] defs = SlotRegistry.SlotsByBitSnapshot;
            if (defs.Length == 0) { return; }

            List<string>? list = null;
            for (int d = 0; d < defs.Length; d++)
            {
                SlotDef def = defs[d];
                bool hasBit = false;
                bool hasFrom = false;
                for (int i = 0; i < __result.Length; i++)
                {
                    string? raw = __result[i];
                    if (string.IsNullOrEmpty(raw)) { continue; }
                    string t = raw.Trim();
                    if (t.Equals(def.BitString, StringComparison.OrdinalIgnoreCase))
                    {
                        hasBit = true;
                    }
                    else if (SlotRegistry.MatchesFromName(t, def))
                    {
                        hasFrom = true;
                    }
                    if (hasBit && hasFrom) { break; }
                }
                if (hasFrom && !hasBit)
                {
                    list ??= new List<string>(__result.Length + defs.Length);
                    if (list.Count == 0) { list.AddRange(__result); }
                    list.Add(def.BitString);
                }
            }

            if (list is not null)
            {
                __result = list.ToArray();
            }
        }

        private static void ItemCtorPostfix(Item __instance)
        {
            if (!SlotRegistry.HasSlots || __instance?.Prefab is not { } prefab) { return; }

            SlotDef? def;
            if (_prefabCacheWarmed && _prefabCacheRev == SlotRegistry.Revision)
            {
                // O(1) 零分配快路径：99% 普通物品直接在此返回（~3 ns）
                if (!PrefabMatchCache.TryGetValue(prefab.UintIdentifier, out def))
                {
                    return;
                }
            }
            else
            {
                // 预热前（极早期构造）懒匹配
                def = SlotRegistry.MatchPrefab(prefab);
                if (def is null) { return; }
            }

            InvSlotType targetSlot = (InvSlotType)def.Bit;
            InvSlotType[] fromSlots = def.FromSlotTypes;
            if (fromSlots.Length == 0) { return; }

            var comps = __instance.Components;
            for (int c = 0; c < comps.Count; c++)
            {
                if (comps[c] is not Pickable pickable) { continue; }

                var allowed = pickable.AllowedSlots;
                bool needsChange = false;
                for (int f = 0; f < fromSlots.Length; f++)
                {
                    if (allowed.Contains(fromSlots[f]))
                    {
                        needsChange = true;
                        break;
                    }
                }
                if (!needsChange) { continue; }

                var updated = new List<InvSlotType>(allowed.Count);
                bool hasTarget = false;
                for (int a = 0; a < allowed.Count; a++)
                {
                    InvSlotType s = allowed[a];
                    bool isFrom = false;
                    for (int f = 0; f < fromSlots.Length; f++)
                    {
                        if (s == fromSlots[f]) { isFrom = true; break; }
                    }
                    if (isFrom) { continue; }
                    if (s == targetSlot) { hasTarget = true; }
                    updated.Add(s);
                }
                if (!hasTarget) { updated.Add(targetSlot); }
                pickable.SetAllowedSlots(updated);
            }
        }
    }
}
