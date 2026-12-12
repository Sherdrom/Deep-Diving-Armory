"""Offline handoff check for the archived patrol experiments. Never starts a game server."""
from argparse import ArgumentParser
from hashlib import sha256
from time import monotonic

from harness.maps import ROOT
from patrol import opening_reply, peer_inference

BASELINE = {
    "bin/Mac/Server/Deep-Diving-ArmoryServer.dll": "261d5f318b4e1162a8ab65b0bc16d0adaef3071b0a1768d54717fbbf5f475cc4",
    "sub/deep_close_combat_4.sub": "132426d7e5d75f2aa53de00a8a93b21bc76682da880c71791a35a2c47934bcf0",
    "sub/deep_meet_on_the_battleground.sub": "5b55f2705c9aa28e77a5f9b5fe53b943c487fb5412a9a5d1397f55ece17336e8",
}


def changed(root):
    return [name for name, digest in BASELINE.items() if not (root/name).is_file()
            or sha256((root/name).read_bytes()).hexdigest() != digest]


def screen(rebuild=False):
    with opening_reply.runner(rebuild) as execute:
        batches = opening_reply.screen(execute)
        rows = peer_inference.verified(execute)
    for name, label in (("test", "原批"), ("repeat", "复测"), ("fresh", "新批")):
        runs = batches[name]
        slow = runs["slow"]
        solo = slow["totals"]["six-solo"]
        delta = solo["full"] - max(solo["hand"], solo["released"])
        need = (3*solo["n"] + 99)//100
        full, head = slow["radio"]["hits"][2:4]
        regular_status = "通过" if runs["regular"]["passed"] else "未通过"
        slow_status = "通过" if slow["passed"] else "未通过"
        print(f'{label}常速{regular_status}，慢速{slow_status}。慢速单人净增 {delta} 次，'
              f'要求 {need} 次。慢速通台四站比一站 {full-head:+d} 次。')
    if not all(batches["fresh"][p]["passed"] for p in ("regular", "slow")):
        print("同步起步候选未通过新批地图筛选，暂缓整场专服验证。")
    else:
        print("同步起步候选已通过新批地图筛选，独立任务仍需专服验证。")
    paired = peer_inference.summarize(rows, "paired", "slow")
    a, b, c = paired["hits"][2:]
    print(f'分舱原时差慢速诊断共 {paired["n"]} 组，一站 {a}，推算 {b}，四站 {c}。'
          f'三条整局轨迹的发现并集 {paired["union"]}，加三个百分点的参考线 {paired["target"]}。')


def replay():
    from patrol import exit_overlap, native_projection
    report, cases = native_projection.replay()
    phases = report["phases"]
    fraction = (phases["load"] + phases["ending"]) / phases["wall"]
    print(f'历史空场 {sum(map(len, cases.values()))} 局，加载与退局占累计局内耗时 {fraction:.2%}。')
    events = [r for _, group in exit_overlap.replay() for r in group]
    first = [r for r in events if r["kind"] == "release"]
    shared = sum(r["outcome"] == "shared" for r in first)
    print(f'历史双人轨迹 {len(first)} 段，首报后四秒内同路 {shared} 段，'
          f'可复查后续同舱决定 {len(events)-len(first)} 次。')


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="重判已归档的原生轨迹和计时")
    parser.add_argument("--rebuild", action="store_true", help="编译离线训练器并重算七张表")
    args = parser.parse_args()
    start = monotonic()
    print("离线重建，逐字节核对归档。" if args.rebuild else "核对已有归档，未重跑训练代码。")
    different = changed(ROOT.parent)
    if different:
        print("与交接时文件不同或缺失，结果只适用于归档版本。", *different)
    else:
        print("正式 Mac 专服 DLL 和两张任务图与交接时一致。")
    screen(args.rebuild)
    if args.replay:
        replay()
    print(f"本次未开服，用时 {monotonic()-start:.3f} 秒。")
