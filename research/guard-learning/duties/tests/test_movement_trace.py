from unittest import TestCase

from patrol.movement_trace import arbitration, dispatch_evidence


def row(kind, data=None):
    return (1, kind, data)


def write(op='Reset', site='GuardObstacleFire', before=0, after=0):
    return row('steer', dict(op=op, site=site, before=[before,0], after=[after,0]))


def tick(*events, allow=False, runs=False, patrol=True):
    zero = [0,0]
    setter = dict(before=zero, value=zero, after=zero, site='HumanAIController.Update')
    return [row('ai',zero), row('objective','idle'), row('task',dict(ownPatrol=patrol)),
            *events, row('allow',allow), row('original',runs), row('apply',zero),
            row('input',setter), row('applied'), row('input',setter), row('aiEnd',zero),
            row('world',dict(input=zero,position=[2,3,4,5,1]))]


class MovementTrace(TestCase):
    def test_pause_keeps_true_permission_and_has_no_steering_call(self):
        p = dict(reference=True, occupied=False, before=7, opportunity=True, pause=True)
        d = row('dispatch', dict(after=7, calls=0, step='Paused'))
        self.assertEqual(dispatch_evidence(tick(row('permit',p),d)), 'paused')
        for changes in [dict(opportunity=False), dict(reference=False,occupied=True),dict(pause=False)]:
            with self.assertRaises(ValueError):
                dispatch_evidence(tick(row('permit',dict(p,**changes)),d))
        for invalid in [row('seek',True),write('SteeringSeek'),write()]:
            with self.assertRaises(ValueError):
                dispatch_evidence(tick(row('permit',p),invalid,d))

    def test_permission_is_independent_of_final_input(self):
        permit = row('permit', dict(reference=True, occupied=False, before=7))
        sent = row('dispatch', dict(after=7, calls=1))
        granted = [permit, row('seek',True), write('SteeringSeek','indoor'), row('seekEnd'), sent]
        self.assertEqual(dispatch_evidence(tick(*granted)), 'zero')
        self.assertEqual(dispatch_evidence(tick(*granted)[:-1]), 'unobserved')
        self.assertIsNone(dispatch_evidence([]))
        held = [row('permit',dict(reference=False, occupied=True, before=7)),
                row('dispatch',dict(after=7, calls=0))]
        self.assertEqual(dispatch_evidence(tick(*held)), 'withheld')
        for bad in ([permit, sent], [*granted, sent], [sent, permit],
                    [held[0],row('seek',True),held[1]], [*granted[:-1],row('dispatch',dict(after=8,calls=1))],
                    [*granted[:-1],(2,'dispatch',sent[2])]):
            with self.assertRaises(ValueError):
                dispatch_evidence(tick(*bad))

    def test_wait_then_release_same_frame_without_peer_inference(self):
        wait = tick(write(),row('auxReset'),row('early','route'))
        self.assertEqual(arbitration(wait)['owner'],'route')
        seek = tick(row('seek',True),write('SteeringSeek','indoor'),row('seekEnd'))
        self.assertEqual(arbitration(seek)['owner'],'patrol')
        self.assertFalse(arbitration(seek)['handoff'])
        self.assertEqual(arbitration(tick(row('close',1),patrol=False))['owner'],'unknown')
        self.assertEqual(arbitration(tick())['owner'],'unknown')

    def test_repeated_source_vs_proven_overwrite(self):
        events = tick(row('seek',True),write('SteeringSeek','indoor'),write('SteeringManual'),
                      row('seekEnd'))
        a = arbitration(events)
        self.assertEqual(a['sources'],['patrol','patrol'])
        self.assertFalse(a['overwritten'])
        events.insert(7,write(site='GuardController',before=1))
        b = arbitration(events)
        self.assertTrue(b['overwritten'])
        self.assertEqual(b['owner'],'unknown')

    def test_handoff_requires_original_and_actual_call(self):
        allow = tick(allow=True, runs=False)
        self.assertFalse(arbitration(allow)['handoff'])
        native = tick(allow=True, runs=True)
        self.assertTrue(arbitration(native)['handoff'])
        self.assertEqual(arbitration(native)['owner'],'unknown')
        native.insert(4,write(site='native'))
        self.assertEqual(arbitration(native)['owner'],'native')

    def test_missing_or_discontinuous_is_unknown(self):
        frame = tick(row('seek',True),row('seekEnd'))
        for bad in ([],frame[:-1],frame[:3],frame+[row('skipped')],
                    [e for e in frame if e[1]!='input'],
                    frame[:-1]+[row('world',dict(input=[1,0],position=[]))]):
            self.assertEqual(arbitration(bad)['owner'],'unknown')
            self.assertFalse(arbitration(bad)['chain'])
