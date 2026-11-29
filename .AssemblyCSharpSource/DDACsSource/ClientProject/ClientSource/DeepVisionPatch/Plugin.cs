using Barotrauma.Lights;
using Microsoft.Xna.Framework.Graphics;


namespace DeepVisionPatch
{
    partial class DeepVisionPatch
    {
        // Texture creators - initialized during OnLoadCompleted
        public static CreateViewTexture ViewTexture { get; } = new CreateViewTexture();
        private static CreateNightVisionTexture GreenNightVisionTexture { get; } = new CreateNightVisionTexture();
        private static CreateNightVisionTexture BlueNightVisionTexture { get; } = new CreateNightVisionTexture();

        public static CreateNightVisionTexture CurrentNVTexture 
        { 
            get
            {
                if (DeepDivingArmory.PluginSettings.GetString("NVGColorMode", "Green") == "Blue") { return BlueNightVisionTexture; }
                return GreenNightVisionTexture;
            }
        }

        private static readonly ConditionalWeakTable<StatusEffect, object> actionOwners = new();

        internal static void RegisterActions(IStatusEffectService service)
        {
            Register("NightVision_On", item => NightVisionPatch.HandleNightVision(item, true));
            Register("NightVision_Off", item => NightVisionPatch.HandleNightVision(item, false));
            Register("ALTYN_Open", item => HelmetMaskPatch.HandleHelmetMask(item, true));
            Register("ALTYN_Origin", item => HelmetMaskPatch.HandleHelmetMask(item, false));
            Register("MASKA_Open", item => HelmetMaskPatch.HandleHelmetMask(item, true));
            Register("MASKA_Origin", item => HelmetMaskPatch.HandleHelmetMask(item, false));

            void Register(string name, Action<Item> apply) => service.RegisterAction(
                new StatusEffectActionFactory("DDA_" + name, (effect, _) =>
                {
                    actionOwners.GetOrCreateValue(effect);
                    return new HelmetAction(apply);
                }));
        }

        internal static void RemoveActions()
        {
            // The service removes factories only. Existing effects keep their instantiated actions.
            foreach (var (effect, _) in actionOwners)
            {
                effect.statusEffectActions.RemoveAll(static action => action is HelmetAction);
            }
            actionOwners.Clear();
        }

        private sealed class HelmetAction(Action<Item> apply) : IStatusEffectAction
        {
            public void Apply(StatusEffectParams effect)
            {
                if (effect.Entity is Item item) { apply(item); }
            }
        }

        internal static void LoadTextures()
        {
            ViewTexture.Initialize(GameMain.GraphicsDeviceManager.GraphicsDevice, 256);
            GreenNightVisionTexture.Initialize(GameMain.GraphicsDeviceManager.GraphicsDevice, new Color(55, 210, 90, 100));
            BlueNightVisionTexture.Initialize(GameMain.GraphicsDeviceManager.GraphicsDevice, new Color(65, 145, 225, 100));
        }

        internal static void ClearRound()
        {
            NightVisionPatch.RemoveNightVisionLight();
            NightVisionPatch.NightVisionStatus.Clear();
            HelmetMaskPatch.MaskStatus.Clear();
        }

        internal static void DisposeTextures()
        {
            ViewTexture.Dispose();
            GreenNightVisionTexture.Dispose();
            BlueNightVisionTexture.Dispose();
        }
    }

    [HarmonyPatch(typeof(LightManager), nameof(LightManager.ClearLights))]
    public static class Patch_LightManager_ClearLights
    {
        public static void Prefix()
        {
            NightVisionPatch.RemoveNightVisionLight();
            NightVisionPatch.NightVisionStatus.Clear();
        }
    }

    [HarmonyPatch(typeof(LightManager),nameof(LightManager.UpdateObstructVision))]
    public static class Patch_LightManager_UpdateObstructVision
    {
        public static float FieldOfView { get; set; } = MathF.PI * 8 / 9; // Default to 8/9 PI degrees
        
        // 恒定视野字典
        public static readonly Dictionary<string, float> ObstructVision = new Dictionary<string, float>
        {
            ["ObstructVision_30"] = MathF.PI / 6,
            ["ObstructVision_45"] = MathF.PI / 4
        };
        public static IEnumerable<CodeInstruction> Transpiler(IEnumerable<CodeInstruction> instructions)
        {
            List<CodeInstruction> codes = new List<CodeInstruction>(instructions);
            MethodInfo whiteGetter = AccessTools.Method(typeof(Color), "get_White")
                ?? throw new InvalidOperationException("DeepVisionPatch: Color.get_White was not found.");
            MethodInfo clearMethod = AccessTools.Method(typeof(GraphicsDevice), nameof(GraphicsDevice.Clear), new[] { typeof(Color) })
                ?? throw new InvalidOperationException("DeepVisionPatch: GraphicsDevice.Clear(Color) was not found.");
            MethodInfo helperMethod = AccessTools.Method(
                typeof(Patch_LightManager_UpdateObstructVision),
                nameof(DrawDdaVisionOrClear),
                new[] { typeof(GraphicsDevice), typeof(Color), typeof(LightManager), typeof(SpriteBatch), typeof(Camera), typeof(Vector2) })
                ?? throw new InvalidOperationException("DeepVisionPatch: DDA vision helper was not found.");

            int clearIndex = -1;
            for (int i = 0; i + 1 < codes.Count; i++)
            {
                bool white = IsCall(codes[i]) && Equals(codes[i].operand, whiteGetter);
                bool clear = IsCall(codes[i + 1]) && Equals(codes[i + 1].operand, clearMethod);
                if (!white || !clear) { continue; }
                if (clearIndex >= 0)
                {
                    throw new InvalidOperationException("DeepVisionPatch: UpdateObstructVision has multiple Color.White clear anchors.");
                }
                clearIndex = i + 1;
            }

            if (clearIndex < 0)
            {
                throw new InvalidOperationException("DeepVisionPatch: UpdateObstructVision Color.White clear anchor was not found.");
            }

            CodeInstruction clearInstruction = codes[clearIndex];
            clearInstruction.opcode = OpCodes.Call;
            clearInstruction.operand = helperMethod;
            codes.InsertRange(clearIndex, new[]
            {
                new CodeInstruction(OpCodes.Ldarg_0),
                new CodeInstruction(OpCodes.Ldarg_2),
                new CodeInstruction(OpCodes.Ldarg_3),
                new CodeInstruction(OpCodes.Ldarg_S, (byte)4)
            });
            return codes;
        }

        private static bool IsCall(CodeInstruction instruction)
            => instruction.opcode == OpCodes.Call || instruction.opcode == OpCodes.Callvirt;

        private static bool HasDdaTag(Item? item, string tag)
            => item?.HasTag(tag.ToIdentifier()) == true && DeepDivingArmory.SupporterPack.Owns(item.Prefab.ContentPackage, DeepDivingArmory.Plugin.Package);

        private static void DrawDdaVisionOrClear(
            GraphicsDevice graphics,
            Color fallbackColor,
            LightManager lightManager,
            SpriteBatch spriteBatch,
            Camera cam,
            Vector2 lookAtPosition)
        {
            Character character = Character.Controlled;
            if (character == null)
            {
                graphics.Clear(fallbackColor);
                return;
            }

            Item rightHand = character.Inventory.GetItemInLimbSlot(InvSlotType.RightHand);
            Item leftHand = character.Inventory.GetItemInLimbSlot(InvSlotType.LeftHand);
            Item? headItem = character.Inventory.GetItemInLimbSlot(InvSlotType.Head);
            bool hasDdaWeaponInHand = HasDdaTag(rightHand, "weapon") || HasDdaTag(leftHand, "weapon");
            bool hasDdaObstructVisionInHand = HasDdaTag(rightHand, "ObstructVision") || HasDdaTag(leftHand, "ObstructVision");
            bool hasDdaObstructVisionItem = hasDdaObstructVisionInHand || HasDdaTag(headItem, "ObstructVision");
            if (!hasDdaWeaponInHand && !hasDdaObstructVisionItem)
            {
                graphics.Clear(fallbackColor);
                return;
            }

            if (!hasDdaObstructVisionItem && (!character.IsKeyDown(InputType.Aim) || !character.CanAim))
            {
                graphics.Clear(fallbackColor);
                return;
            }

            foreach (KeyValuePair<ushort, bool> maskStatus in HelmetMaskPatch.MaskStatus)
            {
                if (headItem != null && headItem.ID == maskStatus.Key && !hasDdaObstructVisionInHand)
                {
                    if (maskStatus.Value && !character.IsKeyDown(InputType.Aim))
                    {
                        graphics.Clear(fallbackColor);
                        return;
                    }
                    if (maskStatus.Value)
                    {
                        headItem = null;
                        hasDdaObstructVisionItem = false;
                        if (!hasDdaWeaponInHand)
                        {
                            graphics.Clear(fallbackColor);
                            return;
                        }
                    }
                }
            }

            if (hasDdaObstructVisionItem)
            {
                float minVal = MathF.PI;
                foreach (KeyValuePair<string, float> kvp in ObstructVision)
                {
                    if (HasDdaTag(headItem, kvp.Key) && kvp.Value < minVal)
                    {
                        minVal = kvp.Value;
                    }
                    if (HasDdaTag(rightHand, kvp.Key) || HasDdaTag(leftHand, kvp.Key))
                    {
                        if (kvp.Value < minVal) minVal = kvp.Value;
                    }
                    FieldOfView = minVal;
                }
            }
            else
            {
                float offsetMin = 256f;
                float offsetMax = 540f;
                float neededOffset = MathHelper.Clamp(Screen.Selected.Cam.OffsetAmount, offsetMin, offsetMax);
                float minFov = MathF.PI / 6;
                float maxFov = MathF.PI * 8 / 9;
                float t = MathHelper.Clamp((neededOffset - offsetMin) / (offsetMax - offsetMin), 0f, 1f);
                FieldOfView = maxFov - (maxFov - minFov) * t;
            }

            graphics.Clear(Color.Black);
            Vector2 diff = lookAtPosition - LightManager.ViewTarget.WorldPosition;
            diff.Y = -diff.Y;
            if (diff.LengthSquared() > 20.0f * 20.0f) { lightManager.losOffset = diff; }
            float rotation = MathUtils.VectorToAngle(lightManager.losOffset);

            const float MaxOffset = 256.0f;
            const float CursorClearance = 128.0f;
            Texture2D textureCircle = DeepVisionPatch.ViewTexture.GetTextureCircle();
            float MinHorizontalScale = MathHelper.Lerp(5f, 1.5f, 0);
            float MaxHorizontalScale = MinHorizontalScale * 5f;
            float VerticalScale = MathHelper.Lerp(4.0f, 1.25f, 0);

            float circleOriginStartPosition = textureCircle.Width / 2f;

            Limb? headLimb = character.AnimController.GetLimb(LimbType.Head);
            if (headLimb == null)
            {
                graphics.Clear(fallbackColor);
                return;
            }
            Vector2 headPosition = headLimb.WorldPosition;

            Vector2 scale = new Vector2(
                MathHelper.Clamp((lightManager.losOffset.Length() + CursorClearance) / MaxOffset, MinHorizontalScale, MaxHorizontalScale),
                VerticalScale);

            spriteBatch.Begin(SpriteSortMode.Deferred, samplerState: SamplerState.LinearClamp, transformMatrix: cam.Transform * Matrix.CreateScale(new Vector3(GameSettings.CurrentConfig.Graphics.LightMapScale, GameSettings.CurrentConfig.Graphics.LightMapScale, 1.0f)));
            DeepVisionPatch.ViewTexture.DrawSector(spriteBatch, new Vector2(headPosition.X, -headPosition.Y), rotation,
                scale, FieldOfView, new Color(255, 255, 255, 30));
            spriteBatch.Draw(textureCircle, new Vector2(headPosition.X, -headPosition.Y + 70f), null, Color.White, 0f,
                new Vector2(circleOriginStartPosition, textureCircle.Height / 2), new Vector2(0.35f, 0.45f), SpriteEffects.None, 1.0f);
            spriteBatch.End();
        }
    }
}
