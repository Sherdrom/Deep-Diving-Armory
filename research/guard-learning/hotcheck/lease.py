"""One official two-pair window. Only the scheduler host can claim or update."""
import os
from pathlib import Path
import time

from controller import digest, encode, read, require, save

ARCH = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
TMP = Path('/private/tmp')


def key(data):
    return digest(encode(data))


def reservation(auth, window, release):
    i = window['n']
    require(i in (0, 1) and len(set(window['games'])) == 2, 'invalid ordinal or slots')
    name = 'p%d-27255-pair-01' % (auth['firstBatch'] + i)
    return dict(schema='resident-pair/1', authorization=auth, batch=name, release=release,
                games=window['games'], state=window['state'], step=window['step'],
                cursor=window['start'], model=window['model'])


def markers(r):
    return ['dda-striped-parent-'+key(r['state']), 'dda-striped-batch-'+key(r['batch']),
            *('dda-striped-slot-'+key(g) for g in r['games']),
            'dda-pair-spent-'+key(r), 'dda-pair-update-'+r['state']]


class Lease:
    def __init__(self, request):
        self.auth = a = request['authorization']
        self.release = key(request)
        self.run = ARCH/'scheduler'/a['plan']
        p = read(self.run/'plan.json', a['plan'])
        n = a['wave']
        require(p['schema'] == 'bounded-resident/1' and 1 <= n <= p['batches']
                and p['pairsPerWindow'] == 2 and a['firstBatch'] == p['firstBatch']+2*(n-1)
                and request['groups'] == [['a','b']] and request['officialUpdates'] == request['cap']
                and request['cap'] == min(2,p['pairBatches']-2*(n-1))
                and request['privateUpdates'] == 0, 'wrong lease')
        self.identity = read(self.run.parent/'in-flight.json')
        self.folder = self.run/('batch-%05d' % n)
        w = read(self.folder/'window.json', self.identity['window'])
        require(self.identity['run'] == a['plan'] and self.identity['index'] == n
                and w['authorization'] == a and w['state'] == request['parent'] == request['fork']
                and read(self.folder/'release.json') == dict(request=self.release), 'stale release')
        self.claim = None
        self.check()

    def check(self):
        a = self.auth
        g = ARCH/'scheduler-approvals'
        grant = read(g/(a['plan']+'.json'), a['grant'])
        state = read(self.run/'state.json')
        require(not g.is_symlink() and not os.path.lexists(g/(a['plan']+'.revoked'))
                and grant == dict(schema='bounded-pair-approval/1', plan=a['plan'],
                                  expires=grant['expires'], scope='collect-and-update-only')
                and state['phase'] == 'RUNNING' and state['pending']['identity'] == self.identity
                and state['grant'] == a['grant'] and time.time() < min(state['deadline'], grant['expires'])
                and read(self.run.parent/'in-flight.json') == self.identity, 'revoked or expired lease')

    def reserve(self, w, job):
        self.check()
        r = reservation(self.auth, w, self.release)
        names = markers(r)
        folder = ARCH/'scheduler-claims'
        folder.mkdir(mode=0o700, exist_ok=True)
        require(not folder.is_symlink() and not any(os.path.lexists(TMP/n) for n in names),
                'prior claim')
        save(folder/(r['state']+'.json'), r)
        for name in names[:-1]:
            save(TMP/name, r)
        save(job/'reservation.json', r)
        self.claim = r

    def consume(self, w, job, inputs):
        self.check()
        r = reservation(self.auth, w, self.release)
        require(self.claim == r == read(job/'reservation.json'), 'different consumption')
        result = dict(reservation=key(r), inputs=inputs)
        save(TMP/markers(r)[-1], result)
        save(job/'consumption.json', result)
        self.claim = None
