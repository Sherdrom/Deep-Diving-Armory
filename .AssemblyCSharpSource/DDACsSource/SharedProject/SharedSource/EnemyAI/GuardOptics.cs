using Barotrauma.Items.Components;
using FarseerPhysics;

namespace DDA.EnemyAI;

internal static class GuardOptics
{
    internal readonly record struct Scope(Item? Weapon, float Range, float Magnification)
    {
        internal bool Covers(Character guard, Vector2 delta)
        {
            float distanceSquared = delta.LengthSquared();
            if (Range <= 0 || distanceSquared >= Range * Range) return false;
            var aim = guard.CursorWorldPosition - guard.WorldPosition;
            float dot = Vector2.Dot(aim,delta);
            // A 90-degree base cone with the horizontal field scaled by the actual scope magnification.
            float zoomSquared = Magnification * Magnification;
            return dot > 0 && dot * dot * (zoomSquared + 1f) >= zoomSquared * aim.LengthSquared() * distanceSquared;
        }
    }

    // The server has no StatusHUD rendering properties. Read the same attachment rules as the HUD.
    private sealed class ScopeMount
    {
        private readonly Dictionary<Identifier,float> ranges = new();
        private readonly int slot = -1;

        internal ScopeMount(ItemPrefab prefab)
        {
            var xml = prefab.ConfigElement.Element;
            var enable = xml.Descendants().FirstOrDefault(e => e.Name.LocalName == "StatusEffect" &&
                e.GetAttributeString("type","") == "OnSecondaryUse" && e.GetAttributeBool("thermalgoggles",false));
            var mount = enable?.Elements().FirstOrDefault(e => e.GetAttributeString("tags","") == "deep_thermalgoggles_sight");
            if (mount == null) return;
            slot = mount.GetAttributeInt("targetslot",-1);
            foreach (var e in xml.Descendants().Where(e => e.Name.LocalName == "Containable"))
            {
                var inserted = e.Elements().FirstOrDefault(s => s.GetAttributeString("type","") == "OnInserted" &&
                    s.GetAttributeString("targetitemcomponent","") == "StatusHUD");
                float range = inserted?.GetAttributeFloat("range",0f) ?? 0;
                if (range > 0) ranges[e.GetAttributeString("items","").ToIdentifier()] = range;
            }
        }

        internal Scope Mounted(Item item)
        {
            if (slot < 0 || item.OwnInventory is not { } inventory || slot >= inventory.Capacity ||
                inventory.GetItemAt(slot) is not { Condition: > 0 } scope ||
                !ranges.TryGetValue(scope.Prefab.Identifier,out float range) ||
                !scope.HasTag("deep_thermalgoggles_sight".ToIdentifier())) return default;
            return new Scope(item,range,scope.HasTag("zoom6x".ToIdentifier()) ? 6 : 1);
        }
    }
    private static readonly ConditionalWeakTable<ItemPrefab,ScopeMount> mounts = new();

    internal static Scope HeldScope(Character guard, bool powered, Item? previousAim = null)
    {
        if (guard.CharacterHealth.GetAfflictionStrengthByIdentifier("blind_hard".ToIdentifier()) > 0.5f) return default;
        Scope best = default;
        foreach (var weapon in guard.HeldItems)
        {
            if (weapon.Condition <= 0 || weapon.GetComponent<RangedWeapon>() == null ||
                powered && ((!guard.IsKeyDown(InputType.Aim) && weapon != previousAim) ||
                    weapon.GetComponent<LightComponent>() is not { Voltage: >= 0.9f })) continue;
            var mount = mounts.GetValue(weapon.Prefab,p => new ScopeMount(p));
            var scope = mount.Mounted(weapon);
            if (scope.Range > best.Range) best = scope;
        }
        return best;
    }

    // The scanner draws a single readout at the character closest to the user's cursor.
    internal static Character? ReadScanner(Character guard, float range)
    {
        if (range <= 0) return null;
        Character? selected = null;
        float nearest = range * range;
        foreach (var c in Character.CharacterList)
        {
            if (c == guard || c.Removed || !c.Enabled || c.InDetectable) continue;
            var diff = c.WorldPosition - guard.WorldPosition;
            float cursorDistance = Vector2.DistanceSquared(guard.CursorWorldPosition,c.WorldPosition);
            if (diff.LengthSquared() >= range * range || cursorDistance >= nearest ||
                Submarine.CheckVisibility(guard.SimPosition,guard.SimPosition + ConvertUnits.ToSimUnits(diff)) != null) continue;
            selected = c;
            nearest = cursorDistance;
        }
        return selected;
    }

    private static readonly Identifier FlashlightId = "flashlight".ToIdentifier();
    private static readonly Identifier DeepFlashlightTag = "deep_flashlight".ToIdentifier();
    private static readonly Identifier DeepFlashlightSmallTag = "deep_flashlight_small".ToIdentifier();
    private static readonly List<LightComponent> flashlights = new();
    private static double nextRefresh;

    internal static bool IsTacticalFlashlight(Item item, LightComponent light) =>
        light.Range >= 250f &&
        (item.Prefab.Identifier == FlashlightId || item.HasTag(FlashlightId) ||
         item.HasTag(DeepFlashlightTag) || item.HasTag(DeepFlashlightSmallTag));

    internal static float FlashlightRangeAt(Character target)
    {
        double time = GameMain.GameSession.RoundDuration;
        if (time >= nextRefresh)
        {
            nextRefresh = time + 0.25;
            flashlights.Clear();
            foreach (var component in Powered.PoweredList)
                if (component is LightComponent light && IsTacticalFlashlight(light.Item, light) &&
                    light.Item.GetRootInventoryOwner() is Character)
                    flashlights.Add(light);
        }
        float brightness = 0;
        foreach (var lamp in flashlights)
        {
            var item = lamp.Item;
            if (item.Removed || !lamp.IsOn || !lamp.IsActive || item.Condition <= 0 || lamp.lightBrightness <= 0 ||
                item.Submarine != target.Submarine || item.GetRootInventoryOwner() is not Character owner ||
                lamp.Range <= 0) continue;
            Item? carrier = owner.HasEquippedItem(item) ? item
                : (item.ParentInventory?.Owner is Item parent && owner.HasEquippedItem(parent) ? parent : null);
            if (carrier?.body is not { Enabled: true } body) continue;
            var delta = target.WorldPosition - lamp.LightWorldPosition;
            float distance = delta.Length();
            if (distance >= lamp.Range) continue;
            var forward = new Vector2(MathF.Cos(body.Rotation), MathF.Sin(body.Rotation)) * body.Dir;
            if (Vector2.Dot(forward, delta) < distance * 0.866f ||
                Submarine.CheckVisibility(carrier.SimPosition, carrier.SimPosition + ConvertUnits.ToSimUnits(delta)) != null) continue;
            var color = lamp.LightColor;
            float strength = Math.Max(color.R, Math.Max(color.G, color.B)) * (color.A / 65025f);
            brightness = Math.Max(brightness, lamp.lightBrightness * strength * (1f - distance / lamp.Range));
        }
        return 320f + 1780f * Math.Clamp(brightness, 0f, 1f);
    }

    internal static void Clear()
    {
        flashlights.Clear();
        nextRefresh = 0;
        mounts.Clear();
    }
}
