"""Per-declaration evidence. A sufficient exclusion is not a reconstruction of the executed branch."""
from collections import Counter
from project import declarations, need


def old_exclusion(pe):
    if not pe:
        return None
    shape = pe['shape']
    if shape in ('System.Version','String','Guid','System.Guid','Barotrauma.Identifier',
                 'Barotrauma.LocalizedString','System.TimeSpan','System.DateTime','System.Decimal',
                 'Int32','Boolean','Single','Double','String[]','Int32[]','Byte[]'):
        return 'leaf'
    if shape.startswith('Microsoft.Xna.Framework.') and pe['valueType']:
        return 'XNA-value'
    if shape.startswith(('System.Xml.','System.IO.','System.Text.Json.')) or shape=='System.Threading.Thread':
        return 'omitted'
    return None


def fields(src,scratch,retention,images,measured):
    proof=retention['proof']
    anchors={x['id']:x for x in proof['instances']}
    available={}
    for img in measured:
        m=images[img['name']+'.dll']
        need(img['sha']==m['sha'] and img['mvid']==m['mvid'], 'pinned PE')
        for item in img['fields']:
            key=(img['name'],item['owner'],item['field'])
            need(key not in available and item['isStatic'], 'unique static declaration')
            available[key]=item
    names=('group','assembly','owner','field','basis')
    def key(x):
        return tuple(x[n] for n in names)
    bound={}
    for group in retention['trace']['searches']:
        g=group['stats']
        need(g['errors']==0 and g['roots']==len(group['roots']) and
             sorted(g['accepted']+g['rejected'])==list(range(g['roots'])), 'partition')
        for i, r in enumerate(group['roots']):
            a=anchors[r['instance']]
            need(key(r) not in bound and a['live'] and a['name']==r['assembly'], 'image ownership')
            bound[key(r)]=(a,i,i in g['accepted'])
    need('t.GetField(field[(dot+1)..],Flags).GetValue(null)' in src['Entry'] and
         'if(t.TypeInitializer==null)return root.basis=="no-cctor";' in src['Paths'] and
         'Identity.Active(root,t)' in src['Paths'], 'historical check')
    out=[]
    for r in declarations(src):
        k=key(r)
        label=r['owner'].split('Barotrauma.',1)[-1]+'.'+r['field']
        pe=available.get(k[1:4])
        reason=None
        site=None
        active=None
        ident=None
        index=None
        scratch_count=None
        if k not in bound:
            need(r['assembly'] in proof['unbound'],'binding')
            status='unbound'
            reason='no-anchored-instance'
        else:
            a,index,accepted=bound.pop(k)
            ident={n:a[n] for n in ('id','mvid','context','source')}
            active=r['owner'] in a['active']
            status='accepted' if accepted else 'unread'
            if not accepted:
                if r['basis']=='observed' and not active:
                    reason='owner-not-active'
                elif old_exclusion(pe):
                    reason='type-filter/'+old_exclusion(pe)
                else:
                    reason='insufficient-evidence'
            if label in scratch and r['assembly']=='DedicatedServer':
                need(('"'+label+'"') in src['Entry'], 'scratch site')
                site='Entry:323/DropScratch'
                scratch_count=scratch[label]
            elif label=='Character.CharacterList':
                site='Cleanup:28/Counts.characters'
            elif label=='DebugConsole.MessageHandler':
                site='Entry:91/Boot.MessageHandler'
            elif label=='CoroutineManager.Coroutines':
                site='Entry:307/Coroutines'
            elif (r['owner'], r['field']) in [
                 ('Barotrauma.GameMain','world'), ('Barotrauma.UpgradeManager','upgradedSubs'),
                 *(('Barotrauma.Submarine',x) for x in ('MainSubs','bodies','bodyDist')),
                 *(('DDA.EnemyAI.GuardSystem',x) for x in ('guards','session','recording')),
                 *(('DDA.EnemyAI.GuardSenses',x) for x in ('lightRanges','smokeClouds'))]:
                site='Cleanup:14/Field'
            elif r['owner']=='DDA.EnemyAI.PatrolBridge' and r['field'] in (
                    'boat','chooseCalls','observations','positions','recipient','routeCalls','seats','selector'):
                site='Resident:62-64/Tables'
        if status=='unbound':
            prospect='no-instance'
        elif old_exclusion(pe) or label in ('DDA.EnemyAI.PatrolBridge.chooseCalls','DDA.EnemyAI.PatrolBridge.routeCalls'):
            prospect='filtered-or-array-cast-only'
        elif r['basis']=='no-cctor':
            prospect='check-no-cctor'
        elif site:
            prospect='requires-runtime-stamp'
        else:
            prospect='no-exact-read-site'
        out.append(dict(r,status=status,reason=reason,identity=ident,groupIndex=index,
                        active=active,scratchCount=scratch_count,readSite=site,metadata=pe,prospect=prospect))
    need(not bound and len(out)==proof['planned']==196 and sum(x['identity'] is not None for x in out)==proof['bound']==176, 'catalog join')
    counts=dict(Counter(x['status'] for x in out))
    why=dict(Counter(x['reason'] for x in out if x['status']=='unread'))
    missed=[x for x in out if x['scratchCount'] is not None and x['status']=='unread']
    need(counts==dict(unbound=20,accepted=103,unread=73) and why.get('owner-not-active')==62 and
         len(missed)==11 and sum(x['group']=='buffers' for x in missed)==5 and
         all(x['scratchCount']==0 for x in missed), 'historical denominators')
    if measured:
        char=next(x for x in out if x['owner']=='Barotrauma.Character' and x['field']=='CharacterList')
        need(char['metadata'] and char['metadata']['isPublic'] and not char['active'] and
             'Barotrauma.AICharacter' in anchors[char['identity']['id']]['active'], 'base declaration')
        need(all(x['metadata'] and x['metadata']['cctor'] for x in missed), 'scratch declarations')
    return out,dict(counts=counts,rejected=why,sites=dict(Counter(x['prospect'] for x in out)),
                    missingScratch=len(missed),buffersScratch=5,
                    noSiteOfPreviouslyAccepted=sum(x['status']=='accepted' and x['prospect']=='no-exact-read-site' for x in out))
