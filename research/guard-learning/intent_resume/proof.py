"""Embedded as source in the sealed gate verifier. No game code or simulator is imported."""


def pause_check(game, mode, rows, raw, domain, need):
    # Read switch, action and birth lines independently of the intent decisions.
    actions, enters, attempts, next_call = {}, {}, set(), {}
    counters = dict(qualified=0, restored=0)
    for i, entry in enumerate(raw):
        k, d = entry['channel'], entry['data']
        if k == 'actions':
            key = (d['actor'], d['seq'])
            need(key not in actions, 'duplicate end')
            actions[key] = (i, d)
        elif k == 'enter':
            enters[d['seat'], d['call']] = i
            if d['seat'] in next_call:
                next_call[d['seat']].append(i)
            else:
                next_call[d['seat']] = [i]
    for r in rows:
        t, restored = r['pauseAt'], r['restored']
        need(restored is (t is not None and mode == 'resume'), 'wrong pause mode')
        if t is None:
            continue
        seat = r['seat']
        seq = r['rankSeq']
        key = (seat, seq)
        enter = enters[seat, r['call']]
        need(type(t) is int and type(seq) is int and key not in attempts and key in actions,
             'unbound suspension')
        attempts.add(key)
        end, old = actions[key]
        need(0 < end < enter and next(i for i in next_call[seat] if i > end) == enter,
             'stale suspension')
        event = raw[end-1]
        switch = event['data']
        need(event['channel'] == 'switches' and switch['actor'] == seat and switch['seq'] == seq
             and switch['next'] == 'Listen' and switch['safety'] is False
             and switch['frame'] == t == event['frame'] == old['end'] == raw[end]['frame'],
             'wrong switch')
        need(old['outcome'] == 'interrupted' and old['reason'] == 'policy_change'
             and old['issued'] is not None and old['issued'] < t and old['start'] == r['rankFrame']
             and 0 < r['frame'] - t <= 60 and r['frame'] - old['start'] < 360
             and old['openPath'] > 0 and old['unreachable'] == old['roomChanges'] == 0
             and old['origin'] == old['lastRoom'] == r['origin'] != old['target']
             and old['target'] == r['rankGoal'] and old['target'] in old['legal']
             and old['target'] in domain(r['origin']) and r['activeSeq'] == 0
             and not r['eligible'] and not r['applied'], 'invalid prior route')
        if restored:
            need(r['branch'] == 'cache' and r['reason'] == 'interrupted' and not r['ranked']
                 and r['goal'] == r['rankGoal'] and r['options'] == 0, 'restored as new choice')
        else:
            need(r['branch'] == 'no_goal' and r['ranked'], 'changed baseline')
        counters['qualified'] += 1
        counters['restored'] += int(restored)
    return counters
