using System.Collections;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using Barotrauma;
using Barotrauma.Items.Components;

// Offline fixtures against the native plugin assembly, without game/UI startup.
if (args.Length != 1)
{
    Console.Error.WriteLine("Usage: MoreInformationDisplay.Tests <Unstable game directory>");
    Environment.ExitCode = 2;
    return;
}
string gameDirectory = Path.GetFullPath(args[0]);
AssemblyLoadContext.Default.Resolving += (context, name) =>
{
    string path = Path.Combine(gameDirectory, name.Name + ".dll");
    return File.Exists(path) ? context.LoadFromAssemblyPath(path) : null;
};
var magazine = (VCE_VirtualizedMagazine.VirtualizedMagazine)RuntimeHelpers.GetUninitializedObject(typeof(VCE_VirtualizedMagazine.VirtualizedMagazine));
var item = (Item)RuntimeHelpers.GetUninitializedObject(typeof(Item));
var prefab = (ItemPrefab)RuntimeHelpers.GetUninitializedObject(typeof(ItemPrefab));
Set(prefab, "tags", System.Collections.Immutable.ImmutableHashSet<Identifier>.Empty);
Set(item, "Prefab", prefab);
Set(item, "tags", new HashSet<Identifier> { new("deep_virtualmagazine") });
var components = new List<ItemComponent> { magazine };
Set(item, "components", components);
var cache = (IDictionary)Activator.CreateInstance(Field(typeof(Item), "componentsByType").FieldType);
cache[typeof(ItemContainer)] = components;
Set(item, "componentsByType", cache);
Set(magazine, "item", item);
string pluginPlatform = OperatingSystem.IsWindows() ? "Windows" : OperatingSystem.IsMacOS() ? "Mac" : "Linux";
string ddaBin = Path.GetFullPath(Environment.GetEnvironmentVariable("DdaBin") is { Length: > 0 } envBin ? envBin : "bin");
var plugin = AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(ddaBin, pluginPlatform, "Client", "Deep-Diving-ArmoryClient.dll"));
var tooltip = plugin.GetType("MoreInformationDisplay.VirtualMagazineTooltip", true);
const BindingFlags methods = BindingFlags.Static | BindingFlags.NonPublic;
var state = tooltip.GetMethod("State", methods).CreateDelegate<Func<Item, int>>();
var describe = tooltip.GetMethod("Describe", methods).CreateDelegate<Func<Item, string>>();

magazine.Load("test_standard", "test_ap", "test_standard");
int before = state(item);
string text = describe(item);
Assert(text.Contains("3/30") && text.Contains("test_standard × 2") && text.Contains("test_ap × 1"), "wrong count or composition");
Assert(text.Split('\n')[1].EndsWith("test_standard"), "wrong next round");
Assert(text.StartsWith("余弹: 3/30\n下一发: ") && text.Contains("\n弹种组成: "), "tooltip labels require removed localization keys");
Assert(magazine.LoadedCount == 3 && before == state(item), "tooltip mutated ammo");
magazine.Load("test_ap", "test_standard", "test_standard");
Assert(before != state(item), "same-count/same-top reorder did not invalidate tooltip");

var lead = (ItemPrefab)RuntimeHelpers.GetUninitializedObject(typeof(ItemPrefab));
Set(lead, "Identifier", new Identifier("556x45round"));
Set(lead, "name", (LocalizedString)"");
ItemPrefab.Prefabs.Add(lead, false);
try
{
    magazine.Load("556x45round", "556x45round", "556x45round", "556x45round_tit", "556x45round_tit", "556x45round");
    text = describe(item);
    Assert(text.Contains("下一发: 556x45round\n") && text.Contains("556x45round × 4") && text.Contains("556x45round_tit × 2"),
        "a registered round without a translation lost its identifier");
    Set(lead, "name", (LocalizedString)"5.56×45 铅制弹");
    Assert(describe(item).Contains("下一发: 5.56×45 铅制弹\n"), "a translated round lost its display name");
}
finally
{
    ItemPrefab.Prefabs.Remove(lead);
}

magazine.Load();
text = describe(item);
Assert(text.Contains("0/30") && !text.Contains("×"), "empty magazine retained old contents");
Assert(text.EndsWith("下一发: 空匣"), "empty magazine requires a removed localization key");
Assert(state(null) == 0 && describe(null) == "", "null item handling");
Set(item, "tags", new HashSet<Identifier>());
Assert(describe(item) == "", "an item without the virtual magazine tag was changed");
Console.WriteLine("ok: native contents, next round, empty state and same-count refresh pass");

// Prefab-backed virtual ammunition uses the same Shift detail patch without spawning an Item.
Set(prefab, "name", (LocalizedString)"Test cartridge");
Set(prefab, "wearableDamageModifiers", Array.Empty<DamageModifier>());
Set(prefab, "wearableSkillModifiers", new Dictionary<Identifier, float>());
typeof(ItemPrefab).GetProperty(nameof(ItemPrefab.Description)).SetValue(prefab, (LocalizedString)"Base description");
typeof(ItemPrefab).GetProperty(nameof(ItemPrefab.ConfigElement)).SetValue(prefab, new ContentXElement(null,
    System.Xml.Linq.XElement.Parse("<Item><Projectile hitscancount='4' MaxTargetsToHit='3' friendlyfire='false'><Attack penetration='0.6' structuredamage='12' itemdamage='8' /></Projectile></Item>")));
const BindingFlags staticFields = BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
var headlessGame = (GameMain)RuntimeHelpers.GetUninitializedObject(typeof(GameMain));
var platformType = typeof(Microsoft.Xna.Framework.Game).Assembly.GetType("Microsoft.Xna.Framework.SdlGamePlatform");
var platform = RuntimeHelpers.GetUninitializedObject(platformType);
GC.SuppressFinalize(headlessGame);
GC.SuppressFinalize(platform);
Set(platform, "_isActive", true);
Set(headlessGame, "Platform", platform);
typeof(GameMain).GetProperty(nameof(GameMain.Instance)).SetValue(null, headlessGame);
typeof(PlayerInput).GetField("allowInput", staticFields).SetValue(null, true);
var keyboard = typeof(PlayerInput).GetField("keyboardState", staticFields);
var prefabPostfix = state.Method.DeclaringType.Assembly.GetType("MoreInformationDisplay.Patch_PrefabAmmoTooltip")
    .GetMethod("Postfix", staticFields);
string PrefabTooltip()
{
    object[] arguments = { prefab, prefab.GetTooltip(null) };
    prefabPostfix.Invoke(null, arguments);
    return ((LocalizedString)arguments[1]).Value;
}
try
{
    foreach (var key in new Microsoft.Xna.Framework.Input.Keys?[]
        { null, Microsoft.Xna.Framework.Input.Keys.LeftShift, null, Microsoft.Xna.Framework.Input.Keys.RightShift, null })
    {
        keyboard.SetValue(null, key.HasValue ? new Microsoft.Xna.Framework.Input.KeyboardState(key.Value) : new Microsoft.Xna.Framework.Input.KeyboardState());
        string tip = PrefabTooltip();
        Assert(tip.Contains("Base description"), "prefab details lost the original description");
        Assert(tip.Contains("穿甲:") == key.HasValue && tip.Contains("射弹数:4") == key.HasValue &&
            tip.Contains("可穿透友军") == key.HasValue, "prefab ammo details did not follow both Shift keys and release");
    }
    keyboard.SetValue(null, new Microsoft.Xna.Framework.Input.KeyboardState(Microsoft.Xna.Framework.Input.Keys.LeftShift));
    typeof(ItemPrefab).GetProperty(nameof(ItemPrefab.ConfigElement)).SetValue(prefab, new ContentXElement(null, new System.Xml.Linq.XElement("Item")));
    Assert(!PrefabTooltip().Contains("穿甲:"), "non-projectile prefab received ammo details");
}
finally
{
    keyboard.SetValue(null, new Microsoft.Xna.Framework.Input.KeyboardState());
    typeof(PlayerInput).GetField("allowInput", staticFields).SetValue(null, false);
    typeof(GameMain).GetProperty(nameof(GameMain.Instance)).SetValue(null, null);
}
Console.WriteLine("ok: native prefab tooltip postfix preserves base text, expands on either Shift key, collapses on release, and ignores non-projectiles");

static FieldInfo Field(Type type, string name)
{
    for (; type != null; type = type.BaseType)
    {
        var field = type.GetField(name, BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
        if (field != null) return field;
    }
    throw new MissingFieldException(name);
}
static void Set(object target, string name, object value) => Field(target.GetType(), name).SetValue(target, value);
static void Assert(bool condition, string message) { if (!condition) throw new Exception(message); }

namespace VCE_VirtualizedMagazine
{
    public class VirtualizedMagazine : ItemContainer
    {
        public Stack<Identifier> LoadedAmmoIdentifiers { get; set; }
        public int LoadedCount => LoadedAmmoIdentifiers.Count;
        public int MaxSize => 30;
        public Identifier TopIdentifier => LoadedAmmoIdentifiers.TryPeek(out var id) ? id : default;
        public VirtualizedMagazine(Item item, ContentXElement element) : base(item, element) { }
        public void Load(params string[] ammo) => LoadedAmmoIdentifiers = new(ammo.Select(id => new Identifier(id)));
    }
}
