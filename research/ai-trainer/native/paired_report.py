"""Read-only presentation of sealed native outcomes, plus opening diagnostics. No match selection."""
import argparse
from collections import Counter
from itertools import product
import math
from pathlib import Path

from paired_accept import ARMS, audit, put, read, sha
from paired_score import require

NAMES = dict(deep_close_combat_4='近战 4',deep_frozen_armory='冰封军械库',
             deep_meet_on_the_battleground='战场相逢',mirror='镜像',defense='守',attack='攻',
             both='攻守',all='三图',baseline='原冠军',candidate='学习 2 秒')
SOURCES = ('baseline','candidate')
OVERALL = 'all/all/both'


def table(lines,head,rows):
    lines.extend(['| '+' | '.join(head)+' |','| '+' | '.join(['---']*len(head))+' |'])
    for r in rows:
        require(len(r)==len(head),'table width')
        lines.append('| '+' | '.join(map(str,r))+' |')
    lines.append('')


def count(g):
    return '/'.join(str(int(g[k])) for k in ('wins','losses','timeouts'))


def interval(g,k):
    lo,hi = g['ci95'][k]
    return f"{g['delta'][k]:+.2f} [{lo:+.2f}, {hi:+.2f}]"


def average(a,k):
    return f"{a[k]/a['n']:.2f}"


def series(a,k):
    v = a['timing'][k]
    return f"{v['mean']:.2f} ({v['n']})" if v['n'] else '— (0)'


def distance(a,b):
    return math.hypot(a['x']-b['x'],a['y']-b['y'])


def split_geometry(ref,alt,match,eps):
    # Diagnostic only. Never feed any of these partitions back into acceptance.
    def physical(row):
        return {h['id']:(h['x'],h['y'],h['width'],h['height']) for h in row['opening']['hulls']}
    def rooms(row):
        # Match multiplicities. When two rooms have exactly the same rectangle,
        # compare ordered ranges within that rectangle, not unrelated entity IDs.
        return sorted((h['x'],h['y'],h['width'],h['height'],h['range']) for h in row['opening']['hulls'])
    a,b = physical(ref),physical(alt)
    x,y = rooms(ref),rooms(alt)
    def rectangles(values):
        return sorted((round(h[0],2),round(h[1],2),h[2],h[3]) for h in values)
    exact = [h[:4] for h in x]==[h[:4] for h in y]
    rounded = rectangles(x)==rectangles(y)
    diffs = [abs(u[4]-v[4]) for u,v in zip(x,y,strict=True)] if exact else []
    units = list(zip(ref['opening']['units'],alt['opening']['units'],strict=True))
    released = list(zip(ref['release']['actors'],alt['release']['actors'],strict=True))
    keys = {'sortedGuns','items','talents','ammo','radioChannel','medicine','frag','smoke',
            'suit','body','head','hiddenHeat'}
    gear = [i for i,fields in match['slots'] if keys.intersection(fields)]
    inventory = []
    for i,(u,v) in enumerate(units):
        before,after = Counter(u['items']),Counter(v['items'])
        if before!=after:
            inventory.append(dict(slot=i,missing=dict(before-after),added=dict(after-before),
                                  sameTalents=sorted(u['talents'])==sorted(v['talents'])))
    return dict(seed=match['seed'],map=match['map'],arm=match['arm'],comparable=match['comparable'],
                recorded=match['raw'], registeredGeometry=match['geometry'],
                sameHullIDs=set(a)==set(b),sameHullXYWHByID=a==b,exactHullXYWH=exact,roundedHullXYWH=rounded,
                equalRanges=x==y if exact else None,rangeChanges=sum(v>0 for v in diffs) if exact else None,
                maxRangeDiff=max(diffs,default=None),
                spawn=max(distance(u,v) for u,v in units),release=max(distance(u,v) for u,v in released),
                spawnSlots=sum(distance(u,v)>eps for u,v in units),
                releaseSlots=sum(distance(u,v)>eps for u,v in released),
                actorIDs=sum(u['id']!=v['id'] for u,v in units),gearSlots=gear,
                loadoutOK=not gear,slotDifferences=match['slots'],inventoryChanges=inventory)


def diagnose(out,cfg,report):
    rows = [read(out/f'game-{i:02}/results.jsonl') for i in range(72)]
    index = {(r['job']['seed'],r['job']['arm']):r for r in rows}
    comparisons = []
    transition = Counter()
    for m in report['openingPairs']:
        a = index[m['seed'],'mirror']
        b = index[m['seed'],m['arm']]
        comparisons.append(split_geometry(a,b,m,cfg['positionTolerance']))
        side = 0 if m['arm']=='defense' else 1
        def label(r):
            return 'T' if r['winner']=='timeout' else 'W' if r['winner']==f'team{side}' else 'L'
        transition[label(a)+label(b)] += 1
    return dict(comparisons=comparisons,transitions=dict(transition))


def openings(lines,cfg,diag):
    pairs = diag['comparisons']
    lines.extend(['## 同种子开局核验','',
                  '保留全部 48 个单侧对照。原始相等比较完整 opening 对象。预登记的 geometry 同时比较房间位置、'
                  '宽高和可见范围。另按房间 ID 和忽略 ID 两种方式核对物理几何，未改登记口径。'
                  '登记可比另要求每个槽位的作战条件一致，初始及放行位置偏差均不超过 0.1。',''])
    rows,extra = [],[]
    for m in ['all',*cfg['maps']]:
        sub = [p for p in pairs if m in ('all',p['map'])]
        rows.append([NAMES[m],len(sub),*[sum(bool(p[k]) for p in sub) for k in
                     ('recorded','registeredGeometry','sameHullXYWHByID','exactHullXYWH','roundedHullXYWH',
                      'equalRanges','loadoutOK','comparable')]])
        extra.append([NAMES[m],sum(p['actorIDs'] for p in sub),sum(len(p['gearSlots']) for p in sub),
                      sum(p['spawnSlots'] for p in sub),sum(p['releaseSlots'] for p in sub),
                      *[f"{max(p[k] for p in sub):.5f}" for k in ('spawn','release')],
                      f"{max((p['maxRangeDiff'] for p in sub if p['maxRangeDiff'] is not None),default=float('nan')):.5f}"])
    table(lines,['地图','对照数','原始相等','登记 geometry 一致','按 ID 坐标宽高一致','忽略 ID 坐标宽高一致',
                 '坐标取两位后一致','按几何视距一致','装备天赋相同','登记可比'],rows)
    table(lines,['地图','实体 ID 不同人数','装备天赋不同人数','出生超差人数','放行超差人数','最大出生差','最大放行差','最大视距差'],extra)
    counts = Counter(k for p in pairs for _,fields in p['slotDifferences'] for k in fields)
    lines.extend(['上表人数按单侧配对槽位累计，共 480 次，镜像槽位用于两次对照。'
                  '位置用相对子艇原点的平面距离。房间按坐标、宽高的多重集精确比较，保留重复房间。'
                  '另按登记精度把坐标取到小数点后两位，单独统计不含视距的几何。'
                  '仅当原始几何多重集相同时才按几何对应计算视距差，同一矩形内按视距排序。装备天赋比较保留物品及数量、'
                  '枪械、附件、弹药、护具、天赋和投掷物等，忽略物品枚举顺序。各槽位不一致字段可能重叠。','',
                  '登记槽位差异计数为 '+('、'.join(f'{k} {v}' for k,v in sorted(counts.items())) or '无')+'。','',
                  '实体 ID 未纳入作战条件门槛，仍可能影响抽样。视距取自灯光和环境亮度，'
                  '三臂共同启用 openingStats 时可能预热 GuardSenses.VisibleRangeHull 的 0.4 秒缓存。'
                  '视距有差异不能据此认定物理房间已改变，也不能把所有差异归因于一个随机源。'
                  '逐对明细见 diagnostics.json 和 report.json。',''])
    changes = [x for p in pairs for x in p['inventoryChanges']]
    if changes:
        inventory = sorted({k for x in changes for side in ('missing','added') for k in x[side]})
        lines.extend([f"物品清单不同的 {len(changes)} 个配对槽位中，"
                      f"{sum(x['sameTalents'] for x in changes)} 个在放行时的 HasTalent 列表仍然一致。"
                      "物品清单差异按登记保留，无法仅凭物品标识推断实际天赋或后续属性差异。"
                      "涉及的物品为 "+'、'.join(f'`{k}`' for k in inventory)+'。',''])
        if any(k.startswith('deep_talent_') for k in inventory):
            lines.extend(['静态配置线索来自两个阵营的天赋道具定义。OnContained 触发 GiveTalentInfo 和 '
                          'deep_water_protect，另有延迟 1 秒的 Remove。物品清单差异可能与初始化时序有关。'
                          '本次未记录每个状态效果的施加和移除时间，不能证明原因或将差异排除。'
                          '后续若专门验证开局，建议在放行时另记状态效果强度和道具移除进度。',''])


def outcomes(lines,cfg,report,diag):
    groups=report['groups']
    main=groups[OVERALL]
    rows=[]
    for k in SOURCES:
        a=main[k]
        rows.append([NAMES[k],a['physicalGames'],a['n'],count(a),
                     *[f"{a[x]*100/a['n']:.2f}%" for x in ('wins','losses','timeouts')],average(a,'seconds')])
    table(lines,['模型','实际局数','计分视角','胜/负/超时','胜率','负率','超时率','均秒'],rows)
    w=report['mirror']
    lines.extend([f"原冠军镜像实际打了 24 局，守胜 {w.get('team0',0)} 局、攻胜 {w.get('team1',0)} 局、"
                  f"超时 {w.get('timeout',0)} 局。各自从攻守计一次，镜像不重复运行。"
                  '两种单侧替换各打 24 局。胜率、负率均包含超时分母。','',
                  '差值按一期减原冠军。比例差用百分点，时间差用秒。方括号为按批次和地图分层、'
                  '每层 4 个种子三元组整体有放回抽样 20,000 次得到的 95% 百分位区间。'
                  '每次一起保留攻守和镜像，不拆分为独立角色。区间条件于这些地图和登记房间，'
                  '不能消除开局偏差，子组未校正多重比较。',''])
    head=['分组','镜像胜/负/超时','一期胜/负/超时','胜率差','负率差','超时率差','均秒差']
    def row(k,label,ci):
        g=groups[k]
        return [label,count(g['baseline']),count(g['candidate']),
                *[interval(g,f) if ci else f"{g['delta'][f]:+.2f}" for f in ('wins','losses','timeouts','seconds')]]
    keys=[(OVERALL,'总体'),('0/all/both','第一批'),('1/all/both','第二批'),
          ('all/all/defense','仅守方'),('all/all/attack','仅攻方')]
    keys.extend((f'all/{m}/both',NAMES[m]) for m in cfg['maps'])
    table(lines,head,[row(k,label,True) for k,label in keys])
    lines.extend(['### 同种子结局转换','',
                  '按守方或攻方视角分别对照同种子镜像。行是原冠军结果，列是一期结果。'
                  '开局存在细节差异，逐对变化不能单独归因于策略。',''])
    table(lines,['镜像','转胜','转负','转超时'],
          [[title,*[diag['transitions'].get(x+y,0) for y in 'WLT']] for x,title in zip('WLT',['胜','负','超时'])])
    lines.extend(['### 攻守与地图交叉分组',''])
    table(lines,head,[row(f'{b}/{m}/{role}',f'{title} {NAMES[m]} {NAMES[role]}',False)
                      for (b,title),m,role in product((('all','合并'),(0,'一'),(1,'二')),cfg['maps'],('defense','attack'))])


def combat(lines,report):
    lines.extend(['## 生还、接敌和残局','',
                  '每局 5 人，终局可战、死亡、存活但失能互斥。可战不含失能。人数按被测侧每局平均，'
                  '总人数按角色视角累计。减员按任一人首次死亡或失能，之后可能恢复。',''])
    events,casualties,late = [],[],[]
    for role in ('both','defense','attack'):
        g = report['groups'][f'all/all/{role}']
        for name in SOURCES:
            a = g[name]
            label = NAMES[name]+' '+NAMES[role]
            casualties.append([label,a['n'],*[int(a[f]) for f in ('alive','dead','incapacitated')],
                               *[average(a,k) for k in ('alive','opposingAlive','dead','incapacitated')]])
            events.append([label,int(a['contact30']),int(a['down60']),int(a['first']),int(a['enemyFirst']),
                           *[series(a,k) for k in ('contact','ownSight','down','firstToDown')]])
            late.append([label,*[int(a[k]) for k in ('timeouts','noSight','stalemate','remnants','entered','closed')],
                         series(a,'firstRemnant'),series(a,'sinceRemnant')])
    table(lines,['视角','局数','可战人数','死亡人数','失能人数','己方均可战','对方均可战','己方均死亡','己方均失能'],casualties)
    lines.extend(['首次目视是每 15 帧检测一次的可见目标信号，可能漏掉短暂接触。'
                  '前两列为任一方在指定时间内发生事件的局数。先见敌和先使敌方减员按双方首次时间严格比较，'
                  '同拍不计领先。减员时间不表明致伤来源。时长为已观测到事件的平均秒数，括号内为样本数。'
                  '目视至减员只计首次减员不早于首次观测目视的对局。',''])
    table(lines,['视角','30 秒内目视','60 秒内减员','己方先目视','敌先减员','任一目视','己方目视','首次减员','目视至减员'],events)
    lines.extend(['进入残局要求双方仍有可战人员且任一侧仅剩 1 至 2 人。'
                  '残局结束数统计曾进入残局且最终分出胜负的局数，剩余时长含超时。'
                  '对超时按未观测到目视、终局残员、其余已目视僵持依次分类，属于现象描述。',''])
    table(lines,['视角','超时','未目视','接敌僵持','残员超时','进入残局','残局结束','首次残局秒','残局剩余秒'],late)


def activation(lines,report):
    lines.extend(['## 原生执行与安全','',
                  '每局对照请求、隔离目录内权重哈希、10 名角色放行时实际解析的战斗模型、'
                  '意图窗口及系数、指挥和 G2 路径、战术覆盖以及终局分队计数。'
                  '双方共用同一临时 DLL。只有防守使用指挥，未替换一侧和镜像都必须无门。'
                  '有战斗和有分歧按 24 局中的实际触发局数计，其他为次数之和。安全中断是强制中断的子集。',''])
    calls,gate = [],[]
    for arm,s in product(ARMS,(0,1)):
        c=report['behavior'][f'{arm}/{s}']
        label=('镜像' if arm=='mirror' else '只换'+NAMES[arm])+' · '+('攻' if s else '守')
        calls.append([label,*[c[k] for k in ('gamesWithInference','inferences','commandCalls','spatialPicks','reachedPoint',
                                             'gamesWithCombat','combatDec')]])
        gate.append([label,*[c[k] for k in ('gamesWithChoices','intentChoices','intentHeld','intentEarly',
                                            'intentForced','intentSafety','intentIllegal','sameFrameSafetyYield')]])
    table(lines,['配置及队伍','有推理','推理','指挥','G2 选点','记录到点','有战斗','战斗决策'],calls)
    table(lines,['配置及队伍','有分歧','可中断分歧','保持','主动中断','强制中断','安全打断','非法延续','同帧安全让行'],gate)


def render(out,cfg,report,diag):
    g=report['groups'][OVERALL]
    checks=report['checks']
    labels=dict(comparable='全部开局可比',gain='合并至少 +3 个百分点', lower='配对 95% 下界为正',
                batches='两批均正',roles='攻守均不下降',live='执行与安全')
    status='通过' if report['passed'] else ('证据不足，仅作描述' if report['descriptive'] else '未通过')
    matches=sum(r['comparable'] for r in diag['comparisons'])
    lines=['# 第五阶段 · 原生专服配对验收','',
           f"**{status}。** 一期学习 2 秒模型相对原冠军的总体胜率差为 {interval(g,'wins')} 个百分点。"
           f'登记开局可比 {matches}/48 对。保留全部 72 局，无删局、换种或重新选型。冠军及部署保持不变。','',
           '登记条件按以下结果逐项判定。','']
    table(lines,['条件','结果'],[[v,'满足' if checks[k] else '未满足'] for k,v in labels.items()])
    lines.extend(['## 主要结果','',
                  '原生 DedicatedServer '+cfg['engine']+'，N7、5v5。两批各 12 组，每图每批 4 个新种子。'
                  '每局新进程，镜像、仅换防守、仅换进攻使用同一组请求配置。冰封军械库 8 个种子共用 434 → 438 一对房间，'
                  '种子数不能解释为不同房间数。近战 4 和冰封军械库时限 120 秒，战场相逢 180 秒。','',
                  '第一阶段离线学习 2 秒模型 812/2,304 胜，原冠军 727/2,304 胜，差 +3.69 个百分点。'
                  '离线为近战 2、冰封军械库和战场相逢，统一 120 秒。'
                  '本次地图、时限、原生物理、可见目标和失能处理有差别，不对两组数字做逐局归因。',''])
    outcomes(lines,cfg,report,diag)
    openings(lines,cfg,diag)
    combat(lines,report)
    activation(lines,report)
    lines.extend(['## 证据','',f"实验计划摘要 `{sha(out/'plan.json')}`",'',
                  f"候选文件摘要 `{cfg['candidate']}`",'',f"临时服务端 DLL 摘要 `{cfg['dll']}`",'',
                  '两个批次的全部原始记录分别由 batch-0.json 和 batch-1.json 绑定。'
                  'report.json 保存全部 36 个分组和 48 个开局比较，diagnostics.json 为开局补充拆分及结局转换。',''])
    return '\n'.join(lines)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    out=a.out.resolve()
    cfg,report=read(out/'plan.json'),audit(out)
    require(report==read(out/'report.json'),'registered score drift')
    diag=diagnose(out,cfg,report)
    text=render(out,cfg,report,diag)
    if a.check:
        require(read(out/'diagnostics.json')==diag and (out/'summary.md').read_text()==text,'summary drift')
        print('Verified diagnostics and summary')
    else:
        put(out/'diagnostics.json',diag)
        with (out/'summary.md').open('x') as f:
            f.write(text)


if __name__=='__main__':
    main()
