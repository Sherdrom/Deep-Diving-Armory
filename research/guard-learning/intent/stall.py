"""Offline-only early review suggestion, separate from the legacy-ranking imitation head."""
from dataclasses import dataclass
from typing import NamedTuple

from .model import check, sigmoid
from .optimize import Sample
from .session import LEGACY, RENEW, Access

HEAD = 'stall'
THRESHOLD = .8


class Window(NamedTuple):
    seat: str
    call: int
    index: int
    status: str
    label: object


@dataclass
class Watch:
    """One instance per seat and episode. It sees no outcome, future call or deadline flag."""
    game: str
    seat: str
    number: int = 0
    spent: bool = False

    def enter(self, obs, x):
        check((obs.game, obs.seat, obs.call) == (self.game, self.seat, self.number + 1), 'watch order')
        self.number += 1
        if x[7] == 0.:  # immediately after a new ranking, or first call
            self.spent = False
        if (self.spent or not x[2] or x[3] or not x[8] or not 0. < x[4] <= 30/360 or
                x[5] < 120/360 or not 120/360 <= x[6] < 240/360):
            return False
        self.spent = True
        return True

    def consider(self, ticket, access, *, experiment=False):
        """Consume every enter, even during interruptions. No access means no change."""
        window = self.enter(ticket.obs, ticket.x)
        check(type(access) is Access and all(type(v) is bool for v in access)
              and type(experiment) is bool, 'watch permissions')
        score = dict(ticket.scores).get(HEAD)
        if (experiment and window and access.can_keep and access.can_rank and
                not access.interrupted and score is not None and sigmoid(score) >= THRESHOLD):
            return RENEW
        return LEGACY


def target(calls, index):
    """Only a complete interval can produce a label, even after an observed change."""
    obs, result = calls[index]
    if result.ranked or result.goal is None or result.goal != calls[index-1][1].goal:
        return 'not_kept', None
    last = obs.frame
    stationary = True
    for j in range(index+1, len(calls)):
        nxt = calls[j][0]
        if nxt.frame - last > 30:
            return 'gap', None
        stationary &= nxt.origin == obs.origin
        if nxt.frame - obs.frame >= 120:
            return 'observed', int(stationary)
        last = nxt.frame
    return 'tail', None


def windows(game):
    """Return one supervised sequence per role and ordered references for the report."""
    watch = {seat: Watch(game.key, seat) for seat in game.sequences}
    eligible = []
    for i, (obs, _) in enumerate(game.calls):
        x = game.sequences[obs.seat][obs.call-1].x
        if watch[obs.seat].enter(obs, x):
            eligible.append((obs, i))
    seats = {s: [pair for pair in game.calls if pair[0].seat == s] for s in watch}
    labelled = {s: [Sample(sample.x, {}) for sample in seq] for s,seq in game.sequences.items()}
    index = []
    for obs, i in eligible:
        status, y = target(seats[obs.seat], obs.call-1)
        if y is not None:
            labelled[obs.seat][obs.call-1].labels[HEAD] = y
        index.append(Window(obs.seat, obs.call, i, status, y))
    return list(labelled.values()), index
