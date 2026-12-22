"""Read the sealed seventh-stage run. No parameter or rollout changes."""
from collections import Counter
import json
from pathlib import Path
import sys

from hunt_review import read

NAMES = {'basic':'基础回报','anchor':'遮蔽参照','hunt':'协同追猎',
         'standard':'标准','held':'留出合并','fastLight':'快移低命中','slowHeavy':'慢移高命中',
         'deep_close_combat_4':'近战 4','deep_frozen_armory':'冰封军械库','deep_meet_on_the_battleground':'战场相逢'}
ARMS = ('anchor','basic','hunt')
SETS = ('standard','held','fastLight','slowHeavy')
SLICES = [('all/all','合计'),('0/all','第一批'),('1/all','第二批'),
          ('all/deep_close_combat_2#0','近战 2'),('all/deep_frozen_armory#0','冰封军械库'),
          ('all/deep_meet_on_the_battleground#0','战场相逢')]


def table(head, data):
    print('| '+' | '.join(head)+' |')
    print('|'+'---|'*len(head))
    for row in data:
        if len(row)!=len(head):
            raise ValueError(head)
        print('| '+' | '.join(map(str,row))+' |')
    print()


def counts(g, names='wins losses timeouts'):
    return '/'.join(str(int(g[k])) for k in names.split())


def ci(g, metric):
    x = g['delta'][metric]
    limits = g['ci95'][metric]
    if x is None:
        return '—'
    if limits is None:
        return f'{x:+.2f} [分母不足]'
    return f'{x:+.2f} [{limits[0]:+.2f}, {limits[1]:+.2f}]'


def rate(x):
    return '—' if x is None else f'{x:.2f}%'


def arm_result(rep, domain, arm):
    key = domain+'/all/all'
    g = rep['groups']['hunt-anchor' if arm=='anchor' else 'hunt-basic'][key]
    return g['candidate' if arm=='hunt' else 'baseline']


def train(out, review):
    print('## 执行路径与更新核验\n')
    print('只测进攻。第 78 代原配置固定防守，进攻配套固定，沿用一期 2 秒意图门。'
          '三组进攻 G1 统一屏蔽全局战斗热度和队友已响应标志，未续训参照与原始一期存在输入差别。'
          '合法感知、个人记忆、实际送达的访问和预约记录保留。反事实测试覆盖 G1 全部层和选房结果。'
          '冻结的 G2 合作与交互路径仍可单独使用相关字段，不能推断整条行为链都已屏蔽。\n')
    print('每臂 8 步，每步 4 组开局各 24 局，正反两个参数扰动，共 1,536 局。'
          '每步 3 组标准、1 组单因素扰动。两臂只改 32 个选房末层权重，使用相同方向和开局，第一步逐组轨迹一致。'
          '主组在胜负回报上增加有条件的搜索、复接、分路后共同目视、优势残局转胜和缺员约束。'
          '没有直接奖励距离或跑图次数。只取末步，不筛选。\n')
    reg = read(out/'registered.json')
    print(f"登记排除 {reg['excludedSeeds']} 个已知种子和 {reg['excludedOpenings']} 个已有开局指纹。"
          '训练图预检中 765 次实际过门有 170 次在后续感知中清除目标，169 次当拍见敌。'
          '改在移动后、感知前读取执行情况，首次跨房从 537 恢复为 702，到房从 221 恢复为 246。'
          '两次开局和执行摘要一致，登记后未改训练或验收代码。\n')
    rows = []
    for a,s in review['training'].items():
        u = s['training']
        rows.append([NAMES[a],s['changed'],f"{s['l2']:.4f}",f"{max(t['maxError'] for t in s['steps']):.3g}",
                     u['free'],counts(u,'changed changedCommit changedMoved changedReached')])
    table(['训练臂','参数改变数','位移 L2','更新最大误差','自由选房','扰动相对参照的变化/新提交/首次跨房/到房'],rows)


def summary(rep):
    print('## 独立离线验收\n')
    print('共 5,184 局。三图、两批、每批每图 4 个独立种子组，共 24 组。每组 24 局，攻方固定为被测侧。'
          '每模型标准 576 局，留出 1,152 局。快移低命中为速度 ×1.10、命中 ×0.88，慢移高命中为速度 ×0.90、命中 ×1.12。'
          '两个组合在本阶段训练中未使用，开局相同。以下三类超时依次为双方未目视、目视后僵持、目视后残员。\n')
    rows = []
    for d in SETS:
        for a in ARMS:
            g = arm_result(rep,d,a)
            rows.append([NAMES[d],NAMES[a],counts(g),rate(100*g['wins']/g['games']),
                         rate(100*g['timeouts']/g['games']),counts(g,'noContact stalemate remnants'),
                         f"{g['seconds']:.2f}",f"{g['missing']:.3f}"])
    table(['环境','进攻模型','胜/负/超时','胜率','超时率','三类超时','均时秒','平均终局缺员'],rows)
    print('### 配对差异\n')
    print('表中差值为前者减后者。胜、负、超时和残员超时用全部局数为分母，差值为百分点。缺员指终局不可战的人数，'
          '包含失能。区间按批次和地图分层，每层重抽 4 个完整种子组，同组所有局、模型和域一起保留。'
          '20,000 次重采样的 95% 百分位区间只反映开局不确定性，每层独立组数少。只有一次配对训练，不含重训方差。\n')
    for contrast,groups in rep['groups'].items():
        a,b = contrast.split('-')
        print(f"#### {NAMES[a]}减{NAMES[b]}\n")
        rows = []
        for d in SETS:
            for suffix,part in SLICES:
                if d not in ('held','standard') and part!='合计':
                    continue
                g = groups[d+'/'+suffix]
                rows.append([NAMES[d]+' · '+part,counts(g['baseline']),counts(g['candidate']),
                             *[ci(g,k) for k in ('wins','timeouts','remnants','missing')]])
        table(['分组','参照胜/负/超时','被测胜/负/超时','胜率差','超时率差','残员超时率差','缺员差'],rows)
    print('### 结果转换\n')
    print('每列一项参照结果，格内依次为主候选的胜、负、超时。\n')
    rows = []
    for d in ('standard','held'):
        for a in ('basic','anchor'):
            matrix = rep['transitions']['hunt-'+a][d+'/all/all']
            rows.append([NAMES[d],NAMES[a],*['/'.join(map(str,r)) for r in matrix]])
    table(['环境','参照','原胜 → 胜/负/超时','原负 → 胜/负/超时','原超时 → 胜/负/超时'],rows)


def behavior(rep,review):
    print('## 搜索、分路与残局\n')
    print('各事件按出现过的局数计。早接敌要求 40 秒内见敌，见敌者近 8 秒实际跨房，进攻方尚未低于 4 人。'
          '复接要求全队失去目视至少 3 秒，路线复接还要求目视者在失联后且近 8 秒跨房。'
          '分路要求不同进攻者 4 秒内各有有效跨房，排除跟随同一条边。共同目视要求分路的两人在 8 秒内同时看见同一个目标。'
          '共同开火代理另要求同拍瞄准该目标、有开火记录且未投掷。没有测量包抄角度或双侧命中。\n')
    all_games = [(d,a,arm_result(rep,d,a)) for d in SETS for a in ARMS]
    table(['环境','模型','见敌','早接敌','复接','路线复接','有线索跨房','分路','共同目视','共同开火代理'],
          [[NAMES[d],NAMES[a],*[g[k] for k in ('attackSight','search','reacquire','routeReacquire','clueMove',
                                             'split','jointSight','jointFire')]] for d,a,g in all_games])
    print('残局为双方仍有战力且任一方只剩 1 至 2 人。接敌和无目视按进攻全队判定，同一局可先后属于两类。'
          '自由选房至少有两项合法选择。优势指此时进攻人数严格较多。条件转胜率的分母会随策略变化。\n')
    table(['环境','模型','进入残局','有目视/无目视','曾可选/无目视可选','有跨房','优势转胜/进入','转胜率','可选优势转胜/进入','转胜率'],
          [[NAMES[d],NAMES[a],g['remnant'],counts(g,'engagedRem blindRem'),counts(g,'freeRem blindFreeRem'),
            g['movedRem'],counts(g,'favoredWin favored'),rate(g['conversion']),counts(g,'freeFavoredWin freeFavored'),
            rate(g['freeConversion'])] for d,a,g in all_games])
    print('残员超时按最后有效决策拍的进攻方目视状态互斥拆分。最后三列独立考察整段残局内的机会和跨房。\n')
    table(['环境','模型','残员超时','末拍接敌/无目视','全程无自由选择','无目视时曾可选','残局中有跨房'],
          [[NAMES[d],NAMES[a],g['remnants'],counts(g,'remTOContact remTOBlind'),g['remTONoChoice'],
            g['remTOBlindOpportunity'],review['evaluation'][d]['counts'][a]['movedInRemTO']] for d,a,g in all_games])
    print('主候选减基础回报，除条件转胜率外均以所有对局为分母。\n')
    table(['分组','早接敌','路线复接','共同目视','共同开火代理','优势转胜率','可选优势转胜率'],
          [[NAMES[d],*[ci(rep['groups']['hunt-basic'][d+'/all/all'],k) for k in
                      ('search','routeReacquire','jointSight','jointFire','conversion','freeConversion')]] for d in SETS])
    print('### 实际选房与动作安全\n')
    print('在当前轨迹上用相同抽样值替换末层重评分。选择不同包含改为保持。同一提交只记第一道跨房和首次到房，'
          '改派、接敌中断、路径失败等都会减少后续可追踪数。没有将不同决策视作已到达，更不等于到达 G2 的具体点位。\n')
    rows = []
    for d in ('standard','held'):
        for a in ARMS:
            ds = ['standard'] if d=='standard' else ['fastLight','slowHeavy']
            u,t = [sum((Counter(rep[key][z+'/'+a]) for z in ds),Counter()) for key in ('usage','gates')]
            rows.append([NAMES[d],NAMES[a],counts(u,'wait forced free'),counts(u,'commits moved reached'),
                         counts(u,'changed changedCommit changedMoved changedReached'),u['contactAfter'],
                         counts(t,'choices early'),counts(t,'illegal safetyFault')])
    table(['环境','模型','等待/强制/自由','提交/首跨/到房','变化/新提交/首跨/到房','跨房即接敌','门分歧/中断','非法/安全错误'],rows)


def late_games(out):
    print('### 补充诊断 · 终局人数占优仍超时\n')
    print('按原始终局记录另切分，未用于选模。只看双方曾见敌、超时时任一方余 1 至 2 人且进攻方人数更多的对局。'
          '末拍目视指计时结束前的最后一个有效决策拍，不代表整局持续交火。'
          '下列事件可以重叠。全程有视野只要求每个残局决策拍至少一名进攻者有目视，可以换人或换目标。\n')
    logs = list(map(json.loads,(out/'results.jsonl').read_text().splitlines()))
    rows = []
    for d in ('standard','held'):
        for a in ARMS:
            rem = [g for r in logs if r['arm']==a and (r['domain']=='standard')==(d=='standard')
                   for g in r['games'] if not g['outcome'] and g['sight'] is not None
                   and 0<min(g['alive0'],g['alive1'])<=2]
            late = [g for g in rem if g['alive1']>g['alive0']]
            rows.append([NAMES[d],NAMES[a],len(rem),len(late),
                         *[sum(g[k] is not None for g in late) for k in
                           ('freeRem','freeFavored','movedRem','blindFreeRem')],
                         sum(g['lastSight'] for g in late),sum(g['blindTicks']==0 for g in late)])
    table(['环境','模型','残员超时','终局占优','曾可选','占优时可选','曾跨房','无目视时可选','末拍目视','残局全程有视野'],rows)


def native_summary(server):
    print('## 专服迁移诊断\n')
    print('全部 6 对 12 局保留。进攻方轮换联盟与分离派，三图各两对，同一对只换 G1。'
          '临时 DLL、探针、隔离规则和开局可比判据沿用第五阶段。近战 4 和冰封军械库限时 120 秒，战场相逢 180 秒。'
          '原生只核实载入和调用，未在专服逐帧测量分路与包抄，不据胜负选模。\n')
    rows = []
    for a in ('anchor','hunt'):
        u = server['usage'][a]
        g = server['totals'][a]
        rows.append([NAMES[a],counts(g),f"{g['seconds']:.2f}",counts(g,'entered closed'),u['inferences'],
                     counts(u,'spatialPicks reachedPoint'),u['combatDec'],counts(u,'intentChoices intentEarly'),
                     counts(u,'intentIllegal sameFrameSafetyYield')])
    table(['模型','胜/负/超时','均时秒','进入/结束残局','推理','选点/到点','战斗决策','门分歧/中断','非法/安全让位'],rows)
    rows = []
    for pair in server['comparisons']:
        x = pair['detail']
        a,b = [next(g for g in server['games'] if g['arm']==k and g['seed']==pair['seed']) for k in ('anchor','hunt')]
        rows.append([pair['seed'],NAMES[pair['map']],a['faction'],counts(a['result']),counts(b['result']),
                     int(pair['comparable']),f"{x['release']:.4f}",int(x['exactHullXYWH']),
                     x['rangeChanges'] if x['exactHullXYWH'] else '—',len(x['gearSlots'])])
    table(['种子','图','进攻阵营','参照胜/负/超时','主组胜/负/超时','五期可比','最大放行偏差','物理房间一致','视距差异房间','物品差异槽'],rows)
    n = sum(p['comparable'] for p in server['comparisons'])
    print(f'符合五期可比口径 {n}/6 对。另按忽略编号的房间矩形多重集比较物理几何，相同时才匹配视距。'
          '原生初始化与实体编号可能不同，共同采集 openingStats 可能预热光照缓存。\n')


def report(out):
    rep,review = read(out/'report.json'),read(out/'review.json')
    print('# 第七阶段 · 进攻与残局\n')
    print('**'+('通过' if rep['verdict']['passed'] else '未通过')+'预登记门槛。** 保持冠军和部署不变。\n')
    print('### 预登记门槛\n')
    criteria = [('Interval','留出胜率差区间下界大于零'),('Slices','两批与两个组合分别增加'),
                ('Standard','标准胜率降幅不超过 2 点'),('heldPace','留出超时和残员超时均不增加'),
                ('standardPace','标准超时和残员超时均不增加'),('heldSafety','留出缺员增幅不超过 0.10 人'),
                ('standardSafety','标准缺员增幅不超过 0.10 人')]
    table(['判据','相对基础回报','相对遮蔽参照'],
          [[title,*['通过' if rep['verdict']['checks'][a+k] else '未通过' for a in ('basic','anchor')]]
           for k,title in criteria])
    train(out,review)
    summary(rep)
    behavior(rep,review)
    late_games(out)
    native_summary(read(out/'native/report.json'))
    print('## 证据索引\n')
    print('plan.json 和 registered.json 登记，source/ 保存锁定源码。step-*.json 包含每次正负扰动的'
          '逐局事件、回报和更新。locked.json 绑定训练记录与模型，opened.json 记录开启验收。'
          'results.jsonl、report.json 和 review.json 分别为原始验收、完整统计和独立复核。'
          'native/game-*/ 保存各局请求、实际开局、装载、结果和隔离日志。复核命令见 HUNT.md。')


if __name__=='__main__':
    report(Path(sys.argv[1]))
