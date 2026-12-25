using Barotrauma.Items.Components;

namespace DDA.EnemyAI;

internal static class GuardSenses
{
    private static readonly Dictionary<Hull, (double Until, float Range)> lightRanges = new();
    private sealed class Footfall
    {
        internal int Phase, Emitted;
        internal double Last;
        internal Submarine? Sub;
        internal float? LastX;
        internal float Travel;
    }
    private static readonly ConditionalWeakTable<Character, Footfall> steps = new();

    // Approximate recognition distance from shared simulation state. Client lightmaps and
    // audio channels do not exist on a dedicated server.
    private static float VisibleRangeHull(Hull? hull)
    {
        if (hull == null) { return 700f; }
        double time = GameMain.GameSession.RoundDuration;
        if (lightRanges.TryGetValue(hull, out var cached) && cached.Until > time) { return cached.Range; }
        Color ambient = hull.AmbientLight;
        float brightness = Math.Max(ambient.R, Math.Max(ambient.G, ambient.B)) * (ambient.A / 65025f);
        foreach (Powered component in Powered.PoweredList)
        {
            if (component is not LightComponent light || light.Item.CurrentHull != hull ||
                !light.IsOn || light.Item.ParentInventory != null || light.Item.Condition <= 0 || light.Range <= 0) { continue; }
            brightness = Math.Max(brightness, light.lightBrightness * light.LightColor.A / 255f);
        }
        float range = 320f + 1780f * Math.Clamp(brightness, 0f, 1f);
        lightRanges[hull] = (time + 0.4, range);
        return range;
    }

    private static float VisibleRange(Character target) => VisibleRangeHull(target.CurrentHull);

    private static bool HasDarkAdjacentHull(Hull? hull)
    {
        if (hull == null) return false;
        var gaps = hull.ConnectedGaps;
        for (int i = 0; i < gaps.Count; i++)
        {
            var gap = gaps[i];
            if (gap.Removed || !gap.IsRoomToRoom) continue;
            var linked = gap.linkedTo;
            for (int j = 0; j < linked.Count; j++)
            {
                if (linked[j] is Hull next && next != hull && !next.Removed && VisibleRangeHull(next) < 800f)
                    return true;
            }
        }
        return false;
    }

    internal static bool CanSee(Character guard, Character target, bool includeIncapacitated = false, bool aiming = false)
    {
        if (target.Removed || !target.Enabled || (!includeIncapacitated && target.IsIncapacitated) || guard.IsIncapacitated) { return false; }
        Vector2 delta = target.WorldPosition - guard.WorldPosition;
        float d2 = delta.LengthSquared();
        if (d2 > 2100 * 2100) { return false; }
        if (guard.CharacterHealth.GetAfflictionStrengthByIdentifier("blind_hard".ToIdentifier()) > 0.5f) { return false; }
        bool smoke = guard.CharacterHealth.GetAfflictionStrengthByIdentifier("m18_smoke".ToIdentifier()) > 0.05f ||
                     target.CharacterHealth.GetAfflictionStrengthByIdentifier("m18_smoke".ToIdentifier()) > 0.05f;
        Item? head = guard.Inventory.GetItemInLimbSlot(InvSlotType.Head);
        bool crossesSmoke = d2 > 140 * 140 && CrossesSmoke(guard.WorldPosition, delta, d2);
        bool thermalPierces = (smoke || crossesSmoke) && !target.Params.HideInThermalGoggles &&
            ThermalSeeThroughSmoke(guard, head, delta, d2);
        float range = thermalPierces ? 2100f : smoke ? 140f : HasActiveNightVision(head) ? 2100f : VisibleRange(target);
        if (!smoke && !thermalPierces && d2 > range * range) range = Math.Max(range,GuardOptics.FlashlightRangeAt(target));
        if (d2 > range * range) { return false; }
        if (!InView(guard,head,delta,d2,aiming)) { return false; }
        if (crossesSmoke && !thermalPierces) { return false; }
        // Use the current sight ray. Character.CanSeeTarget caches answers across a closing door.
        return ISpatialEntity.CheckVisibility(target.AnimController.MainLimb,
            guard.AnimController.GetLimb(LimbType.Head) ?? guard.AnimController.MainLimb, seeThroughWindows: true);
    }

    internal static bool LineInSmoke(Vector2 from, Vector2 to)
    {
        Vector2 delta = to - from;
        float d2 = delta.LengthSquared();
        return d2 > 1f && CrossesSmoke(from, delta, d2);
    }

    private static bool ThermalSeeThroughSmoke(Character guard, Item? head, Vector2 delta, float d2)
    {
        if (head != null && !head.Removed && head.Condition > 0)
        {
            var helmet = optics.GetValue(head.Prefab, p => new HelmetOptics(p));
            if (helmet.ThermalRange > 0f && d2 <= helmet.ThermalRange * helmet.ThermalRange &&
                head.GetComponent<CustomInterface>()?.customInterfaceElementList is { Count: 1 } controls && controls[0].State)
                return true;
        }
        var scope = GuardOptics.HeldScope(guard, powered: true);
        return scope.Range > 0f && d2 <= scope.Range * scope.Range && scope.Covers(guard, delta);
    }

    private static bool InView(Character guard, Item? head, Vector2 delta, float d2, bool aiming = false)
    {
        if (d2 <= 80 * 80) return true;
        float cosHalfAngle = 0.174f;
        if (HasObstruction(guard,head,"ObstructVision_30".ToIdentifier())) cosHalfAngle = 0.966f;
        else if (HasObstruction(guard,head,"ObstructVision_45".ToIdentifier())) cosHalfAngle = 0.924f;
        Vector2 facing = new(guard.AnimController.Dir,0);
        Vector2 aim = guard.CursorWorldPosition - guard.WorldPosition;
        if ((aiming || guard.IsKeyDown(InputType.Aim)) && aim.LengthSquared() > 16) facing = Vector2.Normalize(aim);
        return Vector2.Dot(delta,facing) >= MathF.Sqrt(d2) * cosHalfAngle;
    }

    internal static bool CanInspect(Character guard, Vector2 point)
    {
        Vector2 delta = point - guard.WorldPosition;
        float d2 = delta.LengthSquared();
        if (d2 > 320 * 320 || guard.CharacterHealth.GetAfflictionStrengthByIdentifier("blind_hard".ToIdentifier()) > 0.5f ||
            !InView(guard,guard.Inventory.GetItemInLimbSlot(InvSlotType.Head),delta,d2)) return false;
        if (d2 > 140 * 140 && (CrossesSmoke(guard.WorldPosition,delta,d2) ||
            guard.CharacterHealth.GetAfflictionStrengthByIdentifier("m18_smoke".ToIdentifier()) > 0.05f)) return false;
        return true;
    }

    private static bool HasObstruction(Character guard, Item? head, Identifier tag) =>
        (head?.HasTag(tag) == true && !GuardSystem.HasOpenMask(head)) ||
        guard.Inventory.GetItemInLimbSlot(InvSlotType.RightHand)?.HasTag(tag) == true ||
        guard.Inventory.GetItemInLimbSlot(InvSlotType.LeftHand)?.HasTag(tag) == true;

    private static readonly Dictionary<Item, float> smokeClouds = new();
    internal static void Smoke(Item item, float effectRange)
    {
        bool fresh = !smokeClouds.ContainsKey(item);
        smokeClouds[item] = effectRange * 0.5f;
        if (fresh && GuardReplayRecorder.Enabled && item.CurrentHull is { } h)
        {
            // Attribute fresh smoke cloud to nearest alive player in the same/adjacent room if any.
            Character? closest = null;
            float bestD2 = 900f * 900f;
            foreach (var c in Character.CharacterList)
            {
                if (c.Removed || c.IsDead || !c.IsOnPlayerTeam || c.IsBot || c.Submarine != h.Submarine) continue;
                float d2 = Vector2.DistanceSquared(c.WorldPosition, item.WorldPosition);
                if (d2 < bestD2) { bestD2 = d2; closest = c; }
            }
            if (closest != null) GuardReplayRecorder.RecordPlayerAction(closest, h, "smoke");
        }
    }
    internal static void PruneSmoke()
    {
        foreach (var (item, _) in smokeClouds)
        {
            if (item.Removed || item.ParentInventory != null) { smokeClouds.Remove(item); }
        }
    }
    private static bool CrossesSmoke(Vector2 from, Vector2 delta, float lengthSquared)
    {
        foreach (var (item, radius) in smokeClouds)
        {
            if (item.Removed || item.ParentInventory != null) { continue; }
            Vector2 offset = item.WorldPosition - from;
            float t = Math.Clamp(Vector2.Dot(offset, delta) / lengthSquared, 0f, 1f);
            if ((offset - t * delta).LengthSquared() < radius * radius) { return true; }
        }
        return false;
    }

    internal static bool TryGetNearestSmoke(Character guard, out Vector2 smokePos, out float effectRadius,
        bool forEscape = false)
    {
        smokePos = default;
        effectRadius = 0;
        float bestD2 = float.MaxValue;
        foreach (var (item, radius) in smokeClouds)
        {
            if (item.Removed || item.ParentInventory != null || item.Submarine != guard.Submarine) continue;
            float d2 = Vector2.DistanceSquared(guard.WorldPosition, item.WorldPosition);
            // The sight blocker covers half the affliction range. Escape needs the full effect radius.
            float limit = forEscape ? radius * 2f + 120f : radius + 120f;
            if (d2 < limit * limit && d2 < bestD2)
            {
                bestD2 = d2;
                smokePos = item.WorldPosition;
                effectRadius = radius * 2f;
            }
        }
        return bestD2 < float.MaxValue;
    }

    internal static void SampleSteps()
    {
        double now = GameMain.GameSession.RoundDuration;
        foreach (Character c in Character.CharacterList)
        {
            if (!c.IsHuman || c.Removed || c.IsIncapacitated || !c.Enabled || c.AnimController is not HumanoidAnimController anim) { continue; }
            int phase = Math.Sign(Math.Sin(anim.WalkPos));
            var foot = steps.GetOrCreateValue(c);
            bool walking = anim.OnGround && !anim.InWater && !anim.IsClimbing && Math.Abs(anim.TargetMovement.X) >= 0.08f;
            // A walking animation against a wall is not a fresh footstep. Track actual
            // local travel even with full physics. Teleports and changing boats reset it.
            float x = c.Position.X;
            float dx = foot.Sub == c.Submarine && foot.LastX.HasValue ? Math.Abs(x - foot.LastX.Value) : float.PositiveInfinity;
            bool landed = GuardCombatPolicy.Footstep(ref foot.Travel, dx, walking, anim.SimplePhysicsEnabled,
                foot.Phase != 0 && phase != foot.Phase);
            foot.LastX = x;
            foot.Sub = c.Submarine;
            foot.Phase = phase;
            if (!landed || !walking || now - foot.Last < 0.13) { continue; }
            foot.Travel = 0;
            foot.Emitted++;
            foot.Last = now;
            Item? outer = c.Inventory.GetItemInLimbSlot(InvSlotType.OuterClothes);
            bool heavy = outer != null && heavySteps.GetValue(outer.Prefab, p => new HeavyStep(p)).Enabled;
            GuardSystem.Emit(c, c.WorldPosition, c.CurrentHull, CueKind.Footstep, heavy ? 800f : 500f);
        }
    }
    internal static bool CanAccountForStep(Character walker, GuardPlace heard)
    {
        if (walker.Submarine != heard.Sub || !steps.TryGetValue(walker,out var foot) || foot.Emitted == 0 ||
            GameMain.GameSession.RoundDuration - foot.Last > 0.35) return false;
        // The walker reports a coarse position. Another sound in the same time and cell can be mistaken for it.
        Vector2 local = GuardPlace.At(walker.Submarine,walker.WorldPosition).Local;
        Vector2 cell = new(MathF.Round(local.X / 160) * 160,MathF.Round(local.Y / 160) * 160);
        return Math.Abs(heard.Local.X - cell.X) <= 240 && Math.Abs(heard.Local.Y - cell.Y) <= 240;
    }

    internal static string DescribeSteps(Character c) => c.AnimController is HumanoidAnimController a
        ? $"id={c.ID} emitted={(steps.TryGetValue(c, out var foot) ? foot.Emitted : 0)} simple={a.SimplePhysicsEnabled} ground={a.OnGround} water={a.InWater} movement={a.TargetMovement.X:F2} x={c.Position.X:F0}"
        : "No humanoid gait.";

    private sealed class HeavyStep(ItemPrefab prefab)
    {
        internal readonly bool Enabled = prefab.ConfigElement.Element.Descendants().Any(e =>
            e.Name.LocalName.Equals("sprite", StringComparison.OrdinalIgnoreCase) &&
            e.GetAttributeString("sound", "").StartsWith("footstep_armor_heavy", StringComparison.OrdinalIgnoreCase));
    }
    private static readonly ConditionalWeakTable<ItemPrefab, HeavyStep> heavySteps = new();

    internal static bool TryHear(Character guard, Vector2 position, Hull? sourceHull, CueKind kind, float range, out GuardPlace place)
    {
        place = default;
        Vector2 delta = position - guard.WorldPosition;
        float dist = delta.Length();
        if (dist > range * (kind == CueKind.Footstep ? 3.5f : 1f)) { return false; }
        (float multiplier, float clear) = kind == CueKind.Footstep ? FootstepHearing(guard) : (1f, 0f);
        range *= multiplier;
        if (dist > range) { return false; }
        bool lowpass = guard.AnimController.HeadInWater || guard.LowPassMultiplier < 0.5f;
        Hull? listenerHull = guard.CurrentHull;
        bool behindDoor = sourceHull != listenerHull &&
            (sourceHull == null || listenerHull == null ||
             listenerHull.GetApproximateDistance(guard.WorldPosition, position, sourceHull, range) > range);
        bool muffled = lowpass || (behindDoor && dist > clear * range);
        // The client may still play a muffled channel. Treat faint signals as unrecognizable.
        if (muffled && dist > range * 0.65f) { return false; }
        float step = muffled ? 320 : 160;
        Vector2 offset = new(MathF.Round(delta.X / step) * step, MathF.Round(delta.Y / step) * step);
        place = GuardPlace.At(guard.Submarine, guard.WorldPosition + offset);
        return true;
    }

    private static (float, float) FootstepHearing(Character guard)
    {
        if (guard.HasEquippedItem("gssh01_headset".ToIdentifier())) { return (3.5f, 0.2f); }
        if (guard.HasEquippedItem("m32_headset".ToIdentifier())) { return (3f, 0.4f); }
        if (guard.HasEquippedItem("walker_headset".ToIdentifier())) { return (3f, 0.5f); }
        var id = guard.Inventory.GetItemInLimbSlot(InvSlotType.Head)?.Prefab.Identifier.Value;
        return id is "deep_fast_helmet_ghost_origin" or "deep_fast_helmet_ghost" ? (3.2f, 0.4f) : (1f, 0f);
    }

    // Integrated NPC T7 helmets have a single continuous equipment switch. Use its
    // real state and range. Other optics can have different slots and activation rules.
    private sealed class HelmetOptics(ItemPrefab prefab)
    {
        internal readonly float ThermalRange = prefab.Identifier.Value.EndsWith("_npc_thermalgoggles", StringComparison.Ordinal)
            ? prefab.ConfigElement.Element.Descendants().FirstOrDefault(e => e.Name.LocalName == "StatusHUD")?.GetAttributeFloat("range", 0f) ?? 0f
            : 0f;
        internal readonly float ScannerRange = prefab.Identifier == "healthscanner" ? 500f :
            prefab.ConfigElement.Element.Descendants().Any(e => e.Name.LocalName == "StatusEffect" &&
                e.GetAttributeString("type","") == "OnUse" && e.GetAttributeBool("showtexts",false))
            ? prefab.ConfigElement.Element.Descendants().FirstOrDefault(e => e.Name.LocalName == "StatusHUD")?.GetAttributeFloat("range",500f) ?? 0f : 0;
        internal readonly bool IntegratedScanner = prefab.Identifier.Value.EndsWith("_npc_healthscan",StringComparison.Ordinal);
        internal readonly bool Night = prefab.Identifier.Value.EndsWith("_npc_night4", StringComparison.Ordinal);
    }
    private static readonly ConditionalWeakTable<ItemPrefab, HelmetOptics> optics = new();
    internal static float ScannerRange(Character guard)
    {
        var head = guard.Inventory.GetItemInLimbSlot(InvSlotType.Head);
        if (head == null || head.Condition <= 0 || guard.CharacterHealth.GetAfflictionStrengthByIdentifier("blind_hard".ToIdentifier()) > 0.5f) return 0;
        var helmet = optics.GetValue(head.Prefab,p => new HelmetOptics(p));
        if (head.Prefab.Identifier == "healthscanner") return helmet.ScannerRange;
        if (helmet.IntegratedScanner)
            return head.GetComponent<CustomInterface>()?.customInterfaceElementList is { Count: 1 } controls && controls[0].State ? helmet.ScannerRange : 0;
        return GuardSystem.ScannerEnabled(head) && head.OwnInventory?.GetItemAt(0)?.Prefab.Identifier == "deep_healthscan_helmet" ? helmet.ScannerRange : 0;
    }
    private sealed class OpticsHold { internal double NvgUntil, LightUntil; }
    private static readonly ConditionalWeakTable<Character, OpticsHold> opticsHold = new();

    internal static bool HasActiveNightVision(Item? head)
    {
        if (head == null || head.Removed || head.Condition <= 0) return false;
        if (GuardSystem.HasNightVision(head)) return true;
        if (optics.GetValue(head.Prefab, p => new HelmetOptics(p)).Night &&
            head.GetComponent<CustomInterface>()?.customInterfaceElementList is { Count: 1 } controls)
            return controls[0].State;
        return false;
    }

    private static void SetFlashlight(Item item, bool on)
    {
        if (item.Removed || item.Condition <= 0) return;
        foreach (var comp in item.Components)
        {
            if (comp is not LightComponent light || !GuardOptics.IsTacticalFlashlight(item, light)) continue;
            if (light.IsOn == on) continue;
            light.IsOn = on;
#if SERVER
            item.CreateServerEvent(light);
#endif
        }
    }

    private static void PrepareFlashlights(Character guard, bool wantLight, bool brightNow, double now, OpticsHold hold)
    {
        if (wantLight) hold.LightUntil = now + 6.0;
        bool desired = wantLight || (!brightNow && now < hold.LightUntil);
        if (!wantLight && !brightNow && now >= hold.LightUntil) return;
        var inv = guard.Inventory;
        if (inv == null) return;
        for (int s = 0; s < inv.Capacity; s++)
        {
            var item = inv.GetItemAt(s);
            if (item == null || item.Removed || !guard.HasEquippedItem(item)) continue;
            SetFlashlight(item, desired);
            if (item.OwnInventory is { } own)
            {
                for (int k = 0; k < own.Capacity; k++)
                {
                    if (own.GetItemAt(k) is { Removed: false } sub) SetFlashlight(sub, desired);
                }
            }
        }
    }

    internal static float PrepareOptics(Character guard, bool investigate, Hull? focusHull = null)
    {
        if (guard.CharacterHealth.GetAfflictionStrengthByIdentifier("blind_hard".ToIdentifier()) > 0.5f) return 0;
        double now = GameMain.GameSession?.RoundDuration ?? 0;
        var hold = opticsHold.GetOrCreateValue(guard);
        float rangeHere = VisibleRange(guard);
        bool darkHere = rangeHere < 800f;
        bool inSmoke = guard.CharacterHealth.GetAfflictionStrengthByIdentifier("m18_smoke".ToIdentifier()) > 0.05f ||
            TryGetNearestSmoke(guard, out _, out _) ||
            (focusHull != null && LineInSmoke(guard.WorldPosition, focusHull.WorldPosition));
        bool darkContext = darkHere || (investigate && ((focusHull != null && VisibleRangeHull(focusHull) < 800f) || HasDarkAdjacentHull(guard.CurrentHull)));
        float thermal = 0f;
        bool nvgOn = false;
        Item? head = guard.Inventory.GetItemInLimbSlot(InvSlotType.Head);
        if (head != null && head.Condition > 0)
        {
            var helmet = optics.GetValue(head.Prefab, p => new HelmetOptics(p));
            if ((helmet.Night || helmet.IntegratedScanner || helmet.ThermalRange > 0) &&
                head.GetComponent<CustomInterface>() is { } controls &&
                controls.customInterfaceElementList.Count == 1)
            {
                var toggle = controls.customInterfaceElementList[0];
                bool use;
                if (helmet.Night)
                {
                    if (darkContext) hold.NvgUntil = now + 6.0;
                    use = darkContext || now < hold.NvgUntil;
                }
                else if (helmet.ThermalRange > 0)
                {
                    bool wantThermal = investigate || darkHere || inSmoke;
                    if (wantThermal) hold.NvgUntil = now + 6.0;
                    use = wantThermal || now < hold.NvgUntil;
                }
                else use = investigate;
                if (toggle.State != use)
                {
                    controls.TickBoxToggled(toggle, use);
#if SERVER
                    head.CreateServerEvent(controls);
#endif
                }
                if (toggle.State)
                {
                    if (helmet.Night) nvgOn = true;
                    thermal = helmet.ThermalRange;
                }
            }
            else if (GuardSystem.HasNightVision(head)) nvgOn = true;
        }
        PrepareFlashlights(guard, !nvgOn && thermal <= 0f && darkContext, rangeHere >= 1100f || nvgOn || thermal > 0f, now, hold);
        return thermal;
    }
    internal static void Clear() { GuardOptics.Clear(); lightRanges.Clear(); steps.Clear(); heavySteps.Clear(); optics.Clear(); smokeClouds.Clear(); }
}
