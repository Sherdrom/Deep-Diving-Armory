using System.Collections;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using System.Xml.Linq;

// Uses deployed assemblies without starting the game; no rendering, physics or network session.
if (args.Length is < 3 or > 5 || args.Length >= 4 && args[3] is not ("Client" or "Server") ||
    args.Length == 5 && args[4] != "--unload-only")
{
    Console.Error.WriteLine("Usage: DeepAmmoLoader.Tests <game directory> <VCE directory> <DDA directory> [Client|Server [--unload-only]]");
    return 2;
}
string gameDirectory = Path.GetFullPath(args[0]);
AssemblyLoadContext.Default.Resolving += (context, name) =>
{
    string path = Path.Combine(gameDirectory, name.Name + ".dll");
    return File.Exists(path) ? context.LoadFromAssemblyPath(path) : null;
};
try
{
    // Re-load into the same host to catch stale subscriptions and references across rounds.
    int passes = args.Length == 5 ? 3 : 1;
    for (int pass = 0; pass < passes; pass++) { CheckUnload(args); }
    return 0;
}
catch (Exception error) { Console.Error.WriteLine(error); return 1; }

static void CheckUnload(string[] args)
{
    var (context, gameObjects, vceContext) = Run(args);
    for (int i = 0; (context.IsAlive || vceContext?.IsAlive == true) && i < 15; i++)
    {
        GC.Collect();
        GC.WaitForPendingFinalizers();
    }
    Assert(!context.IsAlive, "DDA's collectible load context survived native unload.");
    if (vceContext != null)
    {
        Assert(!vceContext.IsAlive, "VCE's collectible load context survived combined unload.");
        Console.WriteLine("PASS: VCE and DDA collected after event teardown.");
    }
    GC.KeepAlive(gameObjects);
    Console.WriteLine("PASS: DDA load context collected while game objects survived.");
}

[MethodImpl(MethodImplOptions.NoInlining)]
static (WeakReference Context, object[] GameObjects, WeakReference? VceContext) Run(string[] args)
{
    string target = args.Length >= 4 ? args[3] : "Client";
    string dda = Path.GetFullPath(args[2]);
    Assembly game = Assembly.Load(target == "Client" ? "Barotrauma" : "DedicatedServer"), core = Assembly.Load("BarotraumaCore");
    const BindingFlags staticMethods = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static;
    var nativeLoader = game.GetType("Barotrauma.Plugins.PluginLoader", true)!;
    var packages = new Stack<object>();
    var loaded = (IEnumerable)nativeLoader.GetProperty("LoadedPlugins", staticMethods)!.GetValue(null)!;
    (Assembly Assembly, object Data) Load(string root)
    {
        string path = Path.Combine(Path.GetFullPath(root), "filelist.xml");
        var manifest = XDocument.Load(path);
        // Exercise the real loader and dependency rules without loading game assets or starting a session.
        manifest.Root!.Elements().Where(x => x.Name.LocalName is not ("PluginInfo" or "Dependency")).Remove();
        var package = Activator.CreateInstance(game.GetType("Barotrauma.RegularPackage", true)!, manifest, path)!;
        var file = ((IEnumerable)package.GetType().GetProperty("Files")!.GetValue(package)!).Cast<object>().Single();
        var result = nativeLoader.GetMethod("TryLoadPlugin", staticMethods)!.Invoke(null, [file]);
        Assert(result?.ToString() == "Success", $"Native loader rejected {path}: {result}");
        packages.Push(file);
        if (target == "Server") { nativeLoader.GetMethod("FinalizePluginLoad", staticMethods)!.Invoke(null, [file]); }
        var entry = loaded.Cast<object>().Last();
        return ((Assembly)entry.GetType().GetProperty("Assembly")!.GetValue(entry)!, entry.GetType().GetProperty("Data")!.GetValue(entry)!);
    }
    void Unload() => nativeLoader.GetMethod("UnloadPlugin", staticMethods)!.Invoke(null, [packages.Pop()]);
    var (vce, _) = Load(args[1]);
    bool vceEvents = vce.GetType("VCE_SRW.SwitchableRangedWeapon", true)!.GetEvent("BeforeUse") != null;
    if (target == "Client" && vceEvents)
    {
        nativeLoader.GetMethod("FinalizePluginLoad", staticMethods)!.Invoke(null, [packages.Peek()]);
    }
    var (adapter, data) = Load(dda);
    Type GameType(string name) => game.GetType("Barotrauma." + name) ?? core.GetType("Barotrauma." + name, true)!;
    if (args.Length == 5)
    {
        var commands = (IList)GameType("DebugConsole").GetProperty("Commands", staticMethods)!.GetValue(null)!;
        var matches = GameType("DebugConsole+Command").GetMethod("Matches", [typeof(string)])!;
        void CheckCorpseCommands(int expected)
        {
            foreach (string name in new[] { "EnableForceCorpseRemove", "DisableForceCorpseRemove", "RemoveAllCorpses" })
            {
                int count = commands.Cast<object>().Count(c => (bool)matches.Invoke(c, [name])!);
                Assert(count == expected, $"Expected {expected} registrations of {name}, found {count}.");
            }
        }
        try
        {
            CheckCorpseCommands(1);
            var probeHarmony = Assembly.Load("0Harmony").GetType("HarmonyLib.Harmony", true)!;
            if (vceEvents && target == "Client")
            {
                // OnContentLoaded creates GPU textures. Apply its weapon patches without a graphics device.
                var probeOwner = Activator.CreateInstance(probeHarmony, adapter.FullName)!;
                probeHarmony.GetMethod("PatchAll", [typeof(Assembly)])!.Invoke(probeOwner, [adapter]);
                adapter.GetType("DDA.AmmoLoading.Plugin")!.GetMethod("PatchWeapons", staticMethods)!.Invoke(null, [probeOwner]);
            }
            ProjectilePatchChecks.Run(game, vce, adapter, probeHarmony);
            object? session = null;
            if (vceEvents)
            {
                // The lobby keeps the completed session alive, including CrewManager's last speaker.
                session = RuntimeHelpers.GetUninitializedObject(GameType("GameSession"));
                var crew = RuntimeHelpers.GetUninitializedObject(GameType("CrewManager"));
                Field(session.GetType(), "CrewManager").SetValue(session, crew);
                var npc = RuntimeHelpers.GetUninitializedObject(GameType("AICharacter"));
                var speaker = Field(crew.GetType(), "welcomeMessageNPC");
                speaker.SetValue(crew, npc);
                var roundEnded = GameType("PluginData").GetMethod("GetHooks", staticMethods)!
                    .MakeGenericMethod(GameType("PluginRoundEndedDelegate"));
                var hooks = (IEnumerable)roundEnded.Invoke(null, null)!;
                foreach (var hook in hooks.Cast<Delegate>().Where(d => d.Method.Module.Assembly == vce))
                {
                    hook.DynamicInvoke(session);
                }
                Assert(speaker.GetValue(crew) == null, "The lobby retained the NPC and its last damage source.");
            }
            var xml = XElement.Parse("<Item identifier='test_mag' deep_loadoutammo='test_round' />");
            var element = Activator.CreateInstance(GameType("ContentXElement"), null, xml);
            var jobItem = Activator.CreateInstance(GameType("JobPrefab+JobItem"), element, null)!;
            adapter.GetType("DeepDivingArmory.Plugin", true)!.GetMethod("ClearRound", staticMethods)!.Invoke(null, null);
            CheckCorpseCommands(1);
            var context = new WeakReference(AssemblyLoadContext.GetLoadContext(adapter), trackResurrection: true);
            Unload();
            CheckCorpseCommands(0);
            if (!vceEvents) { return (context, [jobItem], null); }
            ProjectilePatchChecks.CheckEvents(vce, adapter, attached: false);
            var vceContext = new WeakReference(AssemblyLoadContext.GetLoadContext(vce), trackResurrection: true);
            Unload();
            return (context, [jobItem, session!], vceContext);
        }
        finally { while (packages.Count > 0) { Unload(); } }
    }
    var registeredComponents = ((IEnumerable)Field(data.GetType(), "ItemComponents").GetValue(data)!).Cast<Type>();
    Assert(registeredComponents.Select(t => t.Name).ToHashSet().SetEquals([
        "DeepAmmoLoader", "DeepManualMagazineLoading", "DeepLimbDamageMultiplier", "DeepDamageFallOffAll",
        "DeepEquipEffects", "DeepConditionTransfer", "DeepSpinningBarrels", "DeepArmor", "DeepGrenadeReload",
        "DeepShotgunReload", "WeaponModify"]), "Init must register all DDA item components.");
    Type itemType = GameType("Item"), prefabType = GameType("ItemPrefab"), identifierType = GameType("Identifier");
    Type componentType = GameType("Items.Components.ItemComponent");
    Type loaderType = adapter.GetType("DDA.AmmoLoading.DeepAmmoLoader", true)!;
    Type pluginType = adapter.GetType("DDA.AmmoLoading.Plugin", true)!;
    PropertyInfo supply = loaderType.GetProperty("SupplyResolver")!;
    IList items = (IList)itemType.GetField("ItemList")!.GetValue(null)!;
    object Item(string id)
    {
        object prefab = RuntimeHelpers.GetUninitializedObject(prefabType);
        Field(prefabType, "Identifier").SetValue(prefab, Activator.CreateInstance(identifierType, id));
        object item = RuntimeHelpers.GetUninitializedObject(itemType);
        Field(itemType, "Prefab").SetValue(item, prefab);
        Field(itemType, "components").SetValue(item, Activator.CreateInstance(typeof(List<>).MakeGenericType(componentType)));
        return item;
    }
    object Loader(string id)
    {
        object element = Activator.CreateInstance(GameType("ContentXElement"), null, XElement.Parse("<DeepAmmoLoader />"))!;
        return Activator.CreateInstance(loaderType, Item(id), element)!;
    }
    void CheckPacket(string typeName, params object[] values)
    {
        var type = adapter.GetType(typeName, true)!;
        var packet = Activator.CreateInstance(type, values);
        var message = Activator.CreateInstance(GameType("Networking.ReadWriteMessage"))!;
        var serializer = GameType("INetSerializableStruct");
        serializer.GetMethod("Write")!.Invoke(packet, [message]);
        message.GetType().GetProperty("BitPosition")!.SetValue(message, 0);
        var decoded = serializer.GetMethod("Read")!.MakeGenericMethod(type).Invoke(null, [message]);
        Assert(Equals(packet, decoded), "Native packet round trip failed for " + typeName);
    }

    var onLoaded = itemType.GetMethods().Single(m => m.Name == "Load" && m.IsStatic);
    Type harmonyType = Assembly.Load("0Harmony").GetType("HarmonyLib.Harmony", true)!;
    string owner = adapter.FullName!;
    object harmony = Activator.CreateInstance(harmonyType, owner)!;
    bool Patched(MethodBase? method = null)
    {
        object? info = harmonyType.GetMethod("GetPatchInfo")!.Invoke(null, [method ?? onLoaded]);
        return info != null && ((IEnumerable)info.GetType().GetProperty("Owners")!.GetValue(info)!)
            .Cast<string>().Contains(owner);
    }
    try
    {
        if (target == "Client")
        {
            // OnContentLoaded also creates GPU textures. Exercise its assembly-wide Harmony registration headlessly.
            harmonyType.GetMethod("PatchAll", [typeof(Assembly)])!.Invoke(harmony, [adapter]);
            DeepLaserChecks.Run(adapter, GameType, Item, Field);
            var actions = ((IEnumerable)Field(data.GetType(), "StatusEffectActions").GetValue(data)!).Cast<object>();
            Assert(actions.Select(x => (string)x.GetType().GetProperty("ElementName")!.GetValue(x)!).ToHashSet().SetEquals(
                ["DDA_NightVision_On", "DDA_NightVision_Off", "DDA_ALTYN_Open", "DDA_ALTYN_Origin", "DDA_MASKA_Open", "DDA_MASKA_Origin"]),
                "Incorrect native helmet action registrations.");
        }
        else
        {
            var spawner = GameType("EntitySpawner");
            var loop = spawner.GetMethod("ProcessAll", [typeof(bool)]) ?? spawner.GetMethod("Update", [typeof(bool)])!;
            Assert(Patched(loop), "Server queue budget patch was not installed.");
            var ilReader = harmonyType.Assembly.GetType("HarmonyLib.PatchProcessor")!.GetMethods()
                .Single(m => m.Name == "GetCurrentInstructions" && m.GetParameters()[1].ParameterType == typeof(int));
            var instructions = ((IEnumerable)ilReader.Invoke(null, [loop, int.MaxValue, null])!).Cast<object>();
            Assert(instructions.Any(i => i.GetType().GetField("operand")!.GetValue(i) is MethodInfo m &&
                m.DeclaringType?.Assembly == adapter && m.Name == "FilterQueueCount"), "Server queue lacks its budget gate.");
        }
        var projectileMethods = ProjectilePatchChecks.Run(game, vce, adapter, harmonyType);
        CheckPacket("ThermalVisablePatch.ThermalVisablePatch+ThermalState", (ushort)417, true);
        var impulseType = adapter.GetType("WeaponSyncFix.WeaponUseFeedback+Feedback", true)!.GetProperty("Impulse")!.PropertyType;
        CheckPacket("WeaponSyncFix.WeaponUseFeedback+Feedback", (ushort)517, (ushort)1, (ushort)42, ushort.MaxValue,
            3u, 0.017f, true, Activator.CreateInstance(impulseType, 1.5f, -0.125f)!, 5f);
        Assert(Patched(), "Saved-component migration was not installed.");
        var combine = itemType.GetMethod("Combine", [itemType, GameType("Character")])!;
        Assert(Patched(combine), "Magazine combine guard was not installed.");
        MethodInfo[] inputMethods = target == "Client" ? [GameType("Inventory").GetMethod("UpdateDragging")!,
            GameType("Inventory").GetMethod("DrawFront")!, GameType("Inventory").GetMethod("DrawSlot")!,
            GameType("PlayerInput").GetMethod("Update")!] : [];
        Assert(inputMethods.All(method => Patched(method)), "Personal magazine input/drawing hooks were not installed.");
        if (target == "Client")
        {
            const BindingFlags hiddenStatic = BindingFlags.Static | BindingFlags.NonPublic;
            var settingsType = adapter.GetType("DeepDivingArmory.PluginSettings", true)!;
            var registeredSettings = (System.Collections.IDictionary)settingsType.GetField("registered", hiddenStatic)!.GetValue(null)!;
            Assert(registeredSettings.Contains("KillNotification") && registeredSettings.Contains("NVGColorMode") && registeredSettings.Contains("StopManualLoading"),
                "Config/PluginSettings.xml must register KillNotification, NVGColorMode, and StopManualLoading.");
            var services = ((IEnumerable)GameType("PluginData").GetField("SettingsServices", staticMethods)!.GetValue(null)!).Cast<object>();
            var ddaSettingsService = services.Single(s => ReferenceEquals(s.GetType().GetProperty("PluginAssembly")!.GetValue(s), adapter));
            var moonSharp = Assembly.Load("MoonSharp.Interpreter");
            var userData = moonSharp.GetType("MoonSharp.Interpreter.UserData", true)!;
            var accessMode = moonSharp.GetType("MoonSharp.Interpreter.InteropAccessMode", true)!;
            var registerType = userData.GetMethod("RegisterType", [typeof(Type), accessMode, typeof(string)])!;
            var createUserData = userData.GetMethod("Create", [typeof(object)])!;
            var serviceSettings = ((IEnumerable)ddaSettingsService.GetType().GetProperty("RegisteredSettings")!.GetValue(ddaSettingsService)!).Cast<object>().ToArray();
            Assert(serviceSettings.Length == XDocument.Load(Path.Combine(dda, "Config/PluginSettings.xml")).Descendants("Setting").Count(),
                "DDA SettingsService must own every configured setting.");
            foreach (object s in serviceSettings)
            {
                registerType.Invoke(null, [s.GetType(), Enum.ToObject(accessMode, 7), null]);
                createUserData.Invoke(null, [s]);
                Assert(s.GetType().Assembly == game, $"Registered setting {s.GetType().FullName} must use a native Barotrauma type so MoonSharp cannot pin DDA's load context.");
            }

            var getString = settingsType.GetMethod("GetString", hiddenStatic)!;
            var colorSetting = registeredSettings["NVGColorMode"]!;
            Assert(getString.Invoke(null, ["NVGColorMode", "Green"])!.ToString() == "Green",
                "Expected default Green NVGColorMode.");
            colorSetting.GetType().GetMethod("Load")!.Invoke(colorSetting, [XElement.Parse("<Setting value='blue' />")]);
            Assert(getString.Invoke(null, ["NVGColorMode", "Green"])!.ToString() == "Blue",
                "Saved NVGColorMode must be respected case-insensitively.");
            colorSetting.GetType().GetMethod("Load")!.Invoke(colorSetting, [XElement.Parse("<Setting value='Invalid' />")]);
            Assert(getString.Invoke(null, ["NVGColorMode", "Green"])!.ToString() == "Green",
                "Invalid NVGColorMode must fall back to default Green.");
            colorSetting.GetType().GetMethod("ResetToDefault")!.Invoke(colorSetting, null);
            Assert(colorSetting.GetType().GetProperty("Value")!.GetValue(colorSetting)!.ToString() == "Green",
                "Reset must restore Green NVGColorMode.");

            var manualType = adapter.GetType("DDA.AmmoLoading.DeepManualMagazineLoading", true)!;
            var binding = manualType.GetProperty("StopKey", hiddenStatic)!;
            var setting = registeredSettings["StopManualLoading"]!;
            Assert(binding.GetValue(null)!.ToString() == "Escape", "Expected default Escape binding.");
            setting.GetType().GetMethod("Load")!.Invoke(setting, [XElement.Parse("<Setting value='K' />")]);
            Assert(binding.GetValue(null)!.ToString() == "K", "Saved key binding must be respected.");
            var saved = new XElement("Setting");
            setting.GetType().GetMethod("Save")!.Invoke(setting, [saved]);
            Assert(saved.Attribute("value")?.Value == "K", "Saved XML attribute must use value='K'.");
            setting.GetType().GetMethod("Load")!.Invoke(setting, [XElement.Parse("<Setting value='NotAKey' />")]);
            Assert(binding.GetValue(null)!.ToString() == "Escape", "Invalid key binding must fall back to Escape.");
            setting.GetType().GetMethod("ResetToDefault")!.Invoke(setting, null);
            Assert(binding.GetValue(null)!.ToString() == "Escape", "Reset must restore Escape.");
        }
        var existing = Loader("deep_new_ammoloader");
        Assert(loaderType.GetProperty("Target")!.PropertyType == vce.GetType("VCE_VirtualizedMagazine.VirtualizedMagazine", true),
            "DeepAmmoLoader must use the already-loaded native VCE type.");
        Assert(!AssemblyLoadContext.GetLoadContext(adapter)!.Assemblies.Any(a => a.GetName().Name!.StartsWith("VanillaComponentsExpanded")),
            "The DDA context must not load a second copy of VCE.");
        Assert(supply.GetValue(existing) != null, "DDA supply must be available when the component is constructed.");
        Assert(loaderType.Assembly == adapter && loaderType.BaseType == componentType,
            "DeepAmmoLoader must own its implementation, not inherit VCE's loader.");
        Assert(loaderType.GetMethod(target == "Client" ? "ClientEventRead" : "ServerEventRead") != null,
            "Missing target-specific network handler.");
        var resolver = (Delegate)supply.GetValue(existing)!;
        var expected = new Dictionary<string, string>
        {
            ["deep_ammobox_lead"] = "556x45round", ["deep_ammobox_titanium"] = "556x45round_tit",
            ["deep_ammobox_physicorium"] = "556x45round_phy", ["deep_ammobox_fulgurium_physicorium"] = "556x45round_m995",
            ["deep_ammobox_tungsten_physicorium"] = "556x45round_ssa_ap", ["deep_ammobox_depleted_uranium"] = "556x45round_depleted_uranium"
        };
        foreach (var entry in expected)
        {
            object definition = resolver.DynamicInvoke(Item(entry.Key))!;
            Assert(definition != null, "Missing source: " + entry.Key);
            Assert((string)definition!.GetType().GetProperty("PoolId")!.GetValue(definition)! == "dda." + entry.Key, "Wrong supply pool.");
            var costs = (IReadOnlyDictionary<string, double>)definition.GetType().GetProperty("Costs")!.GetValue(definition)!;
            Assert(costs.TryGetValue(entry.Value, out double cost) && Math.Abs(cost * 30 - 1.5625) < 1e-12,
                "Wrong projectile/cost for " + entry.Key);
        }
        Assert(resolver.DynamicInvoke(Item("deep_ammobox_copper")) == null, "Copper has no active RIP projectile.");
        Assert(resolver.DynamicInvoke(Item("unrelated")) == null, "Unrelated sources must remain unmapped.");
        var migrate = pluginType.GetMethod("MigrateSavedComponent", BindingFlags.Static | BindingFlags.NonPublic)!;
        foreach (string id in new[] { "deep_new_ammoloader", "other_ammoloader" })
        {
            var saved = XElement.Parse($"<Item identifier='{id}'><AmmoLoader><Stock><Ammo id='unknown_mod_round' count='17' /></Stock></AmmoLoader><ItemContainer /></Item>");
            string stock = saved.Element("AmmoLoader")!.Element("Stock")!.ToString();
            object element = Activator.CreateInstance(GameType("ContentXElement"), null, saved)!;
            migrate.Invoke(null, [element]);
            string name = id == "deep_new_ammoloader" ? "DeepAmmoLoader" : "AmmoLoader";
            Assert(saved.Element(name)?.Element("Stock")?.ToString() == stock && saved.Element("ItemContainer") != null,
                "Component rename must preserve stock and leave other machines untouched.");
            migrate.Invoke(null, [element]);
            Assert(saved.Elements(name).Count() == 1, "Migration must be idempotent.");
        }
        object savedComponent = Activator.CreateInstance(GameType("ContentXElement"), null,
            XElement.Parse("<DeepAmmoLoader><Stock><Ammo id='unknown_mod_round' count='17' /></Stock></DeepAmmoLoader>"))!;
        loaderType.GetMethod("Load", [GameType("ContentXElement"), typeof(bool), GameType("IdRemap"), typeof(bool)])!
            .Invoke(existing, [savedComponent, false, null, false]);
        object restoredStock = loaderType.GetProperty("Stock")!.GetValue(existing)!;
        Assert((int)restoredStock.GetType().GetProperty("Item")!.GetValue(restoredStock, ["unknown_mod_round"])! == 17,
            "Migrated stock must load into DDA's component without losing unknown ammunition.");
        var roundTrip = (XElement)loaderType.GetMethod("Save")!.Invoke(existing, [new XElement("Item")])!;
        Assert(roundTrip.Name == "DeepAmmoLoader" && roundTrip.Element("Stock")!.Element("Ammo")!.Attribute("count")!.Value == "17",
            "Saving must keep migrated stock under the new component name.");
        ValidateXml(dda, expected);
        var prefabRegistry = prefabType.GetField("Prefabs")!.GetValue(null)!;
        var addPrefab = prefabRegistry.GetType().GetMethod("Add", [prefabType, typeof(bool)])!;
        var removePrefab = prefabRegistry.GetType().GetMethod("Remove", [prefabType])!;
        var registered = new List<object>();
        object Register(XElement xml)
        {
            object prefab = RuntimeHelpers.GetUninitializedObject(prefabType);
            Field(prefabType, "Identifier").SetValue(prefab, Activator.CreateInstance(identifierType, (string)xml.Attribute("identifier")!));
            prefabType.GetProperty("ConfigElement")!.SetValue(prefab, Activator.CreateInstance(GameType("ContentXElement"), null, xml));
            prefabType.GetProperty("Health")!.SetValue(prefab, (float?)xml.Attribute("health") ?? 100f);
            addPrefab.Invoke(prefabRegistry, [prefab, false]);
            registered.Add(prefab);
            return prefab;
        }
        try
        {
            var projectiles = XDocument.Load(Path.Combine(dda, "weapon/ammo/NewAmmoRound/5.56x45.xml")).Root!.Elements("Item")
                .ToDictionary(x => (string)x.Attribute("identifier")!, StringComparer.OrdinalIgnoreCase);
            foreach (var package in XDocument.Load(Path.Combine(dda, "weapon/ammo/NewAmmoPackages/Pack_5.56x45.xml")).Root!.Elements("Item"))
            {
                string ammo = (string)package.Element("VirtualizedAmmoStorage")!.Attribute("ProjectileIdentifier")!;
                Register(projectiles[ammo]);
                object prefab = Register(package);
                Assert(ReferenceEquals(loaderType.GetMethod("FindWithdrawalPackage")!.Invoke(null, [ammo]), prefab),
                    "Native component lookup failed for XML-defined package: " + package.Attribute("identifier")!.Value);
            }
        }
        finally { foreach (object prefab in registered) { removePrefab.Invoke(prefabRegistry, [prefab]); } }
        // Game objects can outlive a content package change. Keep only native keys alive across GC.
        var weapon = RuntimeHelpers.GetUninitializedObject(GameType("Items.Components.RangedWeapon"));
        var shooter = RuntimeHelpers.GetUninitializedObject(GameType("Character"));
        adapter.GetType("WeaponSyncFix.WeaponUseFeedback", true)!.GetMethod("For", staticMethods)!.Invoke(null, [weapon, shooter]);
        object[] gameObjects = [weapon, shooter];
        if (target == "Client")
        {
            var slot = RuntimeHelpers.GetUninitializedObject(GameType("Inventory+SlotReference"));
            slot.GetType().GetMethod("RefreshTooltip")!.Invoke(slot, null);
            var xml = XElement.Parse("<StatusEffect type='OnUse' target='This'><DDA_NightVision_On/><DDA_MASKA_Origin/></StatusEffect>");
            var element = Activator.CreateInstance(GameType("ContentXElement"), null, xml);
            var effect = GameType("StatusEffect").GetMethod("Load", staticMethods)!.Invoke(null, [element, "helmet"])!;
            var actions = (IList)Field(effect.GetType(), "statusEffectActions").GetValue(effect)!;
            Assert(actions.Count == 2, "Both helmet actions must be installed on the same native status effect.");
            gameObjects = [weapon, shooter, slot, effect];
        }
        var savedSnapshot = loaderType.GetMethod("EncodeSnapshot", BindingFlags.NonPublic | BindingFlags.Instance)!.Invoke(existing, null);
        Assert(loaderType.GetMethod("DecodeSnapshot", staticMethods)!.Invoke(null, [savedSnapshot]) != null, "Stock snapshot round trip failed.");
        var context = new WeakReference(AssemblyLoadContext.GetLoadContext(adapter), trackResurrection: true);
        var round = Item("gauss_round");
        var magazine = Item("deep_gauss_mag");
        var guards = adapter.GetType("DeepDivingArmory.NoProjectileConsume", true)!;
        var magazines = guards.GetField("magazines", staticMethods)!.GetValue(null)!;
        Field(itemType, "container").SetValue(round, magazine);
        magazines.GetType().GetMethod("Add")!.Invoke(magazines, [round, magazine]);
        bool MayRemove() => (bool)guards.GetMethod("AllowRemoval", staticMethods)!.Invoke(null, [round])!;
        Assert(!MayRemove(), "Server and single player must protect the contained round.");
        itemType.GetMethod("Remove", Type.EmptyTypes)!.Invoke(round, null);
        Assert(!(bool)itemType.GetProperty("Removed")!.GetValue(round)!, "Patched Item.Remove destroyed the round.");
        if (target == "Client")
        {
            var client = GameType("GameMain").GetField("Client", staticMethods)!;
            var previous = client.GetValue(null);
            try
            {
                client.SetValue(null, RuntimeHelpers.GetUninitializedObject(client.FieldType));
                Assert(MayRemove(), "A multiplayer client must accept authoritative removal.");
            }
            finally { client.SetValue(null, previous); }
            var projectile = RuntimeHelpers.GetUninitializedObject(GameType("Items.Components.Projectile"));
            Field(projectile.GetType(), "item").SetValue(projectile, round);
            var submarine = RuntimeHelpers.GetUninitializedObject(GameType("Submarine"));
            var sub = itemType.GetProperty("Submarine")!;
            sub.SetValue(round, submarine);
            guards.GetMethod("FixTracer", staticMethods)!.Invoke(null, [projectile, true]);
            Assert(sub.GetValue(round) == null, "World-space tracer kept the submarine offset.");
            guards.GetMethod("RestoreTracer", staticMethods)!.Invoke(null, [projectile]);
            Assert(sub.GetValue(round) == submarine, "Tracer did not restore the projectile submarine.");
        }
        gameObjects = [.. gameObjects, round, magazine];
        Unload();
        Assert(MayRemove(), "Native unload left the surviving round protected.");
        Assert(projectileMethods.All(m => !Patched(m)), "Unload must remove every projectile patch.");
        Assert(!Patched(), "Unload must remove the migration hook.");
        Assert(!Patched(combine), "Unload must remove the magazine combine guard.");
        Assert(inputMethods.All(method => !Patched(method)), "Unload must remove the personal magazine input/drawing hooks.");
        Console.WriteLine($"PASS ({target}): game {game.GetName().Version}, {projectileMethods.Length} projectile targets installed and unloaded, isolated native VCE resolution, DDA-owned loader, network handler, six supply sources, six native package lookups, saved-stock rename, unload and XML registration.");
        if (vceEvents) { ProjectilePatchChecks.CheckEvents(vce, adapter, attached: false); }
        return (context, gameObjects, vceEvents ? new WeakReference(AssemblyLoadContext.GetLoadContext(vce), trackResurrection: true) : null);
    }
    finally
    {
        while (packages.Count > 0) { Unload(); }
        items.Clear();
    }
}

static void ValidateXml(string dda, Dictionary<string, string> expected)
{
    var machine = XDocument.Load(Path.Combine(dda, "machine/machine.xml")).Descendants("Item")
        .Single(item => (string?)item.Attribute("identifier") == "deep_new_ammoloader");
    var component = machine.Descendants("DeepAmmoLoader").Single();
    var magazines = XDocument.Load(Path.Combine(dda, "weapon/ammo/NewMag/NewMag.xml")).Root!.Elements("Item").ToArray();
    Assert(magazines.Length > 0 && magazines.All(m => m.Element("VirtualizedMagazine") != null &&
        m.Elements("DeepManualMagazineLoading").Count() == 1 && m.Element("Holdable")?.ElementsAfterSelf().FirstOrDefault()?.Name == "DeepManualMagazineLoading"),
        "All virtual magazines must append manual loading without shifting saved component indices.");
    var pressClips = XDocument.Load(Path.Combine(dda, "music/music.xml")).Root!.Elements("dda_manual_press")
        .Select(e => ((string)e.Attribute("file")!).Replace("%ModDir%/", "")).ToArray();
    Assert(pressClips.Length == 4 && pressClips.Distinct().Count() == 4 &&
        pressClips.All(path => File.Exists(Path.Combine(dda, path))),
        "Manual loading must register four distinct press clips that ship with the mod.");
    Assert((string?)component.Attribute("usesupplystorage") == "true" &&
        (string?)component.Attribute("textprefix") == "dda.ammoloader." &&
        (string?)component.Attribute("targetcontainerindex") == "2" && (string?)component.Attribute("outputcontainerindex") == "1",
        "DDA must enable refillable supplies and its own text prefix with a separate pickup container.");
    var containers = machine.Descendants("ItemContainer").ToArray();
    Assert(containers.Length == 3 && (string?)containers[0].Attribute("capacity") == "6" &&
        (string?)containers[0].Attribute("slotsperrow") == "6" && (string?)containers[1].Attribute("capacity") == "6" && (string?)containers[2].Attribute("capacity") == "1",
        "DDA intake spacing or pickup capacity changed unexpectedly.");
    Assert(machine.Descendants("ItemContainer").First().Element("Containable")!.Attribute("items")!.Value.Split(',').Contains("deep_ammobox"),
        "Intake must accept ammo boxes.");
    var projectiles = XDocument.Load(Path.Combine(dda, "weapon/ammo/NewAmmoRound/5.56x45.xml")).Root!.Elements("Item")
        .ToDictionary(x => x.Attribute("identifier")!.Value, StringComparer.OrdinalIgnoreCase);
    var boxes = XDocument.Load(Path.Combine(dda, "weapon/ammo/ammobox.xml")).Root!.Elements("Item")
        .ToDictionary(x => x.Attribute("identifier")!.Value, StringComparer.OrdinalIgnoreCase);
    var packages = XDocument.Load(Path.Combine(dda, "weapon/ammo/NewAmmoPackages/Pack_5.56x45.xml")).Root!.Elements("Item").ToArray();
    Assert(packages.Length == expected.Count, "Expected one package per implemented projectile.");
    foreach (var entry in expected)
    {
        Assert(projectiles[entry.Value].Element("Projectile") != null && projectiles[entry.Value].Attribute("tags")!.Value.Split(',').Contains("deep_556x45_round"), "Incompatible projectile.");
        Assert(boxes[entry.Key].Attributes().Single(a => a.Name.LocalName.Equals("tags", StringComparison.OrdinalIgnoreCase))
            .Value.Split(',').Contains("deep_ammobox"), "Source rejected by intake.");
        var package = packages.Single(p => string.Equals((string?)p.Element("VirtualizedAmmoStorage")?.Attribute("ProjectileIdentifier"),
            entry.Value, StringComparison.OrdinalIgnoreCase));
        Assert((int?)package.Attribute("health") == 180, $"The {entry.Value} package must hold 180 rounds.");
        Assert(!package.Descendants("Fabricate").Any() && !projectiles[entry.Value].Descendants("Fabricate").Any(),
            $"Neither {entry.Value} nor its package should have a crafting recipe.");
        var packageIcon = package.Element("InventoryIcon") ?? package.Element("Sprite")!;
        var roundIcon = projectiles[entry.Value].Element("InventoryIcon") ?? projectiles[entry.Value].Element("Sprite")!;
        Assert((string?)packageIcon.Attribute("texture") == (string?)roundIcon.Attribute("texture") &&
            packageIcon.Attribute("sourcerect")!.Value.Split(',').Take(3)
                .SequenceEqual(roundIcon.Attribute("sourcerect")!.Value.Split(',').Take(3)),
            "Package and round icons must show the same variant in the atlas.");
    }
    Assert(XDocument.Load(Path.Combine(dda, "filelist.xml")).Descendants("Item")
        .Count(x => (string?)x.Attribute("file") == "%ModDir%/weapon/ammo/NewAmmoPackages/Pack_5.56x45.xml") == 1, "Package file is not registered exactly once.");
    foreach (string language in new[] { "chinese", "English" })
    {
        var texts = XDocument.Load(Path.Combine(dda, "text", language + ".xml")).Root!.Elements().ToArray();
        Assert(texts.Count(t => t.Name.LocalName == "dda.ammoloader.intake") == 1 &&
            texts.Single(t => t.Name.LocalName == "dda.ammoloader.intake").Value == (language == "chinese" ? "放置弹药箱/弹药包" : "Insert ammo boxes or packages"),
            "The DDA intake label must live in DDA's localization.");
        foreach (var package in packages)
        { Assert(texts.Count(t => t.Name.LocalName == "entityname." + package.Attribute("identifier")!.Value) == 1, "Missing package name."); }
    }
    var registrations = XDocument.Load(Path.Combine(dda, "PluginInfo.xml")).Descendants("MainAssemblyInfo").ToArray();
    Assert(registrations.Length == 6, "Expected six binary registrations.");
    foreach (var target in new[] { "Client", "Server" })
    foreach (var platform in new[] { "Windows", "Linux", "Mac" })
    {
        string relative = $"bin/{platform}/{target}/Deep-Diving-Armory{target}.dll";
        Assert(registrations.Count(x => x.Attribute("assemblypath")!.Value == "%ModDir%/" + relative &&
            x.Attribute("targets")?.Value == target && x.Attribute("platforms")?.Value == platform && x.Attribute("IsScript") == null) == 1,
            "Incorrect binary registration: " + relative);
        Assert(File.Exists(Path.Combine(dda, relative)) && File.Exists(Path.Combine(dda, Path.ChangeExtension(relative, ".deps.json"))), "Missing deployed output.");
    }
}

static FieldInfo Field(Type type, string name)
{
    for (Type? t = type; t != null; t = t.BaseType)
    {
        var field = t.GetField(name, BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
        if (field != null) return field;
    }
    throw new MissingFieldException(type.FullName, name);
}
static void Assert(bool condition, string message) { if (!condition) throw new Exception(message); }
