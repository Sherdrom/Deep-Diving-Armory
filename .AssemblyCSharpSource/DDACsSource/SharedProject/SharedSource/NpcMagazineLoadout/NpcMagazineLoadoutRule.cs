namespace NpcMagazineLoadout;

/// <summary>
/// Ammo policy for virtual magazines handed out with NPCs and crew jobs.
/// Ported from Lua/Scripts/PeachTechnology/AmmoFill/NpcMagazineLoadout.lua (config tables only).
///
/// Identity comes from <c>HumanPrefab.Identifier</c> (the npcset prefab, not the spawned character's
/// base prefab). Crew jobs use <c>Job.Prefab.Identifier</c>. A magazine takes the first candidate that
/// the VCE magazine accepts; unconfigured identities are left empty on purpose, like the Lua original.
/// </summary>
internal static class NpcMagazineLoadoutRule
{
    /// <summary>Every magazine in NewMag.xml carries this tag; MF factory magazines do not.</summary>
    internal const string MagazineTag = "deep_virtualmagazine";

    /// <summary>Delay before processing, so the ItemSet items and the inner virtual container exist.</summary>
    internal const float ProcessDelay = 0.5f;

    internal static readonly Identifier MagazineTagId = MagazineTag.ToIdentifier();

    private static readonly Dictionary<string, string[]> NpcAmmo = new(StringComparer.OrdinalIgnoreCase)
    {
        ["deep_co_soldier"] = ["556x45round_tit", "762x51round_tit", "57x28round_tit"],
        ["deep_co_soldier_elite"] = ["556x45round_tit", "762x51round_tit", "57x28round_tit"],
        ["deep_co_striker"] = ["45acpround_tit"],
        ["deep_co_striker_elite"] = ["45acpround_tit"],
        ["deep_co_heavy"] = ["556x45round_tit", "57x28round_tit"],
        ["deep_co_heavy_elite"] = ["556x45round_tit", "57x28round_tit"],
        ["deep_co_sniper"] = ["338lmround_tit", "762x51round_tit", "127x99round_tit", "45acpround_tit"],
        ["deep_co_sniper_elite"] = ["338lmround_tit", "762x51round_tit", "127x99round_tit", "45acpround_tit"],
        ["deep_co_grenadier"] = ["556x45round_tit", "45acpround_tit"],
        ["deep_co_grenadier_elite"] = ["556x45round_tit", "45acpround_tit"],
        ["deep_co_leader"] = ["762x51round_tit", "556x45round_tit", "545x39round_tit", "127x99round_tit", "57x28round_tit"],
        ["deep_co_leader_elite"] = ["762x51round_tit", "556x45round_tit", "545x39round_tit", "127x99round_tit", "57x28round_tit"],
        ["deep_co_blaster"] = ["45acpround_tit"],
        ["deep_co_blaster_elite"] = ["45acpround_tit"],
        ["deep_co_hunter_elite"] = ["556x45round_tit", "762x51round_tit"],
        ["deep_pirate_rookie"] = ["9x19round_lead", "45acpround_lead", "762x39round_lead", "9x18round_lead"],
        ["deep_pirate_soldier"] = ["762x39round_lead", "545x39round", "762x63round_lead", "9x19round_lead", "45acpround_lead"],
        ["deep_pirate_soldier_elite"] = ["762x39round_lead", "545x39round", "762x63round_lead", "9x19round_lead", "45acpround_lead"],
        ["deep_pirate_scout"] = ["45acpround_lead", "9x19round_lead"],
        ["deep_pirate_scout_elite"] = ["45acpround_lead", "9x19round_lead"],
        ["deep_pirate_heavy"] = ["762x39round_lead", "545x39round", "792x57round_lead", "9x19round_lead"],
        ["deep_pirate_heavy_elite"] = ["762x39round_lead", "545x39round", "792x57round_lead", "9x19round_lead"],
        ["deep_pirate_leader_easy"] = ["556x45round", "303round_lead", "762x54rround_lead", "762x51round_lead", "45acpround_lead"],
        ["deep_pirate_leader_normal"] = ["556x45round", "303round_lead", "762x51round_lead", "762x39round_lead", "45acpround_lead"],
        ["deep_pirate_leader_normal_elite"] = ["556x45round", "303round_lead", "762x51round_lead", "762x39round_lead", "45acpround_lead"],
        ["deep_pirate_leader_hard"] = ["762x39round_lead", "303round_lead", "9x19round_tit", "45acpround_lead"],
        ["deep_pirate_leader_hard_elite"] = ["762x39round_lead", "762x54rround_lead", "762x51round_lead", "45acpround_lead"],
        ["deep_pirate_hunter_elite"] = ["9x39round_lead", "45acpround_lead"],
        ["deep_grizzlies_team_juggernaut"] = ["545x39round_phy", "9x19round_phy"],
        ["deep_grizzlies_team_juggernaut_elite"] = ["545x39round_7n39", "9x19round_phy"],
        ["deep_grizzlies_political_commissar"] = ["50swround_lead", "9x19round_phy"],
        ["deep_grizzlies_political_commissar_elite"] = ["50swround_lead", "9x19round_phy"],
        ["deep_grizzlies_machinegun_fort"] = ["762x54rround_lead", "9x19round_phy"],
        ["deep_grizzlies_machinegun_fort_elite"] = ["792x57round_lead", "9x19round_phy"],
        ["deep_grizzlies_heavy_gunner"] = ["127x99round_phy", "9x19round_phy"],
        ["deep_grizzlies_heavy_gunner_elite"] = ["9x19round_phy"],
        ["deep_grizzlies_heavy_gl"] = ["545x39round_phy", "9x19round_phy"],
        ["deep_grizzlies_heavy_gl_elite"] = ["545x39round_phy", "9x19round_phy"],
        ["deep_grizzlies_leader"] = ["545x39round_7n39", "9x19round_phy"],
        ["deep_grizzlies_leader_elite"] = ["127x99round_lead", "9x19round_phy"],
        ["deep_grizzlies_hunter_elite"] = ["9x39round_fu", "127x55round_FU"],
        ["deep_separatist_soldier_moderate"] = ["9x18round_lead", "545x39round_tit", "762x39round_tit", "556x45round_tit"],
        ["deep_separatist_striker_moderate"] = ["45acpround_lead"],
        ["deep_separatist_heavy_moderate"] = ["9x19round_tit", "45acpround_tit"],
        ["deep_separatist_sniper_moderate"] = ["338lmround_tit", "762x51round_tit", "45acpround_tit"],
        ["deep_separatist_grenadier_moderate"] = ["9x19round_tit", "45acpround_lead"],
        ["deep_separatist_blaster_moderate"] = ["45acpround_lead"],
        ["deep_separatist_soldier_hard"] = ["545x39round_phy", "338lmround_tit", "45acpround_tit"],
        ["deep_separatist_striker_hard"] = ["45acpround_lead"],
        ["deep_separatist_heavy_hard"] = ["545x39round_tit", "556x45round_tit", "45acpround_tit"],
        ["deep_separatist_leader_hard"] = ["556x45round_phy", "545x39round_tit", "762x51round_tit", "338lmround_tit", "45acpround_tit"],
        ["deep_separatist_sniper_hard"] = ["338lmround_tit", "762x51round_tit", "127x99round_tit", "45acpround_lead"],
        ["deep_separatist_grenadier_hard"] = ["57x28round_tit", "45acpround_lead"],
        ["deep_separatist_blaster_hard"] = ["45acpround_lead"],
        ["deep_separatist_soldier_elite"] = ["545x39round_phy", "338lmround_tit", "45acpround_tit"],
        ["deep_separatist_striker_elite"] = ["45acpround_lead"],
        ["deep_separatist_heavy_elite"] = ["545x39round_tit", "556x45round_tit", "45acpround_tit"],
        ["deep_separatist_sniper_elite"] = ["338lmround_tit", "762x51round_tit", "127x99round_tit", "45acpround_lead"],
        ["deep_separatist_grenadier_elite"] = ["57x28round_tit", "45acpround_lead"],
        ["deep_separatist_blaster_elite"] = ["45acpround_lead"],
        ["deep_separatist_leader_elite"] = ["556x45round_phy", "545x39round_tit", "762x51round_tit", "338lmround_tit", "45acpround_tit"],
        ["deep_separatist_hunter_elite"] = ["9x39round_du"],
        ["deep_ghost_Fearless_Vanguard"] = ["57x28round_phy", "46x30round_phy", "9x19round_FU"],
        ["deep_ghost_Fearless_Vanguard_elite"] = ["57x28round_phy", "46x30round_phy", "9x19round_FU"],
        ["deep_ghost_sniper"] = ["57x28round_phy", "338lmround_tit", "762x51round_phy"],
        ["deep_ghost_sniper_elite"] = ["57x28round_phy", "127x99round_lead", "338lmround_phy", "762x51round_M61"],
        ["deep_ghost_special_forces"] = ["57x28round_phy", "556x45round_phy"],
        ["deep_ghost_special_forces_elite"] = ["57x28round_phy", "556x45round_phy"],
        ["deep_ghost_hunter_elite"] = ["57x28round_phy", "46x30round_fu", "556x45round_phy"],
        ["deep_ghost_leader"] = ["45acpround_phy", "762x51round_phy", "556x45round_phy"],
        ["deep_ghost_leader_elite"] = ["45acpround_phy", "762x51round_phy", "556x45round_phy"],
        ["deep_pigcat_easy"] = ["545x39round"],
        ["deep_pigcat_medium"] = ["545x39round_tit", "45acpround_lead"],
        ["deep_pigcat_reinforce_easy"] = ["545x39round", "9x18round_lead"],
        ["deep_pigcat_contract_room_pirate"] = ["9x39round_du", "9x18round_lead"],
        ["deep_recycler"] = ["9x39round_du", "9x18round_lead"],
        ["deep_mobile_city_typhoon_shop"] = ["9x19round_lead"],
        ["deep_pigcat_team_2r4g"] = ["9x39round_ap"],
        ["deep_pigcat_team_39"] = ["762x51round_M993"],
        ["deep_pigcat_team_50bro"] = ["556x45round_phy", "57x28round_phy"],
        ["deep_pigcat_team_alice"] = ["9x19round_phy"],
        ["deep_pigcat_team_baidi"] = ["9x39round_ap"],
        ["deep_pigcat_team_baidi_hunter"] = ["58x42round_ap"],
        ["deep_pigcat_team_baixi"] = ["58x42round_fu", "762x54rround_phy"],
        ["deep_pigcat_team_baka"] = ["556x45round_SSA_AP"],
        ["deep_pigcat_team_ben"] = ["9x19round_phy"],
        ["deep_pigcat_team_binary"] = ["58x42round_ap", "45acpround_phy"],
        ["deep_pigcat_team_cat_master"] = ["58x42round_du"],
        ["deep_pigcat_team_cifang"] = ["762x51round_M993", "9x19round_phy"],
        ["deep_pigcat_team_douzi"] = ["792x57round_AP"],
        ["deep_pigcat_team_FL"] = ["127x55round_FU", "50aeround_phy"],
        ["deep_pigcat_team_fl_hunter"] = ["762x51round_M993"],
        ["deep_pigcat_team_godfatherkeha"] = ["127x55round_FU", "57x28round_phy"],
        ["deep_pigcat_team_handong"] = ["57x28round_phy"],
        ["deep_pigcat_team_heyuanmu"] = ["762x51round_M993"],
        ["deep_pigcat_team_huohuade"] = ["9x39round_ap"],
        ["deep_pigcat_team_kuai"] = ["9x39round_ap"],
        ["deep_pigcat_team_ludao"] = ["762x51round_M993"],
        ["deep_pigcat_team_luoweier"] = ["127x99round_phy", "57x28round_phy"],
        ["deep_pigcat_team_man"] = ["792x57round_AP", "9x39round_ap"],
        ["deep_pigcat_team_mark"] = ["9x19round_phy"],
        ["deep_pigcat_team_noob"] = ["556x45round_SSA_AP"],
        ["deep_pigcat_team_peachhat"] = ["762x51round_M993", "9x19round_phy"],
        ["deep_pigcat_team_pigbig"] = ["9x19round_phy"],
        ["deep_pigcat_team_rat_snake"] = ["792x57round_AP"],
        ["deep_pigcat_team_renhan"] = ["9x18round_phy"],
        ["deep_pigcat_team_renhan_hunter"] = ["9x39round_ap", "50aeround_phy"],
        ["deep_pigcat_team_roger"] = ["556x45round_SSA_AP", "338lmround_AP"],
        ["deep_pigcat_team_ruarua"] = ["127x99round_phy"],
        ["deep_pigcat_team_taidian"] = ["762x51round_M993"],
        ["deep_pigcat_team_top"] = ["762x51round_M993"],
        ["deep_pigcat_team_tuanzi"] = ["762x39round_MAI_AP", "50swround_phy"],
        ["deep_pigcat_team_xianbei"] = ["9x39round_ap"],
        ["deep_pigcat_team_moonwolf"] = ["762x51round_M993"],
        ["deep_pigcat_team_thesun"] = ["762x39round_BP", "762x39round_MAI_AP"],
        ["deep_pigcat_team_thesun_hunter"] = ["762x39round_BP", "762x39round_MAI_AP"],
        ["deep_pigcat_team_xuefeng"] = ["792x33round_phy"],
        ["deep_pigcat_team_diluka"] = ["762x51round_depleted_uranium"],
        ["deep_pigcat_team_douzi_hunter"] = ["deep_12shell_phy"],
        ["deep_pigcat_team2_jiushang"] = ["50aeround_phy"],
        ["deep_pigcat_team2_xiaosong"] = ["50aeround_phy"],
        ["deep_pigcat_team2_xishen"] = ["762x51round_M993"],
        ["deep_pigcat_team_xiaochun"] = ["338lmround_AP"],
        ["deep_pigcat_team_xiaohua"] = ["50beowulfround_AP", "9x19round_phy"],
        ["deep_pigcat_team_yangpai"] = ["762x51round_M993"],
        ["deep_pigcat_team_yangtuo"] = ["50swround_phy"],
        ["deep_pigcat_team2_feiyu"] = ["127x99round_phy", "50aeround_phy"],
        ["deep_pigcat_team2_luosu"] = ["58x42round_ap", "45acpround_phy"],
        ["deep_pigcat_team2_meilisi"] = ["50swround_phy"],
        ["deep_pigcat_team2_qaz_75"] = ["9x39round_ap", "50swround_phy"],
        ["deep_pigcat_team2_qingning"] = ["762x39round_MAI_AP"],
        ["deep_pigcat_team2_qlocks"] = ["50swround_phy"],
        ["deep_pigcat_team2_ruangutou"] = ["762x54rround_phy", "9x18round_phy"],
        ["deep_pigcat_team2_super_sitelin"] = ["57x28round_fu", "9x19round_phy"],
        ["deep_pigcat_team2_tinqianxi"] = ["58x42round_ap", "762x54rround_FU"],
        ["deep_pigcat_team2_wuming"] = ["762x51round_phy"],
        ["deep_pigcat_team2_xiaoguang"] = ["9x39round_ap", "9x19round_phy"],
        ["deep_pigcat_team2_zhuxi"] = ["9x39round_fu"],
        ["armsdealer"] = ["9x18round_lead"],
        ["bandit"] = ["45acpround_lead", "9x19round_lead"],
        ["bandit_heavy"] = ["762x39round_lead", "545x39round", "9x19round_lead"],
        ["captain"] = ["44mground_lead"],
        ["hireablecoalitionsecurityofficer"] = ["556x45round"],
        ["hireablecoalitionsecurityofficerveteran"] = ["556x45round"],
        ["hireableseparatistsecurityofficer"] = ["762x39round_lead"],
        ["hireableseparatistsecurityofficerveteran"] = ["762x39round_lead"],
        ["hrmanager"] = ["9x19round_lead"],
        ["merchantarmory"] = ["9x19round_lead"],
        ["merchantcity"] = ["9x19round_lead"],
        ["merchantmilitary"] = ["9x19round_lead"],
        ["merchantmine"] = ["9x19round_lead"],
        ["merchantoutpost"] = ["9x19round_lead"],
        ["merchantresearch"] = ["9x19round_lead"],
        ["outpostmanager"] = ["44mground_lead"],
        ["outpostmanagercoalition"] = ["44mground_lead"],
        ["outpostmanagerseparatists"] = ["44mground_lead"],
        ["reactoroperator"] = ["9x19round_lead"],
        ["securitynpccoalition"] = ["556x45round", "9x19round_lead", "45acpround_lead"],
        ["securitynpcseparatists"] = ["545x39round", "762x39round_lead", "9x39round_lead", "9x18round_lead"],
        ["subupgradenpc"] = ["9x19round_lead"],
        ["watchman"] = ["556x45round"],
        ["watchmanseparatist"] = ["545x39round"],
    };

    /// <summary>Crew jobs (player start / new hires): first compatible round per magazine.</summary>
    private static readonly Dictionary<string, string[]> CrewAmmo = new(StringComparer.OrdinalIgnoreCase)
    {
        ["captain"] = ["45acpround_lead", "44mground_lead"],
        ["engineer"] = ["9x19round_lead", "45acpround_lead"],
        ["mechanic"] = ["9x19round_lead", "45acpround_lead"],
        ["securityofficer"] = ["762x39round_lead", "556x45round", "45acpround_lead"],
    };

    /// <summary>Team1 is the player team; only these identities get NPC ammo anyway (event support).</summary>
    private static readonly HashSet<string> Team1Whitelist = new(StringComparer.OrdinalIgnoreCase)
    {
        "deep_pigcat_reinforce_easy",
    };

    /// <summary>Magazine identifier to forced ammo; wins over the tables and skips compatibility.</summary>
    private static readonly Dictionary<string, string> MagOverrides = new(StringComparer.OrdinalIgnoreCase)
    {
        // ["deep_556x45_virtual_30_stanag"] = "556x45round_tit",
    };

    /// <summary>Null means unconfigured identities are left alone (Lua DefaultAmmo/DefaultCrewAmmo).</summary>
    private static readonly string[]? DefaultAmmo = null;
    private static readonly string[]? DefaultCrewAmmo = null;

    internal static bool HasOverrides => MagOverrides.Count > 0;

    internal static string[]? GetNpcAmmo(string identity) =>
        NpcAmmo.TryGetValue(identity, out string[]? ammo) ? ammo : DefaultAmmo;

    internal static string[]? GetCrewAmmo(string jobIdentifier) =>
        CrewAmmo.TryGetValue(jobIdentifier, out string[]? ammo) ? ammo : DefaultCrewAmmo;

    internal static bool IsTeam1Allowed(string identity) => Team1Whitelist.Contains(identity);

    internal static bool TryGetOverride(string magazineIdentifier, out string ammo) =>
        MagOverrides.TryGetValue(magazineIdentifier, out ammo!);
}
