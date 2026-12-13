"""Join closed patrol actions to a separate team ledger. Never infer missing actions."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class Feedback:
    target: int
    issued: bool
    outcome: str
    reason: str
    frames: int


@dataclass(frozen=True)
class Observation:
    """The actor sees only this view, before its next selection."""
    origin: int
    legal: tuple[int, ...] | None
    previous: Feedback | None


@dataclass(frozen=True)
class Step:
    actor: str
    seq: int
    start: int
    issued: int | None
    end: int
    obs: Observation
    result: Feedback
    next_obs: Observation | None
    # Next decision boundary, or the last observed episode frame. Includes idle time.
    elapsed: int
    terminated: bool
    truncated: bool


@dataclass(frozen=True)
class Episode:
    episode: str
    layout: str
    actors: tuple[str, ...]
    end: int
    won: bool | None
    truncated: bool
    steps: tuple[Step, ...]

    @property
    def complete(self):
        return not self.truncated and self.won is not None

    @property
    def choices(self):
        return {s.actor for s in self.steps if s.obs.legal and len(s.obs.legal) > 1}


def _uint(n):
    return type(n) is int and n >= 0


def _name(s):
    return isinstance(s, str) and bool(s.strip())


def _check_evidence(row):
    """Native telemetry is an all-or-nothing group. A path reading is not an outcome."""
    fields = ('requests', 'samples', 'roomChanges', 'openPath', 'unreachable', 'lastRoom')
    if not any(k in row for k in fields):
        return
    if not all(_uint(row.get(k)) for k in fields):
        raise ValueError("Incomplete execution evidence")
    issued, result = row['issued'], row['outcome']
    if ((row['requests'] > 0) != (issued is not None)
            or (issued is not None and row['requests'] > row['end']-issued+1)
            or row['openPath'] + row['unreachable'] > row['samples']
            or (issued is None and row['samples'])
            or (result == 'completed') != (row['reason'] == 'entered')
            or (result == 'completed' and row['lastRoom'] != row['target'])
            or (result == 'failed') != (row['reason'] == 'native_deadline')
            or (result == 'failed' and issued is None)
            or (result == 'censored') != (row['reason'] in ('record_lost', 'episode_end'))):
        raise ValueError("Inconsistent execution evidence")


def _trajectory(team, actor, rows):
    previous = None
    decisions = []
    for i, row in enumerate(rows, 1):
        start, sent, end = row['start'], row['issued'], row['end']
        here, goal, legal = row['origin'], row['target'], row['legal']
        outcome, reason = row['outcome'], row['reason']
        if not (_uint(row['seq']) and row['seq'] == i and _uint(start) and _uint(end)
                and (rows[i-2]['end'] if i > 1 else 0) <= start <= end <= team['end']
                and (sent is None or _uint(sent) and start <= sent <= end)):
            raise ValueError(f"Bad sequence or clock at {team['episode']}/{actor}/{i}")
        if not (_uint(here) and _uint(goal) and here and goal and here != goal and (legal is None or
                isinstance(legal, list) and all(_uint(r) and r and r != here for r in legal)
                and len(set(legal)) == len(legal) and goal in legal)):
            raise ValueError("Invalid target or legal choices")
        if (outcome not in ('completed', 'interrupted', 'failed', 'censored')
                or not _name(reason) or outcome == 'completed' and sent is None):
            raise ValueError("Missing or contradictory feedback")
        _check_evidence(row)
        # A replacement decision may itself close the old action. A frame number
        # alone cannot tell whether the previous result was already visible.
        seen = row.get('previousSeq')
        if seen is not None:
            if (not _uint(seen) or seen != i-1 or previous is None
                    or previous.reason in ('retry', 'reassigned')):
                raise ValueError("Feedback was not available at selection")
        else:
            previous = None
        obs = Observation(here, None if legal is None else tuple(legal), previous)
        result = Feedback(goal, sent is not None, outcome, reason, end-start)
        decisions.append((obs, result))
        previous = None if outcome == 'censored' else result

    for i, (obs, result) in enumerate(decisions):
        row = rows[i]
        missing = result.outcome == 'censored'
        last = i + 1 == len(rows)
        boundary = row['end'] if missing else team['end'] if last else rows[i+1]['start']
        terminal = last and not missing and not team['truncated'] and team['won'] is not None
        yield Step(actor, i+1, row['start'], row['issued'], row['end'], obs, result,
                   None if last or missing else decisions[i+1][0], boundary-row['start'],
                   terminal, missing or (last and not terminal))


def assemble(ledger, actions):
    """Input may interleave actors. Per-actor sequence and final counts are mandatory."""
    teams, streams = {}, {}
    for team in ledger:
        key, actors, counts = team['episode'], team['actors'], team['counts']
        if not (_name(key) and key not in teams and _name(team['layout']) and _uint(team['end'])
                and isinstance(actors, list) and actors and all(map(_name, actors))
                and len(set(actors)) == len(actors) and isinstance(counts, dict)
                and set(counts) == set(actors) and all(map(_uint, counts.values()))
                and type(team['truncated']) is bool
                and (team['won'] is None or type(team['won']) is bool)
                and not (team['truncated'] and team['won'] is not None)):
            raise ValueError("Invalid or duplicate team ledger entry")
        teams[key] = team
        for actor in actors:
            streams[key, actor] = []
    for row in actions:
        stream = streams.get((row['episode'], row['actor']))
        if stream is None:
            raise ValueError("Action without a matching team and actor")
        stream.append(row)
    episodes = []
    for key, team in teams.items():
        steps = []
        for actor in team['actors']:
            rows = streams[key, actor]
            if len(rows) != team['counts'][actor]:
                raise ValueError(f"Unclosed or missing action at {key}/{actor}")
            steps.extend(_trajectory(team, actor, rows))
        steps.sort(key=lambda s: (s.start, s.actor, s.seq))
        episodes.append(Episode(key, team['layout'], tuple(team['actors']), team['end'],
                                team['won'], team['truncated'], tuple(steps)))
    return episodes


def summarize(episodes):
    steps = [s for ep in episodes for s in ep.steps]
    # This checks observability only. It does not establish exploration or causal effects.
    choices = [ep for ep in episodes if ep.complete and len(ep.choices) >= 2]
    joint = [ep for ep in choices if all(s.obs.legal and not s.truncated for s in ep.steps)]
    return dict(episodes=len(episodes), layouts=len({ep.layout for ep in episodes}),
                endpoints=sum(ep.complete for ep in episodes),
                wins=sum(ep.won is True for ep in episodes),
                actions=len(steps), issued=sum(s.result.issued for s in steps),
                unknown_mask=sum(s.obs.legal is None for s in steps),
                outcomes=Counter(s.result.outcome for s in steps),
                reasons=Counter(s.result.outcome + '/' + s.result.reason for s in steps),
                next_decisions=sum(s.next_obs is not None for s in steps),
                feedback_visible=sum(s.obs.previous is not None for s in steps),
                joint_choices=len(choices),
                joint_episodes=len(joint), joint_layouts=len({ep.layout for ep in joint}))


def read_rows(path):
    with path.open(encoding='utf-8-sig') as source:
        for line in source:
            yield json.loads(line)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('ledger', type=Path)
    parser.add_argument('actions', type=Path)
    args = parser.parse_args()
    batch = assemble(read_rows(args.ledger), read_rows(args.actions))
    print(json.dumps(summarize(batch), sort_keys=True, ensure_ascii=False))
