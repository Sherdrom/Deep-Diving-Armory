"""Render the sealed stage-six evidence in Chinese. Pure reader, output to stdout."""
from collections import Counter
from pathlib import Path
import sys

from domain_review import read

SLICES = [('留出合并','held/all/all/both'), ('快移低命中','fastLight/all/all/both'),
          ('慢移高命中','slowHeavy/all/all/both'), ('留出第一批','held/0/all/both'),
          ('留出第二批','held/1/all/both'), ('留出防守','held/all/all/defense'),
          ('留出进攻','held/all/all/attack'), ('留出近战 2','held/all/deep_close_combat_2#0/both'),
          ('留出冰封军械库','held/all/deep_frozen_armory#0/both'),
          ('留出战场相逢','held/all/deep_meet_on_the_battleground#0/both'),
          ('标准环境','standard/all/all/both'),('标准防守','standard/all/all/defense'),
          ('标准进攻','standard/all/all/attack')]
NAMES = dict(anchor='一期',plain='普通',randomized='随机化',defense='守',attack='攻',
             standard='标准',fast='提速',light='低命中',deep_close_combat_4='近战 4',
             deep_frozen_armory='冰封军械库',deep_meet_on_the_battleground='战场相逢')


def table(head, rows):
    print('| '+' | '.join(head)+' |')
    print('|'+'---|'*len(head))
    for r in rows:
        print('| '+' | '.join(map(str,r))+' |')
    print()


def numbers(row, keys=('wins','losses','timeouts')):
    return '/'.join(str(int(row.get(k,0))) for k in keys)


def ci(g, key='wins'):
    lo,hi = g['ci95'][key]
    return f"{g['delta'][key]:+.2f} [{lo:+.2f}, {hi:+.2f}]"


def offline(rep):
    print('## 独立主图验收\n')
    groups = rep['groups']
    models = [('一期','plain-anchor','baseline'),('普通','randomized-plain','baseline'),
              ('随机化','randomized-plain','candidate')]
    def totals(key):
        return [groups[k][key][a] for _,k,a in models]
    print('胜、负、超时按被测方计，分母保留超时。均时为单局秒数。三类超时依次为未见敌、见敌僵持、见敌后残员。\n')
    rows = []
    for title,key in SLICES:
        if title in ('留出合并','快移低命中','慢移高命中','标准环境'):
            for (name,_,_),t in zip(models,totals(key),strict=True):
                n = t['games']
                rows.append([title,name,n,numbers(t),f"{100*t['wins']/n:.2f}%",f"{100*t['timeouts']/n:.2f}%",
                             f"{t['seconds']:.2f}",numbers(t,('noContact','stalemate','remnants'))])
    table(['环境','模型','局数','胜/负/超时','胜率','超时率','均时','三类超时'],rows)
    print('快移低命中为速度 ×1.10、命中 ×0.88，慢移高命中为速度 ×0.90、命中 ×1.12。'
          '两个留出组合共用开局，不能当成两份独立样本。\n')
    for contrast in ('randomized-plain','randomized-anchor','plain-anchor'):
        left,right = contrast.split('-')
        print(f"### {NAMES[left]}减{NAMES[right]}\n")
        rows = []
        for title,key in SLICES:
            g = groups[contrast][key]
            rows.append([title,numbers(g['baseline']),numbers(g['candidate']),ci(g),ci(g,'timeouts'),
                         ci(g,'remnants'),ci(g,'seconds')])
        table(['分组','参照胜/负/超时','被测胜/负/超时','胜率差','超时率差','残员超时率差','均时差'],rows)
    print('差值按百分点或秒，方括号为 95% 配对区间。两批三图各 3 个种子组，每组 24 局，'
          '同一开局的双方角色、模型及各域一起重采样，分层抽取 20,000 次。'
          '只有一次配对训练，区间不含重新训练的不确定性。分项未做多重比较校正。\n')
    print('### 相同开局下的结果转换\n')
    print('每列一行参照结果，单元格依次为随机化后的胜、负、超时。\n')
    table(['环境','参照','原胜 → 胜/负/超时','原负 → 胜/负/超时','原超时 → 胜/负/超时'],
          [[title,NAMES[base],*['/'.join(map(str,r)) for r in rep['transitions']['randomized-'+base][key]]]
           for title,key in (SLICES[0],SLICES[10]) for base in ('plain','anchor')])
    print('### 残局和动作安全\n')
    print('首次双方仍存活且任一方剩 1 至 2 人即进入残局。这里统计进入过残局的全部局，'
          '与按终局、是否见敌分类的残员超时口径不同。强制打断包含安全打断。\n')
    rows = []
    for title,ds in [('留出',['fastLight','slowHeavy']),('标准',['standard'])]:
        for a in ('anchor','plain','randomized'):
            keys = [f'{d}/{s}/{a}' for d in ds for s in (0,1)]
            e = sum((Counter(rep['remnantEpisodes'][k]) for k in keys),Counter())
            u = sum((Counter(rep['behavior'][k]) for k in keys),Counter())
            rows.append([title,NAMES[a],e['entered'],numbers(e),u['choices'],u['early'],
                         f"{u['early']/u['choices']:.2%}", u['forced'],u['unsafeBreak'],
                         numbers(u,('illegal','safetyFault'))])
    table(['环境','模型','进入残局','残局胜/负/超时','合法分歧','主动中断','占分歧','强制','安全','非法/安全错误'],rows)


def server(native):
    print('## 原生迁移诊断\n')
    print('12 局来自独立断网专服。每对仅更换同一侧的门，另一侧固定为原冠军。'
          '三图各一对守方和一对攻方，两个阵营各测三对，两个模型各先安排三对。'
          '近战 4 和冰封军械库限时 120 秒，战场相逢 180 秒。未拿原生结果选模型。\n')
    rows = []
    for a in ('plain','randomized'):
        for part in ('','defense','attack'):
            key = a+('/'+part if part else '')
            v,u = native['totals'][key], native['usage'][key]
            rows.append([NAMES[a],NAMES.get(part,'合并'),numbers(v),f"{v['seconds']:.2f}",
                         numbers(v,('entered','closed')),u['combatDec'],u['intentChoices'],u['intentEarly'],
                         numbers(u,('intentForced','intentSafety')),numbers(u,('intentIllegal','sameFrameSafetyYield'))])
    table(['模型','侧','胜/负/超时','均时','进入/结束残局','战斗决策','分歧','主动','强制/安全','非法/同拍让位'],rows)
    rows = []
    for pair in native['comparisons']:
        f = pair['detail']
        a,b = [next(g for g in native['games'] if g['seed']==pair['seed'] and g['arm']==arm)
               for arm in ('plain','randomized')]
        rows.append([pair['seed'],NAMES[pair['map']],NAMES[a['role']],a['faction'],numbers(a['result']),
                     numbers(b['result']),int(pair['comparable']),f"{f['spawn']:.4f}/{f['release']:.4f}",
                     len(f['gearSlots']),f['actorIDs'],int(f['exactHullXYWH']),
                     f['rangeChanges'] if f['exactHullXYWH'] else '—'])
    table(['种子','图','侧','阵营','普通胜/负/超时','随机化胜/负/超时','五期可比','生成/放行最大距离',
           '物品差异槽','角色编号差异','物理几何一致','视距差异房间'],rows)
    n = sum(p['comparable'] for p in native['comparisons'])
    count = sum(p['raw'] for p in native['comparisons'])
    print(f'共 {n}/6 对符合五期原可比口径，完整 opening 对象相等 {count}/6 对。'
          '全部保留。上表另按房间矩形多重集排除编号变化，矩形相同时才比较视距。'
          '共同采集 openingStats 可能预热 0.4 秒光照缓存。物品差异保留在原始记录，天赋相同也不能证明状态效果一致。'
          '专服样本很小，初态存在随机性，胜负只供诊断。\n')


def report(out):
    rep, review = read(out/'report.json'),read(out/'review.json')
    cfg, reg = read(out/'plan.json'),read(out/'registered.json')
    probe = read(out/'probe.json')
    print('# 第六阶段 · 训练效果与环境泛化\n')
    print('**'+('达到' if rep['verdict']['passed'] else '未达到')+'预登记的泛化门槛。** '
          '未替换冠军，未部署，未进入下一阶段。\n')
    for label,reason in [('plainHeld','留出合并胜率超过普通'),('interval','对普通的配对区间下界大于零'),
                         ('domains','两个留出组合各自超过普通'),('batches','两批各自超过普通'),
                         ('anchorHeld','留出合并胜率超过一期'),('plainStandard','标准环境相对普通守住限额'),
                         ('anchorStandard','标准环境相对一期守住限额')]:
        print('- '+reason+'　'+('通过' if rep['verdict']['checks'][label] else '未通过'))
    print('\n标准环境限额为胜率下降不超过 2 个百分点、超时率上升不超过 2 个百分点。'
          '主对照是等预算普通训练。与一期相比的差值也包含续训本身的变化。\n')
    print('## 诊断及训练核验\n')
    vectors = read(out/'parity.log')['tested']
    previous = read(out.parent/'guard-native-KADd5fUu/report.json')['behavior']
    history = Counter(previous['defense/0'])+Counter(previous['attack/1'])
    print(f"复跑一期 {vectors:,} 条跨语言向量，五期 {history['gamesWithChoices']} 局单侧替换有合法选择，"
          f"{history['intentChoices']:,} 次分歧中主动中断 {history['intentEarly']} 次，"
          '未见非法延续。窗口、可见目标、动作掩码和强制打断检查未证明有可利用偏差，模拟器保持冻结。'
          '原生还受实际时间、照明、物理与安全逻辑影响，这些检查不能证明引擎等价。\n')
    u = probe['rows'][0]
    err = max(abs(x-y) for x,y in zip(u['gradientSum'],probe['reference']['gradientSum'],strict=True))
    print(f"训练图探针种子 {u['seed']}。三组开局摘要相同。单位倍率与一期计数、胜负超时、均时和奖励范围相同，"
          f"梯度最大绝对差 {err:.3g}。下列摘要仅展示前 12 位。\n")
    table(['探针','原始开局','双方均速','单发命中','移动轨迹','生命轨迹','分歧'],
          [[NAMES[r['domain']],r['opening'][:12],'/'.join(f'{v:.2f}' for v in r['applied']['speed']),
            f"{r['applied']['hit']:.5f}",r['motion'][:12],r['health'][:12],r['samples']] for r in probe['rows']])
    print(f"排除 {reg['excludedSeeds']} 个已知种子和 {reg['excludedOpenings']} 组有记录的开局指纹。"
          f"两臂从相同的一期模型起步，仅训练 15 个门系数。每臂 {cfg['steps']} 步共 1,152 局，"
          '其他模块和原冠军对手冻结。随机化组每步各用一次移动 ±10% 或命中 ±12% 的单轴设置，普通组全程单位倍率。'
          '域分配与开局使用独立随机流，攻守配对。仅用末步，无开发选模。\n')
    rows = []
    for a in ('plain','randomized'):
        t = review['training'][a]
        g = review['sameTrainingStates'][a]
        rows.append([NAMES[a],t['stats']['choices'],t['stats']['early'],f"{t['steps'][-1]['movementL2']:.4f}",
                     f"{max(r['maxWeightError'] for r in t['steps']):.3g}",
                     '/'.join(f"{100*g['mean'][k]:.2f}%" for k in ('anchor','plain','randomized')),
                     f"{g['different']}/{g['samples']} ({g['different']/g['samples']:.2%})"])
    table(['训练样本来源','分歧','主动中断','参数位移 L2','独立 Adam 最大误差','同状态中断概率 一期/普通/随机化','两末步模型选择不同'],rows)
    print('同状态检查固定训练记录的特征、角色编号和时刻对应的抽样值，只重算这一次门的选择。'
          '没有把新动作传播到后续状态，不能当作验收频率或整局反事实。\n')
    offline(rep)
    server(read(out/'native/report.json'))
    print('## 复核索引\n')
    print('登记与来源见 plan.json、registered.json、history.json 和 source/。训练见 probe.json、step-*.json、'
          'samples-*.npz、locked.json 和两个模型。验收见 opened.json、results.jsonl、report.json、evaluated.json。'
          '独立核算见 review.json。专服见 native/report.json 与 native/game-*/ 下的请求、开局、逐局结果、退出记录和隔离策略。'
          '操作说明与限制见研究区 DOMAIN.md。')


if __name__=='__main__':
    report(Path(sys.argv[1]))
