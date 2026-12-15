"""Portable bindings and independent forward checks. No activation, grant or optimizer."""
import re

import branch
import head

need, key, raw = head.need, head.digest, head.encode
PUBLICATION = dict(file='resident-finished-0348-bacca8d8af84b586.json',
                   pin='d16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0',
                   state='ed1941ef1ecc048314d64cee5c21f9b9f4351aca91bca5e33d15acf71cbd2393',
                   model='a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e',
                   receipt='49c193f5f4bcfeb1306de7c8351916275ca5a50ac3deeed8201ff04fdce76f03',
                   step=219)
ZERO = '2914c7f72a2c97c3c8145ca641afcb71ce0bc7880fdbfc5ac96b28e04f356659'
PREFIX = {'fit':'fit', 'check':'chk'}
COLUMN = {'a':'R', 'b':'C'}


def same(a, b, why):
    need(raw(a) == raw(b), why)


def terms(mode, ext):
    need(mode in PREFIX and set(ext) == {'initial','snapshots','receipt'}, 'extension fields')
    zero, snapshots, receipt = ext['initial'], ext['snapshots'], ext['receipt']
    anchor = PUBLICATION['state']
    need(key(zero) == ZERO and branch.validate(zero) == 8 and zero['anchor'] == anchor and
         zero['base']['policy'] == PUBLICATION['model'] and zero['base']['seed'] == 110 and
         zero['base']['cursor'] == 12441 and zero['updates'] == 0, 'frozen initial branch')
    if mode == 'fit':
        need(snapshots == {} and receipt is None, 'fit must use the old selector')
        arms = {lane:dict(input='six', branch=ZERO) for lane in COLUMN}
    else:
        need(type(snapshots) is dict and set(snapshots) == set(COLUMN) and type(receipt) is dict,
             'two check snapshots and update receipt required')
        rate = receipt.get('rate')
        need(head.real(rate) and 0 < rate <= 1, 'branch update rate')
        arms = {}
        for lane, label in COLUMN.items():
            b = snapshots[lane]
            need(branch.validate(b) == 8 and b['updates'] == 1 and b['previous'] == ZERO and
                 b['anchor'] == anchor and key(b['base']) == anchor and any(b['theta'][64:]) and
                 not any(b['velocity'][:64]), 'one readout update')
            same(b['theta'][:64], zero['theta'][:64], 'hidden change at the first update')
            # First-step identity only. Never derive a gradient or generate replacement weights.
            need(all(w == rate*v for w,v in zip(b['theta'][64:], b['velocity'][64:])),
                 'first readout versus momentum')
            arms[lane] = dict(input=label, branch=key(b))
        source = receipt['fit']
        need(set(source) == {'run','zip','request','approval','receipt','audit'} and
             re.fullmatch('fit[0-9a-f]{12}', source['run']) and
             all(head.valid_sha(v) for k,v in source.items() if k != 'run') and
             head.valid_sha(receipt['updateApproval']), 'fit provenance')
        same(receipt, dict(schema='route-branch-update/1',fit=source,updateApproval=receipt['updateApproval'],
                           parent=anchor,initial=ZERO,width=8,updates=1,games=4,arms=arms,
                           constant=.25,rate=rate,officialUpdates=0), 'training receipt or slot')
    return dict(window=mode, domain='route-branch-'+mode+'/1/', seed=110, start=0,
                parent=anchor, initial=ZERO, arms=arms, constant=.25 if mode=='check' else None,
                receipt=key(receipt) if receipt is not None else None)


def validate(e, mode, collector):
    need(e['collector'] == collector, 'collector identity')
    same(e['lanes'], {k:dict(role='L',published=PUBLICATION) for k in COLUMN}, 'pinned common publication')
    same(e['study'], terms(mode,e['extension']), 'experiment binding')


def packet(e, lane, pkt):
    arm = e['study']['arms'][lane]
    if arm['input'] != 'six':
        pkt = dict(pkt, branch=arm['branch'], column=arm['input'],
                   snapshot=raw(e['extension']['snapshots'][lane]).decode())
    return pkt


def attach_side(p, j, pkt, load):
    import reconcile
    pending = p.parent.parent/'pending'
    e = load(pending/'eval.json',load(pending/'request.json')['evaluation'])
    mode = e['study']['window']
    arm = e['study']['arms'][p.name]
    rows, digest = reconcile.columns(p/'capture'/('reach%d.jsonl' % j['ordinal']))
    need(pkt['domain'] == e['study']['domain']+j['episode'] and pkt['game']==j['episode'] and
         pkt['model']==PUBLICATION['model'], 'branch draw domain')
    state = e['extension']['initial']
    if mode == 'check':
        state = e['extension']['snapshots'][p.name]
        need(pkt['column']==arm['input']==COLUMN[p.name] and
             pkt['snapshot'].encode()==raw(state) and pkt['branch']==key(state)==arm['branch'],
             'branch assignment')
    return dict(pkt, _columns=rows, _side=digest, _state=state, _input=arm['input'])


def forward(pkt, i, rows, mask):
    need(type(i) is int and 0 <= i < len(pkt['_columns']), 'missing reach row')
    item = pkt['_columns'][i]
    need(item['ordinal']==i+1 and item['game']==pkt['game'] and type(item['reach']) is list and
         len(item['reach'])==len(rows) and all(head.real(x) and 0<x<=1 for x in item['reach']),
         'reach order or identity')
    reach = [.25]*len(rows) if pkt['_input']=='C' else item['reach']
    result = branch.evaluate(pkt['_state'],rows,mask,reach)
    if pkt['_input']=='six':
        base = head.forward(pkt['_state']['base']['model'],rows,mask)
        same(result[:3],base[:3],'zero drift')
    return result
