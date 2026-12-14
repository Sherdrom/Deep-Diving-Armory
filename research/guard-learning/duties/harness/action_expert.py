"""Offline checkpoint advice on factual patrol decisions. No dispatch or learning labels."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import defaultdict
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from harness.action_replay import Replay
from harness.action_rollout import Observation, assemble, read_rows
from harness.patrol_env import topology


@dataclass(frozen=True)
class Advice:
    reason: str
    target: int | None = None
    distance: int | None = None
    # All legal direct neighbours and their remaining static distances.
    costs: tuple[tuple[int, int], ...] = ()


def advise(obs: Observation, paths, *, ranked: bool | None, dispatch: bool | None = None):
    """Compare legal first hops, never issue a move. An unknown dispatch stays unknown."""
    if ranked is not True:
        return Advice('rank_denied' if ranked is False else 'rank_unknown')
    if dispatch is not None and type(dispatch) is not bool:
        return Advice('invalid_dispatch')
    if dispatch is False:
        return Advice('dispatch_denied')
    here, legal, prior = obs.origin, obs.legal, obs.previous
    if legal is None:
        return Advice('missing_candidates')
    if (any(type(i) is not int or i <= 0 for i in (here, *legal))
            or here in legal or len(set(legal)) != len(legal)):
        return Advice('invalid_candidates')
    if len(legal) < 2:
        return Advice('no_alternative')
    if prior is None:
        return Advice('no_visible_receipt')
    if prior.issued is not True or (prior.outcome, prior.reason) != ('failed', 'native_deadline'):
        return Advice('not_issued_deadline')
    goal = prior.target
    if type(goal) is not int or goal <= 0:
        return Advice('invalid_receipt')
    if here == goal:
        return Advice('already_there')
    if goal not in legal:
        return Advice('stale_goal')
    if here not in paths or any(i not in paths for i in legal):
        return Advice('unknown_room')
    routes = paths[here]
    if not routes.get(goal):
        return Advice('no_static_path')
    distance = len(routes[goal])
    if distance == 1:
        return Advice('already_adjacent', distance=distance)
    # Check *every* direct neighbour, not just the first route retained by BFS.
    neighbours = sorted(i for i in legal if len(routes.get(i, ())) == 1)
    if any(not paths[i].get(goal) for i in neighbours):
        return Advice('incomplete_graph', distance=distance)
    costs = tuple((i, len(paths[i][goal])) for i in neighbours)
    best = min((cost for _, cost in costs), default=distance)
    winners = [i for i, cost in costs if cost == best and cost < distance]
    if len(winners) != 1:
        return Advice('tie' if winners else 'no_progress', None, distance, costs)
    return Advice('unique_checkpoint', winners[0], distance, costs)


def evidence(episode, ranks, paths):
    """Join the independent rank witness. Replay only facts, never feed advice back."""
    index = {}
    for r in ranks:
        key = r['seat'], r['seq']
        if r['episode'] != episode.episode or key in index:
            raise ValueError('Wrong episode or duplicate rank')
        index[key] = r
    replay = Replay(episode)
    seen = set()
    while not replay.done:
        seats, _ = replay.step()
        for actor, events in seats.items():
            for event in events:
                if event.kind != 'decide':
                    continue
                seq, obs = event.seq, event.view.obs
                seen.add(actor)
                previous = seq - 1 if obs.previous is not None else None
                rank = index.pop((actor, seq), None)
                if rank is not None and (
                    rank['frame'], rank['room'], rank['legal'], rank['previousSeq']
                ) != (replay.frame, obs.origin, list(obs.legal) if obs.legal is not None else None, previous):
                    raise ValueError('Rank and visible prefix disagree')
                ranked = True if rank is not None else None
                # This schema witnesses selection only. Neither later issue nor silence
                # can establish whether movement would have been permitted at selection.
                advice = advise(obs, paths, ranked=ranked)
                actual = event.target
                yield dict(episode=episode.episode, actor=actor, seq=seq, frame=replay.frame,
                           source='ranks+actions' if ranked else 'actions_only', prefix=asdict(obs),
                           previousSeq=previous, ranked=ranked, dispatch=None,
                           status='abstain' if advice.target is None else 'shadow_only',
                           advice=asdict(advice), trainable=False, supervision='unknown',
                           comparison=dict(actual=actual, different=None if advice.target is None
                                           else advice.target != actual))
    if index:
        raise ValueError('Rank without corresponding action')
    for actor in episode.actors:
        if actor not in seen:
            yield dict(episode=episode.episode, actor=actor, seq=None, source='ledger',
                       reason='no_decision', trainable=False, supervision='unknown')


def scan(directory):
    """Read an extracted action archive with map:spawn:spawn layout keys."""
    episodes = assemble(read_rows(directory / 'episodes.jsonl'), read_rows(directory / 'actions.jsonl'))
    ranks = defaultdict(list)
    for row in read_rows(directory / 'ranks.jsonl'):
        ranks[row['episode']].append(row)
    graphs = {}
    for ep in episodes:
        name = ep.layout.partition(':')[0]
        if not name or Path(name).name != name:
            raise ValueError('Invalid public map name')
        if name not in graphs:
            graphs[name] = topology(name)
        yield from evidence(ep, ranks.pop(ep.episode, []), graphs[name])
    if ranks:
        raise ValueError('Rank without corresponding episode')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    for record in list(scan(parser.parse_args().directory)):
        print(json.dumps(record, ensure_ascii=False, sort_keys=True, allow_nan=False))
