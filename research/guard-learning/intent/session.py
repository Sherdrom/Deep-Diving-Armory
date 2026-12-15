"""Two-phase policy API. A session belongs to one game and one frozen model."""
from copy import deepcopy
from dataclasses import dataclass
from typing import NamedTuple, Optional

from .model import ZERO, check, forward, sigmoid, validate
from .perception import History, Observation, SEATS

LEGACY = 'legacy'
KEEP = 'keep'
RENEW = 'renew'


class Access(NamedTuple):
    """Provided by the game. Only an ordinary patrol with both actions legal is delegable."""
    can_keep: bool
    can_rank: bool
    interrupted: bool = False


@dataclass(frozen=True)
class Decision:
    obs: Observation
    x: tuple
    hidden: tuple
    scores: tuple

    def probability(self, head):
        return sigmoid(dict(self.scores)[head])


class Session:
    def __init__(self, game, model, *, enabled=None, control=False):
        check(type(game) is str and game.strip() and type(control) is bool, 'game or control')
        validate(model)
        self.game = game
        self._model = deepcopy(model)
        self._control = control
        names = tuple(model['heads'] if enabled is None else enabled)
        check(len(set(names)) == len(names) and set(names) <= set(model['heads']), 'head selection')
        self._heads = tuple(sorted(names))
        self._live = {seat: (History(), ZERO) for seat in SEATS}
        self._pending = {}

    def begin(self, obs):
        check(type(obs) is Observation and obs.game == self.game and obs.seat in self._live
              and obs.seat not in self._pending, 'foreign, retired or pending')
        history, hidden = self._live[obs.seat]
        x = history.enter(obs)
        step = forward(self._model, x, hidden, self._heads)
        ticket = Decision(obs, x, step.hidden, tuple(step.logits.items()))
        self._pending[obs.seat] = ticket
        return ticket

    def _require(self, ticket):
        check(type(ticket) is Decision and self._pending.get(ticket.obs.seat) is ticket, 'stale decision')

    def action(self, ticket, access):
        self._require(ticket)
        check(type(access) is Access and all(type(v) is bool for v in access), 'access')
        if not (self._control and RENEW in self._heads and access.can_keep and access.can_rank
                and not access.interrupted):
            return LEGACY
        # Never extend an expired, cancelled, missing or already reached goal.
        if not ticket.x[2] or ticket.x[3] or not ticket.x[8]:
            return LEGACY
        return RENEW if dict(ticket.scores)[RENEW] >= 0. else KEEP

    def complete(self, ticket, outcome):
        self._require(ticket)
        seat = ticket.obs.seat
        prev, _ = self._live[seat]
        updated = prev.complete(ticket.obs, outcome)
        self._live[seat] = updated, ticket.hidden
        del self._pending[seat]

    def retire(self, seat):
        check(seat in self._live and seat not in self._pending, 'unclosed or retired seat')
        del self._live[seat]

    def end(self):
        check(not self._pending, 'unclosed game')
        self._live.clear()


def dispatch(session: Optional[Session], obs, access, *, original, keep, renew):
    """An opt-in host can call one executor. None bypasses all new code and draws."""
    if session is None:
        return original()
    ticket = session.begin(obs)
    action = session.action(ticket, access)
    outcome = {LEGACY: original, KEEP: keep, RENEW: renew}[action]()
    check(action == LEGACY or (outcome.ranked if action == RENEW else
                               not outcome.ranked and outcome.goal is not None), 'executor mismatch')
    session.complete(ticket, outcome)
    return outcome
