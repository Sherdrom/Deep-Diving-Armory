namespace RecyclerMerchant;

internal enum RecyclerRequestKind
{
    RequestState = 0,
    Unlock = 1,
    Collect = 2,
    Sell = 3,
    TakeImmediate = 4,
    TakeToShip = 5,
    ToggleAuto = 6,
    SellRow = 7,
    UnlockPlayer = 8,
    TakeCart = 9
}

[NetworkSerialize]
internal struct RecyclerRequest : INetSerializableStruct
{
    [NetworkSerialize] public RecyclerRequestKind Kind;
    [NetworkSerialize] public int RowIndex;
    [NetworkSerialize] public int Amount;
    // 购物车批量取出：与 Amounts 一一对应。
    [NetworkSerialize(ArrayMaxSize = 64)] public int[] RowIndices;
    [NetworkSerialize(ArrayMaxSize = 64)] public int[] Amounts;
    [NetworkSerialize] public bool ToShip;
}

internal enum RecyclerNoticeKind
{
    Unlocked = 0,
    UnlockDenied = 1,
    Collected = 2,
    Nothing = 3,
    Sold = 4,
    TakenImmediate = 5,
    TakenToShip = 6,
    NoOutpost = 7,
    NotUnlocked = 8,
    CrateFailed = 9,
    SoldRow = 10,
    SoldZeroPrice = 11,
    NothingSellable = 12,
    PlayerUnlocked = 13,
    PlayerUnlockDenied = 14
}

[NetworkSerialize]
internal struct RecyclerNotice : INetSerializableStruct
{
    [NetworkSerialize] public RecyclerNoticeKind Kind;
    [NetworkSerialize] public int Amount;
    [NetworkSerialize] public int Count;
}

[NetworkSerialize]
internal struct RecyclerStateMessage : INetSerializableStruct
{
    [NetworkSerialize] public bool Unlocked;
    [NetworkSerialize] public bool AutoCollectEnabled;
    [NetworkSerialize] public bool PlayerUnlocked;
    [NetworkSerialize(ArrayMaxSize = 1024)] public string[] PrefabIds;
    [NetworkSerialize(ArrayMaxSize = 1024)] public int[] Counts;
    [NetworkSerialize(ArrayMaxSize = 1024)] public int[] UnitPrices;
    [NetworkSerialize(ArrayMaxSize = 1024)] public float[] Conditions;
    // 每行物品的品质等级（0-3，0 为普通品质，不显示品质标签）。
    [NetworkSerialize(ArrayMaxSize = 1024)] public int[] Qualities;
    // 每行物品的 WeaponModify 改装等级（0 为未改装）。
    [NetworkSerialize(ArrayMaxSize = 1024)] public int[] WeaponModifyLevels;
    // 每行所属玩家名称；空字符串表示敌人装备池。
    [NetworkSerialize(ArrayMaxSize = 1024)] public string[] Owners;
    // 服务端因行数超过上限而截断: 客户端提示用搜索/分类缩小范围.
    [NetworkSerialize] public bool Truncated;
}

internal enum RecyclerCategory
{
    All = 0,
    Weapon = 1,
    Medical = 2,
    Material = 3,
    Equipment = 4,
    Other = 5
}

internal static class RecyclerShared
{
    internal const string NpcIdentifier = "deep_recycler";
    internal const string SsdIdentifier = "deep_ssd";
    internal const string CrateIdentifier = "deep_recycle_crate";
    internal const float AutoCollectInterval = 10f;
    internal const float InteractRange = 300f;
    // 玩家装备回收解锁费用（马克）。
    internal const int PlayerUnlockPrice = 2000;
    // 允许回收的深潜敌人 job。
    internal static readonly string[] EnemyJobIdentifiers =
    {
        "deep_medicaldoctor_enemy",
        "deep_securityofficer_enemy",
        "deep_medicaldoctor_enemy_elite",
        "deep_securityofficer_enemy_elite"
    };
    // 遗物袋：原版死亡角色 despawn 时生成的容器标签/物品。
    internal const string RelicBagTag = "despawncontainer";
    internal const string RelicBagIdentifier = "duffelbag";

    internal static bool IsRecyclerNpc(Character character)
        => character.HumanPrefab?.Identifier.Value.Equals(NpcIdentifier, StringComparison.OrdinalIgnoreCase) ?? false;

    internal static bool IsSsd(Item item)
        => item.Prefab.Identifier.Value.Equals(SsdIdentifier, StringComparison.OrdinalIgnoreCase);

    internal static RecyclerCategory GetCategory(ItemPrefab prefab)
    {
        if (prefab.Category.HasFlag(MapEntityCategory.Weapon)) { return RecyclerCategory.Weapon; }

        if (prefab.Category.HasFlag(MapEntityCategory.Medical)) { return RecyclerCategory.Medical; }
        if (prefab.Category.HasFlag(MapEntityCategory.Material)) { return RecyclerCategory.Material; }
        if (prefab.Category.HasFlag(MapEntityCategory.Equipment)) { return RecyclerCategory.Equipment; }

        return RecyclerCategory.Other;
    }

    internal static string GetCategoryTextKey(RecyclerCategory category) => category switch
    {
        RecyclerCategory.All => "deep-recycler.cat.all",
        RecyclerCategory.Weapon => "deep-recycler.cat.weapon",
        RecyclerCategory.Medical => "deep-recycler.cat.medical",
        RecyclerCategory.Material => "deep-recycler.cat.material",
        RecyclerCategory.Equipment => "deep-recycler.cat.equipment",
        _ => "deep-recycler.cat.other"
    };
}
