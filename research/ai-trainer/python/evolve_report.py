"""Read-only tables for stage eight. Decisions come solely from the sealed files."""
import argparse
import csv
from pathlib import Path
import sys

from hunt_review import read

OBJECTIVES = {'basic':'基础','hunt':'追猎'}
DOMAINS = {'standard':'标准','held':'组合留出','fastLight':'快移低命中','slowHeavy':'慢移高命中'}
MAPS = {'deep_close_combat_2#0':'近战 2','deep_frozen_armory#0':'冰封军械库',
        'deep_meet_on_the_battleground#0':'战场相逢'}
NAMES = {'start':'共同起点','control':'仅 G1','joint':'联合','shallow':'浅层','deep':'深层',
         'anchor':'屏蔽参照','champion':'原冠军','incumbent':'守擂','challenger':'挑战'}
EFFECTS = {'basic-32-vs-basic-8':'基础 32 − 8','hunt-32-vs-hunt-8':'追猎 32 − 8',
           'hunt-32-vs-basic-32':'追猎 32 − 基础 32','basic-32-vs-anchor':'基础 32 − 屏蔽参照',
           'hunt-32-vs-anchor':'追猎 32 − 屏蔽参照','basic-32-vs-champion':'基础 32 − 原冠军',
           'hunt-32-vs-champion':'追猎 32 − 原冠军','anchor-vs-champion':'屏蔽参照 − 原冠军'}
COMPARE = {'joint-control':'联合 − 仅 G1','joint-start':'联合 − 起点','control-start':'仅 G1 − 起点',
           'deep-joint':'深层 − 联合','deep-shallow':'深层 − 浅层'}
MAIN = ('standard','held')


def table(title,cols,rows):
    print('### '+title+'\n')
    print('| '+' | '.join(cols.split())+' |')
    print('| '+' | '.join(['---']*len(cols.split()))+' |')
    for line in rows:
        if len(cols.split())!=len(line):
            raise ValueError((cols,line))
        print('| '+' | '.join(map(str,line))+' |')
    print()


def name(a):
    if a in NAMES:
        return NAMES[a]
    s,arm,step = a.split('-')
    return f'流{s} {OBJECTIVES[arm]} {step}'


def effect(v,k,fmt='+.2f'):
    x,ci = v['delta'][k],v['ci95'][k]
    if x is None:
        return '—'
    return f'{x:{fmt}}' + (' ['+', '.join(f'{y:{fmt}}' for y in ci)+']' if ci else ' [—]')


def pct(n,den):
    return f'{100*n/den:.1f}%' if den else '—'


def ratio(n,d):
    return f'{n}/{d} · '+pct(n,d)


def score(v):
    return [v['games'],f"{v['wins']}/{v['losses']}/{v['timeouts']}",pct(v['wins'],v['games']),
            pct(v['timeouts'],v['games']),pct(v['remnants'],v['games']),f"{v['seconds']:.1f}",
            f"{v['missing']:.3f}",ratio(v['seenFavoredWins'],v['seenFavored']),
            ratio(v['freeFavoredWin'],v['freeFavored'])]


HEAD = '局 胜/负/超 胜率 超时 残员超时 秒 减员 见敌占优转胜 自由占优转胜'


def gap(v):
    return [effect(v,k) for k in ('wins','timeouts','remnants','missing','seenConversion')]


GAP = '胜率 超时 残员超时 减员 见敌占优转胜'


def sensitivity(root):
    review = read(root/'review-scale.json')
    print('## 8A 更新和留一组敏感性\n')
    def info(a):
        return [ratio(a['anyReverse'],a['steps']),ratio(a['reverse'],a['omissions']),
                a['tiedSteps'],a['toTie'],a['bothTie'],a['fromTie']]
    rows = []
    for label,values in [('七期',review['previous'])]+[
            ('八期前 '+i+' 步',x) for i,x in review['prefixes'].items()]:
        for a,display in OBJECTIVES.items():
            rows.append([label,display,*info(values[a]['standard'])])
    head = '可反向步数 逐次剔除反向 原平步数 非平变平 双平 平变非平'
    table('固定 75∶25，仅轮流剔除标准开局','阶段 奖励 '+head,rows)
    table('八期全部训练步，按剔除类型拆分','类型 奖励 '+head,
          [[label,desc,*info(review['aggregate'][a][k])] for k,label in
           [('standard','标准'),('single','单因素'),('all','合并')] for a,desc in OBJECTIVES.items()])
    rows = []
    for key,v in review['streams'].items():
        x = v['summary']['standard']
        ckpt = {j['step']:j for j in v['checkpoints']}
        distance = [format(ckpt[i]['l2'],'.3f') if i in ckpt else '—' for i in (8,16,32)]
        rows.append([key,*distance,ckpt.get(32,{}).get('clipped','—'),
                     ratio(x['anyReverse'],x['steps']),ratio(x['reverse'],x['omissions']),
                     sum(d['reclassified'] for d in v['detail'])])
    table('每流选房权重相对起点的 L2 距离','训练流 第8步 第16步 第32步 末步触界维数 标准组可反向步 标准组逐次反向 全组修正步数',rows)
    print('整数回报按有理数计算，方向与 1e−10 容差一致。修正步数比较原浮点记录与全部组剔除后严格反向的判断。'
          '未回写原更新。七期每步只有三次标准组剔除，八期有六次，因此跨期更宜参照逐次比例。\n')


def transitions(audit,stage,keys):
    rows = []
    for k,name_ in keys.items():
        for d in MAIN:
            mat = audit[stage]['transitions'][k][d+'/all/all']
            rows.append([name_,DOMAINS[d],*[' / '.join(map(str,z)) for z in mat],mat[2][0],mat[2][1],mat[0][1]])
    table('同开局胜负转换，格内依次为新胜、新负、新超时','比较 环境 原胜 原负 原超时 超转胜 超转负 胜转负',rows)


def acceptance(result,keys):
    rows = []
    for a,desc in keys.items():
        for d in MAIN:
            g = result['groups'][a][d+'/all/all']
            rows.append([desc,DOMAINS[d],*gap(g)])
    table('主比较及整组 95% 区间','比较 环境 '+GAP,rows)


def slices(result,keys):
    rows = []
    for a,desc in keys.items():
        for d,m in [(u,'all') for u in list(DOMAINS)[2:]]+[(u,m) for u in MAIN for m in MAPS]:
            r = result['groups'][a][d+'/all/'+m]
            rows.append([desc,DOMAINS[d],MAPS.get(m,'三图'),r['independentGroups'],*gap(r)])
    table('按图与单个留出组合复核','比较 环境 地图 开局组 '+GAP,rows)


def scale(root,audit):
    sensitivity(root)
    dev = read(root/'a-dev/report.json')
    print('## 8A 固定开发集\n')
    rows = []
    for x,y in dev['curve']['checkpoints'].items():
        rows.append([x,*[f'{v:.2f}' for v in y['mean']],f"{y['delta'][0]:+.2f}",y['positive'],
                     y['median'],'通过' if y['eligible'] else '未过'])
    table('三流平均曲线，只有第 32 步参与选择','组别 胜率% 超时% 残员超时% 减员 胜率差 正向流数 中位流 条件',rows)
    print('后续 G1 起点为 **'+name(dev['curve']['selected'])+'**。\n')
    table('各模型开发局','策略 '+HEAD,[[name(a),*score(v)] for a,v in dev['metrics'].items()])
    t = read(root/'a-test/report.json')
    print('## 8A 独立主图\n')
    for k,v in t['volume'].items():
        print('- '+OBJECTIVES[k]+('通过加量门槛' if v['passed'] else '未过，失败项为 '+
              '、'.join(j for j,ok in v['tests'].items() if not ok))+'。')
    print()
    keys = {'all/'+k:n for k,n in EFFECTS.items()}
    acceptance(t,keys)
    primary = dict(list(keys.items())[:3])
    transitions(audit,'a-test',primary)
    slices(t,primary)
    rows = []
    for k,n in list(EFFECTS.items())[:5]:
        for s in range(3):
            for d in MAIN:
                rows.append([n,s,DOMAINS[d],*gap(t['groups'][str(s)+'/'+k][d+'/all/all'])])
    table('逐流比较','比较 流 环境 '+GAP,rows)
    print('下表使用已封存的同批对局，按模型并排列出两个参照。第 8 步相对这两个参照的差值是补充统计，'
          '第 32 步配对结果同时与登记分析核对。第 16 步仅进入开发集。\n')
    for d in MAIN:
        refs = audit['a-test']['references'][d]
        table(DOMAINS[d]+'逐模型与两个参照的差值','模型 对屏蔽胜率 对原冠军胜率 对屏蔽超时 对原冠军超时',
              [[name(k),*[effect(v[ref],metric) for metric in ('wins','timeouts')
                           for ref in ('anchor','champion')]]
               for k,v in sorted(refs.items(),key=lambda x:(x[0][0],x[0][2:6],int(x[0].split('-')[2])))])
        rows = []
        for a,v in t['summary'][d].items():
            u = v['route']
            delta = [ratio(u['changed'],u['free']),u['changedCommit'],u['changedMoved'],u['changedReached']]
            rows.append([name(a),*score(v),*(['—']*4 if a=='champion' else delta)])
        table(DOMAINS[d]+'各模型与同状态选房变化','策略 '+HEAD+' 选房改变/自由 改后提交 开始跨房 抵达',rows)
    print('A 的选房变化相对当前编码下的未续训打分层。原冠军使用原始整套模型，其选房没有做该反事实，表中标作横线。\n')


def joint(root,audit):
    print('## 8B 联合解冻与 8C 判定\n')
    dec = read(root/'c-decision.json')
    print('A 续训起点'+('达标' if dec['aSupport'] else '未达标')+'，B 开发门槛'+
          ('通过' if dec['bChecks']['passed'] else '未过')+'，'+('启用 8C 有界对照' if dec['trigger'] else
          '保留记忆和图特征冻结')+'。进攻侧没有可执行的防守指挥路径，指挥头保持冻结。\n')
    for k in (['B','C'] if dec['trigger'] else ['B']):
        display = name if k=='B' else {'start':'8B 联合起点','control':'继续联合','joint':'加开偏置'}.__getitem__
        dev = read(root/k/'development.json')
        table('8'+k+' 开发集','策略 '+HEAD,[[display(a),*score(v)] for a,v in dev['metrics'].items()])
        print('开发未过项为 '+('、'.join(n for n,ok in dev['gate']['checks'].items() if not ok) or '无')+'。\n')
        table('8'+k+' 实际改变维数及 L2 距离','策略 选房 空间 六动作 记忆 图特征',
              [[display(a),*[f"{z['changed']} / {z['norm']:.4f}" for z in v]] for a,v in audit[k]['changed'].items()])
    if dec['trigger']:
        print('8C 开发达标，保留深层候选。\n' if dev['gate']['passed'] else
              '8C 开发未过，联赛首轮及专服使用 8B 联合候选。深层与浅层仍按登记在主图评估。\n')
    t = read(root/'b-test/report.json')
    keys = {k:v for k,v in COMPARE.items() if k in t['groups']}
    print('联合验收'+('通过' if t['verdict']['passed'] else '未过')+'。\n')
    acceptance(t,keys)
    transitions(audit,'b-test',keys)
    slices(t,{'joint-control':keys['joint-control']})
    rows = []
    for d in ('fastLight','slowHeavy'):
        for m,label in MAPS.items():
            g = t['groups']['joint-control'][d+'/all/'+m]
            before,after = (g[k] for k in ('baseline','candidate'))
            rows.append([DOMAINS[d],label,g['independentGroups'],before['games'],before['wins'],after['wins'],
                         after['wins']-before['wins'],effect(g,'wins'),effect(g,'timeouts')])
    table('事后定位，联合对仅训 G1，未用于选择','环境 地图 开局组 每臂局数 对照胜 联合胜 净增胜 胜率差 超时差',rows)
    if dec['trigger']:
        print('### 8C 新开局事后对照\n')
        print('浅层为继续训练选房、空间和六动作，深层在同预算下额外更新记忆和图特征偏置。'
              '以下按锁定策略比较，不改变此前开发回退。\n')
        table('深层减浅层，同批新开局','环境 '+GAP+' 自由占优转胜',
              [[label,*gap(g),effect(g,'freeConversion')] for d,label in DOMAINS.items()
               for g in [t['groups']['deep-shallow'][d+'/all/all']]])
    rows,move,detail = [],[],[]
    for d in MAIN:
        for a,v in t['summary'][d].items():
            prefix = [DOMAINS[d],name(a)]
            rows.append([*prefix,*score(v)])
            u = v['actual']
            move.append([*prefix,u['pointCommit'],u['pointChanged'],u['pointReached'],u['changedPointReached'],
                         u['proposalChanged'],ratio(u['combatChanged'],u['combatIssued']),
                         ratio(u['walkContact'],u['combatContact']),u['contactRoomChange']])
            detail.append([*prefix,ratio(u['walkRem'],u['remContact']),u['remRoomChange'],
                           u['remShot'],v['remTOContact'],v['remTOBlind'],
                           *[pct(u['action'+str(i)],u['combatIssued']) for i in range(6)]])
    table('独立主图各组表现','环境 策略 '+HEAD,rows)
    table('实际执行，按角色和决策拍计数','环境 策略 有效点提交 变更提交 到点 变更到点 提议变更 门后变更/下发 可见局移/目视 目视跨房',move)
    table('残局目视走位及全局六动作下发占比','环境 策略 残局局移/目视 残局跨房 残局射击 末拍见敌超时 末拍失视超时 原地 推进 掩护 破片 烟雾 压制',detail)
    print('选点和六动作差异以共同起点的输出头在同一状态上重算。提议改变但门后仍执行同一动作时，只计提议变更。'
          '到点限目标未被改派的跨房进入，未记到到点可能因接敌、改派或中断。局移按目视时实际局部位移计，含近战和退避。'
          '末拍见敌和失视只拆解残员超时，不表示全局一直交战。\n')


def league(root,audit):
    print('## 8D 隔离联赛\n')
    rounds,results = [],[]
    for n,item in enumerate(audit['league'],1):
        path = root/'league'/f'round-{n}'
        report = read(path/'report.json')
        entry = read(path/'entry.json')
        fails = '、'.join(k for k,ok in report['verdict']['checks'].items() if not ok)
        rounds.append([n,item['origin'],report['overall']['baseline']['games'],effect(report['overall'],'wins'),
                       effect(report['overall'],'timeouts'),effect(report['overall'],'remnants'),
                       fails or '无',entry['action'],entry['source']])
        for k,v in report['behavior'].items():
            results.append([n,name(k),*score(v)])
    table('每轮决定','轮 候选来源 每臂局数 胜率差 超时差 残员超时差 未过项 动作 在位',rounds)
    table('每轮结果','轮 策略 '+HEAD,results)
    for n in range(1,len(rounds)+1):
        report = read(root/'league'/f'round-{n}'/'report.json')
        table(f'第 {n} 轮，按地图和对手拆分','分组 守擂胜/负/超 挑战胜/负/超 胜率差 超时差',
              [[k,*['/'.join(str(v[x][m]) for m in ('wins','losses','timeouts')) for x in ('baseline','candidate')],
                effect(v,'wins'),effect(v,'timeouts')] for k,v in report['byOpponentAndMap'].items()])
    first = read(root/'league/round-1/report.json')['margins']
    print('首轮对原冠军防守、历史 42、预留组合的净增胜场依次为 '+
          '、'.join(format(first[k],'+d') for k in ('g78','archive42','reserve'))+
          '。联赛使用训练图库内的新开局，晋级只改变隔离副本。独立主图验收与专服诊断单列，'
          '拒绝时保留原快照，正式冠军未参与写入。\n')


def native(root):
    native = read(root/'native/report.json')
    print('## 隔离专服执行诊断\n')
    names = {'start':'共同起点','joint':'锁定候选'}
    rows,calls = [],[]
    for a,label in names.items():
        v = native['totals'][a]
        rows.append([label,*[int(v[k]) for k in ('games','wins','losses','timeouts','remnants')],
                     f"{v['seconds']:.2f}",int(v['dead']),int(v['incapacitated'])])
        u = native['usage'][a]
        calls.append([label,*[u[k] for k in ('inferences','commandCalls','spatialPicks','reachedPoint',
                      'combatDec','intentChoices','intentHeld','intentEarly','intentIllegal','sameFrameSafetyYield')]])
    table('保留所有对局，按进攻方统计','组别 局 胜 负 超时 残员超时 均秒 死亡 失能',rows)
    table('进攻路径实际调用','组别 推断 指挥 空间选点 到点 战斗 门分歧 维持 提前中断 非法 安全让步',calls)
    pairs = [p['detail'] for p in native['comparisons']]
    table('预登记可比性与辅助拆分','地图 种子 预登记几何 按ID物理房间 忽略ID物理房间 视距相同 装备相同 放行偏移槽数 可比',
          [[v['map'],v['seed'],*['—' if v[k] is None else '是' if v[k] else '否' for k in
            ('registeredGeometry','sameHullXYWHByID','exactHullXYWH','equalRanges','loadoutOK')],
             v['releaseSlots'],'是' if v['comparable'] else '否'] for v in pairs])
    print('每组使用自己的 graph、space、combat，执行配置为 G2 override、战斗 override、两秒门。'
          '攻方不派发防守指挥。详情与各局文件哈希见 native/report.json。物理房间按坐标和宽高多重集比较，'
          '仅物理相同时比较匹配房间的可见距离。视距受灯光和缓存影响。两侧共同启用开局记录也可能预热缓存。'
          '保留全部开局差异，专服小样本仅检查装载和调用。\n')


def export(root):
    w = csv.writer(sys.stdout,lineterminator='\n')
    w.writerow(['stage','contrast','domain','batch','layout','groups','streams','gamesPerStream','metric',
                'unit','delta','lo95','hi95'])
    for stage in ('a-test','b-test'):
        for contrast,panel in read(root/stage/'report.json')['groups'].items():
            for key,g in panel.items():
                for k in ('wins','losses','timeouts','noContact','stalemate','remnants','seconds','missing',
                          'conversion','freeConversion','seenConversion'):
                    unit = {'missing':'people/game','seconds':'s/game'}.get(k,'pp')
                    w.writerow([stage,contrast,*key.split('/'),g['independentGroups'],g['streams'],
                                g['perStreamGames'],k,unit,g['delta'][k],*(g['ci95'][k] or ('',''))])


def report(root):
    audit = read(root/'review-panel.json')
    print('# 第八阶段统计表\n')
    print('全部胜负均从进攻方看。差值取后测策略减参照，正负号对应表中减法。胜率、超时与转化差的单位为百分点，'
          '减员为每局缺少的进攻人数，时间为场均秒数。括号给出按开局整组重采样的 95% 区间。'
          '每个环境 18 个开局，每图 6 个，组合留出保留同种子配对。三流合并时同一参照会重复配对，不能视为独立局。\n')
    print('残员超时要求曾接敌且终局至少一方剩余不超过两人。见敌占优指进攻方首次在残局人数占优前或同拍已经见过敌人。'
          '自由占优指残局人数占优时至少有一次自由选房机会，两者不是同一个分母。各策略条件子集可能不同。'
          '详细口径和复核命令见 EVOLVE.md。\n')
    scale(root,audit)
    joint(root,audit)
    league(root,audit)
    native(root)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('--csv',action='store_true')
    args = parser.parse_args()
    (export if args.csv else report)(args.root)
