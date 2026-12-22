"""Presentation only. Rebuild from recorded outputs after league_run.py verify."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

import numpy as np

from arena_pace import category
from combat_main import MAIN_LAYOUTS, read, sha256_file
from endgame_audit import require
from league_arena import TEST, CORE
from league_score import ARMS, ROLES
from league_search import score

NAMES = {'g78':'原冠军', 'archive42':'历史组合', 'reserve':'留出组合', 'pressure':'前压',
         'baseline':'基线', 'candidate':'挑战者', 'defense':'守', 'attack':'攻', 'both':'攻守',
         'base':'基线', 'wins':'开发胜数', 'losses':'开发负数', 'training':'训练分',
         'plus':'正向', 'minus':'反向', **dict(zip(MAIN_LAYOUTS,('近战 2','冰封军械库','战场相逢')))}
ALL = 'all/all/all/both'


def wl(t):
    return '/'.join(str(int(t[k])) for k in ('wins','losses','timeouts'))


def table(lines, head, rows):
    lines.extend(['| '+' | '.join(head)+' |','| '+' | '.join(['---']*len(head))+' |'])
    for row in rows:
        require(len(row)==len(head),'table width')
        lines.append('| '+' | '.join(map(str,row))+' |')
    lines.append('')


def raw(out, name):
    return list(map(json.loads,(out/(name+'.jsonl')).read_text().splitlines()))


def target_review(out, lines):
    """Use the actual chosen variant at each step, including rejected sparring snapshots."""
    pairs = {}
    for n in (2,3,4):
        variant = read(out/f'round-{n}.json')['variant']
        for r in raw(out,f'train-snap{n}'):
            if r['quota']!='target' or r['arm'] not in ('parent',variant):
                continue
            for g in r['games']:
                key = (n,r['seed'],r['opening'],r['layout'],r['opponent'],r['side'],g['game'])
                pair = pairs.setdefault(key,{})
                arm = int(r['arm']==variant)
                require(arm not in pair, 'duplicate target game')
                pair[arm] = g
    require(len(pairs)==288 and all(len(p)==2 for p in pairs.values()), 'target sample size')
    lines.extend(['### 针对性训练的限制','',
                  '仅统计第 2 至 4 轮的双倍权重组，每局在这里计一次。每轮按当时选出的正反变体配对，'
                  '包含未晋级快照，未使用最终挑战者回填。',''])
    rows = []
    for arm,label in enumerate(('父代','当轮获选变体')):
        games = [x[arm] for x in pairs.values()]
        kinds = Counter(category(dict(g,timeout=g['outcome']==0)) for g in games)
        rows.append([label,wl(score([dict(games=games)])),kinds['noContact'],kinds['stalemate'],kinds['remnants']])
    table(lines,['训练对照','胜/负/超时','未目视超时','接敌僵持','残员超时'],rows)
    unseen = [p for p in pairs.values() if p[0]['sight'] is None and p[1]['sight'] is None]
    timed = sum(p[0]['outcome']==p[1]['outcome']==0 for p in unseen)
    finished = sum(bool(p[0]['outcome'] and p[1]['outcome']) for p in unseen)
    changed = sum(p[0]['outcome']!=p[1]['outcome'] for p in pairs.values())
    lines.extend([f'同开局有 {changed} 对胜负或超时结局改变。两臂均未记录目视的 {len(unseen)} 对中，'
                  f'{timed} 对均超时，另有 {finished} 对均已分胜负。'
                  '中断门需要当前可见目标，未目视时没有直接干预机会。'
                  '这些组合按此前弱点定向抽取，不能据此认定独立主图有相同原因。',''])


def training(out, lines):
    lock = read(out/'selection.json')
    lines.extend(['## 训练与开发回测','',
                  '每轮 6 组 × 2 侧 × 24 局 × 3 臂，共 864 局。开发固定 432 局，基线与每轮胜出变体各跑一次。'
                  '训练分为 3 × 胜数减负数，目标组计双倍。表内胜负场次均为原始计数。',''])
    base = lock['baseline']
    rows, targets, history = [], [], []
    for n,r in enumerate(lock['rounds'],1):
        plan = read(out/f'round-{n}-plan.json')
        train = raw(out,'train-'+r['snapshot'])
        best = r['variant']
        scores = r['training']
        chosen = [x for x in train if x['arm']==best]
        parent = [x for x in train if x['arm']=='parent']
        reasons = '、'.join(NAMES[k] for k in r['rejectedBy'])
        rows.append([n,plan['leader'],NAMES[best],wl(score(parent)),wl(score(chosen)),
                     '/'.join(str(scores[k]['value']) for k in ('parent','plus','minus')),
                     wl(r['development']['all']),r['retained'],reasons or '晋级'])
        history.append([n]+[wl(r['development'][k]) for k in CORE])
        for m,seed,opp,q in plan['schedule']:
            if q=='core':
                continue
            samples = [x for x in parent if x['seed']==seed]
            trials = [x for x in chosen if x['seed']==seed]
            require(len(samples)==len(trials)==2,'missing sparring or target')
            targets.append([n, '快照' if q=='snapshot' else '针对', NAMES.get(opp,opp), m,
                            wl(score(samples)),wl(score(trials))])
    table(lines,['轮','父代','变体','父代胜/负/超时','变体胜/负/超时','分数 父/正/反','开发胜/负/超时','保留','判定依据'],rows)
    table(lines,['开发胜/负/超时']+[NAMES[k] for k in CORE],[['基线']+[wl(base[k]) for k in CORE],*history])
    lines.extend(['以下为每轮新开局的冻结快照和弱点组。同组比较沿用对应轮的父代与胜出变体。'
                  '最弱组由上轮保留模型的 48 局成绩确定，样本较小，跨轮开局不同。',''])
    table(lines,['轮','配额','对手','训练地图','父代胜/负/超时','变体胜/负/超时'],targets)
    target_review(out,lines)


def match(lines, report):
    g = report['groups']
    lines.extend(['## 单侧整局验收','',
                  'N7、5v5、120 秒。两批各 3 图 × 4 个新开局组 × 24 局 × 2 侧 × 3 对手，'
                  '每臂 3,456 局。每个开局组在两臂和所有对手及角色间共用。'
                  '批次和地图分层，同组 24 局、两侧和所有对手共同重采样 20,000 次。'
                  '区间为配对百分位 95% 区间，每层仅四组，未校正多重比较。',''])
    table(lines,['单侧模型','胜/负/超时','胜率','负率','超时率','未接敌','接敌僵持','残员','均时'],
          [[NAMES[a],wl(t),*[f"{100*t[k]/t['games']:.2f}%" for k in ('wins','losses','timeouts')],
            *[int(t[k]) for k in ('noContact','stalemate','remnants')],f"{t['seconds']:.2f} 秒"]
           for a in ARMS for t in [g[ALL][a]]])
    lines.extend(['差值均按挑战者减基线。胜负和超时用百分点，均时用每局秒数。'
                  '超时先区分是否目视过敌人，接敌后任一侧只剩 1 至 2 人归为残员，其他归为僵持。'
                  '报告 JSON 每臂为场次及单局均秒，delta 和 ci95 为百分点及单局秒差。',''])

    def entry(label, k, ci=False):
        val = g[k]
        def delta(field):
            a,b = val['ci95'][field]
            return f"{val['delta'][field]:+.2f}" + (f' [{a:+.2f}, {b:+.2f}]' if ci else '')
        return [label, wl(val['baseline']), wl(val['candidate']),
                *[delta(f) for f in ('wins','losses','timeouts','seconds')],
                int(val['candidate']['remnants']-val['baseline']['remnants'])]
    head = ['分组','基线胜/负/超时','挑战者胜/负/超时','胜率差','负率差','超时率差','均时差','残员局差']
    keys = [('总体',ALL), ('进攻','all/all/all/attack'), ('防守','all/all/all/defense'),
            ('第一批','0/all/all/both'), ('第二批','1/all/all/both')]
    keys += [(NAMES[k],f'all/{k}/all/both') for k in TEST]
    keys += [(NAMES[m],f'all/all/{m}/both') for m in MAIN_LAYOUTS]
    table(lines,head,[entry(label,k,True) for label,k in keys])
    lines.extend(['### 同开局结局转换','',
                  '每行从基线结局出发，三列为挑战者在相同种子、局号、角色和对手下的结局。',''])
    matrix = np.sum(list(report['transitionsWLT'].values()),axis=0)
    table(lines,['原结局','转胜','转负','转超时'],[[k,*v] for k,v in zip(['胜','负','超时'],matrix)])
    lines.extend([f'原超时中，{matrix[2,0]} 局转胜，{matrix[2,1]} 局转负，{matrix[2,2]} 局仍超时。'
                  f'原胜转负 {matrix[0,1]} 局，原胜转超时 {matrix[0,2]} 局。',''])
    lines.extend(['### 交叉分组','',
                  '这里列出两批合并和分批的对手、地图、攻守交叉结果。完整 144 个分组及各自区间见 report.json。',''])
    table(lines,head,[entry(f'{label} {NAMES[k]} {NAMES[m]} {NAMES[s]}',f'{b}/{k}/{m}/{s}')
                      for (b,label),k,m,s in product((('all','汇总'),(0,'一'),(1,'二')),TEST,MAIN_LAYOUTS,ROLES)])


def behavior(lines, report):
    logs = report['behavior']
    lines.extend(['## 实际执行与空间连续性','',
                  '对手统计固定被测侧为基线，挑战者与基线则各汇总全部对手。战斗动作计入环境实际接收的决策。'
                  '新指派按命令时限写入计人数，G2 按命令派发后的有效新目标选点计数。'
                  '动作次数会随对局长度变化。',''])
    actors, spaces = [], []
    for name in (*TEST,*ARMS):
        for s in (0,1):
            keys = ([f'{name}/baseline/opponent/{s}'] if name in TEST
                    else [f'{o}/{name}/player/{s}' for o in TEST])
            c = Counter()
            for k in keys:
                c.update(logs[k])
            role = '攻' if s else '守'
            actors.append([NAMES[name],role,c['decisions'],c['act0'],c['act1'],c['act2'],
                           c['choices'],c['heldChanges'],c['early'],c['illegal']+c['safetyFault']])
            spaces.append([NAMES[name],role,c['orders'],c['picks'],c['commits'],c['reached'],c['repick'],
                           c['retask'],c['order'],c['contact'],sum(c[k] for k in ('reset','inactive','end'))])
    table(lines,['模型','角色','六动作','守位','推进','掩护','可选分歧','保持','主动中断','违规'],actors)
    table(lines,['模型','角色','指派','选点','提交','追踪到达','同房重选','换房或等待','指令','接敌','其余结束'],spaces)
    lines.extend(['追踪到达要求跨房且匹配最初提交的槽位。后续改派、同房换点或接敌均可能终止记录。'
                  '未追踪到不等于没有移动。这里只观察空间连续性，未训练或更改 G2。','',
                  '对手的行为摘要覆盖实际战斗动作、有效选点与新指令目标。表内为对阵同一基线时，'
                  '同开局不同对手的摘要不同组数，每对每侧共 24 组。对局分叉后输入也会变化。',''])
    table(lines,['对手对','防守侧不同组','进攻侧不同组'],
          [[NAMES[k]+' 与 '+NAMES[o],*[report['differentOpponentTraces'][f'{k}/{o}/side{s}'] for s in (0,1)]]
           for i,k in enumerate(TEST) for o in TEST[:i]])


def render(out):
    data, sel, reg = (read(out/p) for p in ('report.json','selection.json','registered.json'))
    require(sha256_file(out/'results.jsonl')==data['raw'], 'changed raw data')
    status = '通过' if data['passed'] else '未通过'
    kind = '诊断挑战者，内部没有晋级' if sel['diagnostic'] else '联赛内部晋级者'
    margins = data['winMargins']
    groups = data['groups']
    overall = groups[ALL]
    left,right = overall['ci95']['wins']

    def change(field, group=ALL):
        g = groups[group]
        return int(g['candidate'][field]-g['baseline'][field])

    lines = ['# 第四阶段 · 多策略联赛与跨对手验收','',
             f"**{status}。** 锁定 {sel['selected']}（{kind}）。两批、三名对手、三张地图各自的边际胜率差都要严格为正，"
             f"实测 {sum(x>0 for x in margins.values())}/8 项为正。合并配对区间单独报告。原联赛、冠军和部署保持不变。",'',
             f"两臂各 {overall['baseline']['games']:,} 局，胜率差 {overall['delta']['wins']:+.2f} 个百分点，"
             f"配对 95% 区间 [{left:+.2f}, {right:+.2f}]。进攻胜局变化 {change('wins','all/all/all/attack'):+d}，"
             f"防守胜局变化 {change('wins','all/all/all/defense'):+d}。"
             f"超时净变化 {change('timeouts'):+d} 局，未目视 {change('noContact'):+d}、"
             f"接敌僵持 {change('stalemate'):+d}、残员 {change('remnants'):+d}。",'',
             f"训练前排除 {reg['seeds']:,} 个历史种子和 {reg['openings']:,} 组开局指纹。"
             '训练 24 组、开发 9 组、验收 24 组互不重叠。等价探针 1001340341 另用训练图。'
             '留出组合仅在本阶段训练、开发与针对性选择中没有交手，所用历史模块并非全新。','']
    training(out,lines)
    match(lines,data)
    behavior(lines,data)
    safe = read(out/'safety.json')
    lines.extend(['## 临时专服功能安全','',
                  '锁定挑战者双侧镜像，共 6 局，攻守均启用 G2 和战斗覆盖，防守另启用指挥。'
                  '近战为四号图，战场相逢上限 180 秒。专服只检查挂载、执行与安全，胜负不参与晋级。',''])
    fields = ['inferences','commandCalls','spatialPicks','combatDec','intentHeld','intentEarly','intentForced',
              'intentSafety','intentIllegal','sameFrameSafetyYield']
    table(lines,['角色','推理','指挥','G2 选点','战斗','保持','主动中断','强制中断','安全打断','非法延续','同帧安全让行'],
          [[NAMES[k],*[safe[k][f] for f in fields]] for k in ('defense','attack')])
    native = read(out/'native.json')
    details = []
    for row in native['rows']:
        job = row['job']
        sides = (row['neural0'],row['neural1'])
        details.append([job['map'],job['seed'],sides[0]['commandCalls'],
                        *['/'.join(str(t[f]) for t in sides) for f in
                          ('g2Override','spatialPicks','combatDec','intentIllegal','sameFrameSafetyYield')]])
    table(lines,['地图','种子','防守指挥','G2 覆盖 守/攻','选点 守/攻','战斗 守/攻','非法 守/攻','同帧让行 守/攻'],details)
    lines.extend([f"计划摘要 `{reg['plan']}`", '', f"验收原始记录摘要 `{data['raw']}`", '',
                  f"临时专服 DLL 摘要 `{safe['dll']}`", ''])
    return '\n'.join(lines)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    p.add_argument('--check',action='store_true')
    args = p.parse_args()
    path = args.out/'summary.md'
    text = render(args.out)
    if args.check:
        require(text==path.read_text(), 'render changed')
        print('Summary reproduced')
    else:
        with path.open('x') as f:
            f.write(text)
