"""Per-role observation boundary. Only enter() output is available to the encoder."""
from dataclasses import dataclass, replace
from typing import NamedTuple, Optional

from .model import ZERO, check, finite

COLUMNS = ('has_previous', 'changed_room', 'has_goal', 'reached_goal', 'since_enter',
           'time_in_room', 'since_rank', 'cache_streak', 'has_selection', 'candidate_count',
           'own_age', 'reported_age', 'claimed_age', 'inverse_hops', 'nearby_age', 'degree')
SEATS = ('h0', 'h1')


class Observation(NamedTuple):
    game: str
    seat: str
    frame: int
    call: int
    origin: int


class Outcome(NamedTuple):
    ranked: bool
    goal: Optional[int]
    options: int
    selected: Optional[tuple]


@dataclass(frozen=True)
class History:
    frame: int = 0
    call: int = 0
    room: Optional[int] = None
    room_since: int = 0
    goal: Optional[int] = None
    rank_frame: Optional[int] = None
    streak: int = 0
    count: int = 0
    selection: Optional[tuple] = None

    def enter(self, obs):
        check(type(obs) is Observation and type(obs.frame) is int and self.frame <= obs.frame < 2**31
              and type(obs.call) is int and obs.call == self.call + 1 and obs.call < 2**31
              and type(obs.origin) is int and 0 <= obs.origin < 2**31 and obs.seat in SEATS
              and type(obs.game) is str and obs.game.strip(), 'enter identity, order or type')
        if not self.call:
            return ZERO
        moved = obs.origin != self.room
        return (1., float(moved), float(self.goal is not None), float(obs.origin == self.goal),
                min(obs.frame - self.frame, 360) / 360.,
                0. if moved else min(obs.frame - self.room_since, 360) / 360.,
                0. if self.rank_frame is None else min(obs.frame - self.rank_frame, 360) / 360.,
                min(self.streak, 32) / 32., float(self.selection is not None), self.count / 64.,
                *(self.selection or (0.,) * 6))

    def complete(self, obs, result):
        check(type(result) is Outcome, 'outcome')
        ranked, goal, count, chosen = result
        check(type(ranked) is bool and (goal is None or (type(goal) is int and 0 <= goal < 2**31))
              and type(count) is int and 0 <= count <= 64, 'return type or count')
        since = self.room_since if obs.origin == self.room else obs.frame
        state = replace(self, room=obs.origin, room_since=since, goal=goal,
                        frame=obs.frame, call=obs.call)
        if not ranked:
            check(count == 0 and chosen is None and (goal is None or goal == self.goal),
                  'cache without matching target')
            return replace(state, streak=self.streak + 1)
        if count:
            check(goal is not None and goal > 0 and type(chosen) in (list, tuple) and len(chosen) == 6
                  and all(finite(v) and 0. <= v <= 1. for v in chosen), 'selection')
        else:
            check(goal in (None, 0) and chosen is None, 'empty rank')
        return replace(state, rank_frame=obs.frame, streak=0, count=count,
                       selection=tuple(chosen) if count else None)
