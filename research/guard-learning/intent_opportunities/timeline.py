"""Replay one signed episode in native write order. No model inputs from post-call data."""
from collections import Counter
from dataclasses import dataclass

from intent_data.extract import PRE, POST
from validation_series.summary import SEATS, decode, require, same, sha, subset, vector

MIN_AGE = 60


def label(outcome, reason):
    return {("completed", "entered"): 0, ("failed", "native_deadline"): 1}.get((outcome, reason))


@dataclass
class Ticket:
    seat: str
    seq: int
    start: int
    origin: int
    goal: int
    legal: object
    execution_line: int
    rank_line: int = 0
    event_line: int = 0
    call: int = 0
    issued: object = None
    issued_line: int = 0
    requests: int = 0
    opportunity: object = None

    def snapshot(self, pre, bank, split, event_line, enter_line):
        # Called at enter, before even looking at the current event's four post fields.
        if (self.opportunity is not None or not self.event_line or self.issued is None
                or pre["frame"]-self.start < MIN_AGE or pre["origin"] <= 0
                or pre["origin"] == self.goal):
            return None
        return dict(**pre, bank=bank, split=split, seq=self.seq, start=self.start,
                    issued=self.issued, goal=self.goal, rankCall=self.call,
                    eventLine=event_line, rankEventLine=self.event_line, enterLine=enter_line,
                    rankLine=self.rank_line, executionLine=self.execution_line,
                    issuedLine=self.issued_line)

    def finish(self, data, frame, runtime_line, side_line):
        subset(data, "closure binding", actor=self.seat, seq=self.seq, start=self.start,
               origin=self.origin, target=self.goal, legal=self.legal, end=frame,
               issued=self.issued, requests=self.requests)
        if self.opportunity is not None:
            outcome, reason = data.get("outcome"), data.get("reason")
            self.opportunity.update(end=frame, outcome=outcome, reason=reason,
                                    label=label(outcome, reason), actionLine=runtime_line,
                                    actionsLine=side_line)


def check_rank(pre, actor, seq, number, wire, rank, opening, geometry):
    """Return the prior selected six-vector, not a score or a recomputed policy choice."""
    legal = rank["legal"]
    require(type(legal) is list and len(legal) <= 64 and
            all(type(x) is int and x > 0 for x in legal) and len(set(legal)) == len(legal),
            "legal IDs")
    subset(rank, "rank binding", episode=pre["game"], seat=pre["seat"], frame=pre["frame"],
           room=pre["origin"], seq=seq, id=actor)
    subset(wire["context"], "wire", game=pre["game"], seat=pre["seat"], frame=pre["frame"],
           origin=pre["origin"], seq=seq, call=number, legal=legal, opening=opening, geometry=geometry)
    packet = wire["packet"]
    subset(packet, "descriptor", version="route-descriptor/1")
    same([x["id"] for x in packet["rows"]], legal, "candidate order")
    values = [x["values"] for x in packet["rows"]]
    require(all(vector(row, 6) and all(0 <= v <= 1 for v in row) for row in values), "six columns")
    subset(rank["pick"], "policy selection", status="external")
    goal = rank["pick"]["actual"]
    require(type(goal) is int and (goal in legal if legal else goal == 0), "illegal goal")
    return legal, goal, list(map(float, values[legal.index(goal)])) if legal else None


def scan(meta, bank, events, runtime, actions, opening, geometry):
    """Read one game. runtime contains (absolute line, row), actions is a shared slot iterator."""
    game, split = meta["game"], meta["split"]
    counts, ranks, seq = Counter(), Counter(), Counter()
    active, opened, latest = {}, {}, {}
    opportunities = []
    pre = seek = candidate = None
    expected, last, index, order = "starts", 0, 0, 0
    for line, row in runtime:
        order += 1
        t, kind, d = row["frame"], row["channel"], row["data"]
        try:
            require(row["episode"] == game and type(row["ordinal"]) is int and row["ordinal"] == order,
                    "game or ordinal")
            require(type(t) is int and last <= t <= 5400, "frame order")
            last = t
            if expected is not None:
                require(kind == expected, "expected "+expected)
            elif kind in ("starts", "route_inputs", "ranks", "callback_return", "seek_return",
                          "senses", "positions"):
                raise ValueError("unexpected "+kind)
            expected = None
            if pre is not None:
                require(t == pre["frame"] and kind in ("actions", "switches", "before",
                        "route_inputs", "ranks", "execution", "return"), "nested call")
            if "episode" in d:
                require(d["episode"] == game, "foreign data")
            seat = d.get("seat")
            if kind == "starts":
                ids = d["ids"]
                require(t == 0 and d["episode"] == game and len(ids) == len(set(ids)) == 2,
                        "actor registration")
            elif kind == "enter":
                require(seat in SEATS and seek is None and type(d["origin"]) is int, "enter")
                counts[seat] += 1
                subset(d, "call", call=counts[seat])
                pre = dict(game=game, seat=seat, frame=t, call=d["call"], origin=d["origin"])
                require(index < len(events), "extra enter")
                event_line = meta["firstLine"] + index
                owner = active.get(seat)
                candidate = owner.snapshot(pre, bank, split, event_line, line) if owner else None
                fresh = wire = selected = goal = legal = None
            elif kind == "before":
                require(pre and pre["seat"] == seat, "before owner")
                # Forced ranking, including expiry between enter and before. Never read previous.
                candidate = None
                expected = "route_inputs"
            elif kind == "route_inputs":
                require(sha(d["wire"].encode()) == d["binding"], "wire digest")
                wire = decode(d["wire"])
                expected = "ranks"
            elif kind == "ranks":
                require(seat == pre["seat"], "rank owner")
                ranks[seat] += 1
                rank_line = line
                legal, goal, selected = check_rank(pre, ids[SEATS.index(seat)], seq[seat]+1,
                                                   ranks[seat], wire, d, opening, geometry)
                latest[seat] = goal
                expected = "execution" if legal else "return"
            elif kind == "execution":
                require(seat in latest and latest[seat] == d["goal"] > 0, "execution target")
                seq[seat] += 1
                subset(d, "execution", seq=seq[seat])
                op = Ticket(seat, seq[seat], t, d["origin"], d["goal"], d["legal"], line)
                if pre is None:
                    require(seek == (seat, t, op.goal) and op.legal is None and seat not in active,
                            "unranked resume")
                else:
                    require(pre["seat"] == seat and legal and goal == op.goal, "rank execution")
                    subset(d, "rank execution", origin=pre["origin"], legal=legal)
                    fresh = op
                    expected = "return"
                active[seat] = opened[seat, op.seq] = op
            elif kind == "return":
                require(pre and seat == pre["seat"], "return owner")
                subset(d, "return", call=pre["call"])
                target = d["target"]
                require(target is None or type(target) is int, "return target type")
                if legal:
                    require(fresh is not None and target == goal and selected is not None, "rank target")
                    fresh.event_line, fresh.call, fresh.rank_line = event_line, pre["call"], rank_line
                elif legal == []:
                    require(target in (None, 0), "empty target")
                else:
                    require(target is None or target == latest.get(seat), "cache target")
                event = dict(pre, ranked=wire is not None, goal=target,
                             options=len(legal) if legal else 0, selected=selected)
                require(tuple(event) == PRE+POST, "event schema")
                same(events[index], event, "reviewed event")
                index += 1
                # Retrospective eligibility only. Do not mutate the earlier snapshot with feedback.
                if (candidate is not None and wire is None and active.get(seat) is owner
                        and target == owner.goal):
                    owner.opportunity = dict(candidate, returnLine=line, actionLine=None,
                                             actionsLine=None, end=None, outcome=None, reason=None, label=None)
                    opportunities.append(owner.opportunity)
                pre = None
            elif kind == "seek_enter":
                require(seek is None and seat in latest and latest[seat] == d["goal"], "seek target")
                subset(d, "seek", active=active[seat].seq if seat in active else 0)
                seek = (seat, t, d["goal"])
                expected = "callback" if seat in active else "execution"
            elif kind in ("callback", "callback_return", "seek_return"):
                require(seat in active and seek == (seat, t, d["goal"]), "callback ownership")
                op = active[seat]
                require(type(d["seq"]) is int and d["seq"] == op.seq and op.goal == d["goal"],
                        "callback binding")
                if kind == "seek_return":
                    if op.issued is None:
                        op.issued, op.issued_line = t, line
                    op.requests += 1
                    seek = None
                else:
                    expected = "callback_return" if kind == "callback" else "seek_return"
            elif kind == "actions":
                actor = d["actor"]
                require(d["episode"] == game and (actor, d["seq"]) in opened, "orphan action")
                op = opened.pop((actor, d["seq"]))
                if active.get(actor) is op:
                    del active[actor]
                else:
                    require(actor in active and active[actor].start == t
                            and d["reason"] in ("retry", "reassigned"), "late closure")
                side_line, action = next(actions, (None, None))
                same(action, d, "actions side table")
                op.finish(d, t, line, side_line)
            elif kind == "closure":
                require(seek is None and index == len(events), "unfinished stream")
                subset(d, "closure", episode=game, end=t, lost=False, fallbacks=0,
                       counts={s: seq[s] for s in SEATS})
                expected = "senses"
            elif kind in ("senses", "positions"):
                require(t == end and d["episode"] == game, "closing identity")
                expected = "positions" if kind == "senses" else "EOF"
            elif kind != "switches":
                raise ValueError("unknown channel")
            if kind == "closure":
                end = t
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise ValueError(f"{game} runtime:{line} {kind}: {exc}") from exc
    require(expected == "EOF", game+" incomplete runtime")
    # A genuinely absent terminal row cannot provide a label. A broken mirror is an error.
    require(all(active.get(op.seat) is op for op in opened.values()), "missing replaced action")
    return opportunities
