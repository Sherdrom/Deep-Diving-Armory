using System.Xml.Linq;
using Microsoft.Xna.Framework.Graphics;

namespace MissionEnemyRadar;

/// <summary>
/// 回合内检测到声明了 <c>deep_enable_enemyRadar="true"</c> 的任务后即常驻启用，
/// 任务完成后触发的增援仍属于本回合；存活且未声明 <c>deep_exclude_enemyRadar="true"</c> 的
/// 深潜敌人数量在 1~2 之间时在屏幕中心绘制方位标记，标出每名剩余敌人的方位与距离；下个回合自动关闭。
/// 纯客户端功能，单机与多人通用，不产生网络消息。
/// </summary>
internal static class EnemyRadar
{
    private const string LogPrefix = "[MissionEnemyRadar] ";
    private const string EnableMissionAttribute = "deep_enable_enemyRadar";
    private const string ExcludeNpcAttribute = "deep_exclude_enemyRadar";

    // Swap whole sets on Warm so readers never observe a half-built rule set.
    private static HashSet<uint> enabledMissionIds = new();
    private static HashSet<Identifier> excludedNpcIds = new();
    private static string? lastSignature;

    private const int MaxRemaining = 2;
    private const float ScanInterval = 0.5f;

    // 固定像素半径 400，不随分辨率/UI缩放变化；
    // 仅当屏幕较短边放不下时按屏幕尺寸收敛，避免箭头被裁到屏幕外。
    private const float RingRadius = 400f;

    // 复用列表，避免每次扫描产生新分配。
    private static readonly List<Character> trackedEnemies = new();

    private static float scanTimer;
    private static bool activated;
    private static bool visible;
    private static GameSession? lastSession;

    internal static void Update(float deltaTime)
    {
        // 单机「重试」走 LoadPreviousSave 直接重新读档，不会触发回合结束钩子（PluginRoundEndedDelegate）；
        // 读档/重试/切存档都会创建新的 GameSession，这里通过会话实例变化自行复位常驻开关。
        GameSession? session = GameMain.GameSession;
        if (!ReferenceEquals(session, lastSession))
        {
            lastSession = session;
            activated = false;
            trackedEnemies.Clear();
            visible = false;
            scanTimer = 0f;
        }

        scanTimer -= deltaTime;
        if (scanTimer > 0f) { return; }
        scanTimer = ScanInterval;

        // 模组设置中的开关（Config/PluginSettings.xml），关闭时立即停用并复位状态。
        if (!DeepDivingArmory.PluginSettings.GetBool("MissionEnemyRadar", true))
        {
            activated = false;
            trackedEnemies.Clear();
            visible = false;
            return;
        }

        // 一旦本回合检测到目标任务就常驻启用：
        // 任务完成后仍会触发增援，因此不能因 mission.Completed 而关闭统计。
        if (FindTargetMission() is not null)
        {
            activated = true;
        }

        if (!activated)
        {
            trackedEnemies.Clear();
            visible = false;
            return;
        }

        trackedEnemies.Clear();
        foreach (Character character in Character.CharacterList)
        {
            if (character.Removed || character.IsDead) { continue; }
            // 排除玩家队伍（Team1），只统计任务敌方阵营。
            if (character.TeamID == CharacterTeamType.Team1) { continue; }

            if (!TalentsEnemy.EnemyTalentsPatch.IsAnyDeepEnemy(character)) { continue; }
            if (IsExcludedNpc(character)) { continue; }

            trackedEnemies.Add(character);
        }

        if (trackedEnemies.Count == 0 || trackedEnemies.Count > MaxRemaining)
        {
            trackedEnemies.Clear();
            visible = false;
        }
        else
        {
            visible = true;
        }
    }

    /// <summary>
    /// 扫描任务与 NPC XML，预热 <c>deep_enable_enemyRadar</c> 与 <c>deep_exclude_enemyRadar</c> 规则缓存。
    /// 在 <c>OnContentLoaded</c> 与 <c>RoundStarted</c> 均调用，确保后加载扩展包（如 SupporterPack）同样生效。
    /// </summary>
    internal static void Warm()
    {
        var missions = new HashSet<uint>();
        var missionNames = new List<string>();
        foreach (MissionPrefab prefab in MissionPrefab.Prefabs)
        {
            if (prefab is null || prefab.UintIdentifier == 0) { continue; }
            if (!TryParseBoolAttribute(
                    prefab.ConfigElement,
                    EnableMissionAttribute,
                    $"mission \"{prefab.Identifier}\"",
                    prefab.ContentPackage))
            {
                continue;
            }
            missions.Add(prefab.UintIdentifier);
            missionNames.Add(prefab.Identifier.Value);
        }

        var excludedNpcs = new HashSet<Identifier>();
        var excludedNames = new List<string>();
        foreach (NPCSet set in NPCSet.Sets)
        {
            if (set.Humans.IsDefaultOrEmpty) { continue; }
            foreach (HumanPrefab prefab in set.Humans)
            {
                if (prefab is null || prefab.Identifier.IsEmpty) { continue; }
                if (!TryParseBoolAttribute(
                        prefab.Element,
                        ExcludeNpcAttribute,
                        $"npc \"{prefab.Identifier}\"",
                        prefab.ContentPackage))
                {
                    continue;
                }
                if (excludedNpcs.Add(prefab.Identifier))
                {
                    excludedNames.Add(prefab.Identifier.Value);
                }
            }
        }

        enabledMissionIds = missions;
        excludedNpcIds = excludedNpcs;

        missionNames.Sort(StringComparer.OrdinalIgnoreCase);
        excludedNames.Sort(StringComparer.OrdinalIgnoreCase);
        string signature = $"{string.Join(",", missionNames)}|{string.Join(",", excludedNames)}";
        if (signature == lastSignature) { return; }
        lastSignature = signature;

        DebugConsole.NewMessage(
            $"{LogPrefix}{missions.Count} mission(s) enabled ({EnableMissionAttribute}), " +
            $"{excludedNpcs.Count} npc(s) excluded ({ExcludeNpcAttribute}).");
    }

    private static bool TryParseBoolAttribute(XElement? element, string name, string owner, ContentPackage? contentPackage)
    {
        if (element is null) { return false; }

        XAttribute? attribute = GetAttributeIgnoreCase(element, name);
        if (attribute is null) { return false; }

        string value = attribute.Value.Trim();
        if (value.Equals("true", StringComparison.OrdinalIgnoreCase)) { return true; }
        if (value.Equals("false", StringComparison.OrdinalIgnoreCase)) { return false; }

        DebugConsole.ThrowError(
            $"{LogPrefix}{owner} has an invalid {name} value \"{attribute.Value}\" (expected true or false); it is ignored.",
            contentPackage: contentPackage);
        return false;
    }

    private static XAttribute? GetAttributeIgnoreCase(XElement element, string name)
    {
        foreach (XAttribute attr in element.Attributes())
        {
            if (attr.Name.LocalName.Equals(name, StringComparison.OrdinalIgnoreCase))
            {
                return attr;
            }
        }
        return null;
    }

    private static bool IsExcludedNpc(Character character)
    {
        if (excludedNpcIds.Count == 0) { return false; }
        Identifier npcId = character.HumanPrefab?.Identifier ?? Identifier.Empty;
        if (npcId.IsEmpty && character.Info is not null)
        {
            npcId = character.Info.HumanPrefabIds.NpcIdentifier;
        }
        return !npcId.IsEmpty && excludedNpcIds.Contains(npcId);
    }

    private static Mission? FindTargetMission()
    {
        if (enabledMissionIds.Count == 0) { return null; }
        IEnumerable<Mission>? missions = GameMain.GameSession?.Missions;
        if (missions is null) { return null; }

        foreach (Mission mission in missions)
        {
            if (mission?.Prefab is { UintIdentifier: > 0 } prefab && enabledMissionIds.Contains(prefab.UintIdentifier))
            {
                return mission;
            }
        }

        return null;
    }

    internal static void ClearRules()
    {
        enabledMissionIds = new HashSet<uint>();
        excludedNpcIds = new HashSet<Identifier>();
        lastSignature = null;
    }

    internal static void Clear()
    {
        // 回合结束：解除常驻启用，下一个回合需重新检测到任务才会再次开启。
        activated = false;
        trackedEnemies.Clear();
        visible = false;
        scanTimer = 0f;
    }

    internal static void Draw(SpriteBatch spriteBatch)
    {
        if (!visible || trackedEnemies.Count == 0 || spriteBatch is null) { return; }
        if (GUI.DisableHUD) { return; }
        if (Screen.Selected != GameMain.GameScreen) { return; }
        if (Character.Controlled is not { IsDead: false } player) { return; }

        int screenWidth = GameMain.GraphicsWidth;
        int screenHeight = GameMain.GraphicsHeight;
        if (screenWidth <= 0 || screenHeight <= 0) { return; }

        Vector2 center = new(screenWidth / 2f, screenHeight / 2f);
        float radius = MathHelper.Min(RingRadius, MathHelper.Min(screenWidth, screenHeight) * 0.5f - 28f);
        float pulse = 0.6f + 0.4f * MathF.Sin((float)Timing.TotalTime * 5f);

        // 圆环与刻度不再绘制（完全透明），只保留敌人方位标记，避免遮挡视野。

        Vector2 playerPosition = player.WorldPosition;
        foreach (Character enemy in trackedEnemies)
        {
            if (enemy.Removed || enemy.IsDead) { continue; }

            Vector2 diff = enemy.WorldPosition - playerPosition;
            float angle = MathUtils.VectorToAngle(diff);
            // 屏幕坐标 Y 轴向下，方向向量取反与 GUI.DrawIndicator 保持一致。
            Vector2 dir = new((float)Math.Cos(angle), -(float)Math.Sin(angle));

            // 环上红色刻度与外侧箭头。
            // 箭头旋转必须用屏幕空间方向角（Y 轴向下），与 GUI.DrawIndicator 的写法一致，
            // 直接用世界空间 angle 会导致箭头上下方向镜像、指向圆内。
            GUI.DrawLine(spriteBatch, center + dir * (radius - 8f), center + dir * (radius + 8f), Color.Red * pulse, width: 2);
            GUI.Arrow.Draw(spriteBatch, center + dir * (radius + 20f), Color.Red * pulse,
                rotate: MathUtils.VectorToAngle(dir) + MathHelper.PiOver2, scale: 0.5f);

            int meters = (int)Math.Round(diff.Length() * Physics.DisplayToRealWorldRatio);
            string label = $"{meters}m";
            Vector2 textSize = GUIStyle.SmallFont.MeasureString(label);
            Vector2 textPos = center + dir * (radius + 46f) - textSize * 0.5f;
            textPos.X = Math.Clamp(textPos.X, 4f, screenWidth - textSize.X - 4f);
            textPos.Y = Math.Clamp(textPos.Y, 4f, screenHeight - textSize.Y - 4f);
            GUI.DrawString(spriteBatch, textPos, label, Color.White * pulse,
                backgroundColor: Color.Black * 0.5f, backgroundPadding: 2, font: GUIStyle.SmallFont);
        }
    }
}

[HarmonyPatch(typeof(GUI), nameof(GUI.Draw), new Type[] { typeof(Camera), typeof(SpriteBatch) })]
internal static class MissionEnemyRadarGuiPatch
{
    private static void Postfix(SpriteBatch spriteBatch) => EnemyRadar.Draw(spriteBatch);
}
