"""Synthetic, stateless G3 contract examples. No engine, grant, cursor or model access."""
from hashlib import sha256
import json
import math
from pathlib import Path
import sys


PIN = "90c14dab3f5652e36ab36c926d0fd7967cb146d2227f7dc96699383bb558a86a"
ROOT = Path(__file__).resolve().parent


def example(legal, scores, *, mask=None, keep=None, keepScore=None, signal=None,
            cueUsed=False, tag="a0", seat="h0", nextDraw=1):
    if mask is None:
        mask = [True] * len(legal)
    inputs = dict(legal=legal, scores=scores, mask=mask, keep=keep, keepScore=keepScore,
                  signal=signal, cueUsed=cueUsed, tag=tag, seat=seat, nextDraw=nextDraw)
    clue = signal["goal"] if signal else None
    arms = [] if keep is None else [(None, "keep", keepScore)]
    for i, goal in enumerate(legal):
        if mask[i]:
            arms.append((i, "investigate" if goal == clue else "patrol", scores[i]))
    if not arms and legal:
        return dict(inputs=inputs, reject="nonempty_domain_without_choice")
    if not arms:
        reason = "empty"
    elif len(arms) == 1:
        reason = "forced"
    elif keep is None:
        reason = "open"
    elif (not cueUsed and any(a[1] == "investigate" for a in arms)
          and signal["confirmed"] and not signal["covered"]):
        reason = "cue"
    else:
        reason = "greedy"

    u = draw = None
    if reason in ("open", "cue"):
        draw = nextDraw
        token = f"dda-g3-first/1|{tag}|{seat}|{draw}".encode("ascii")
        u = (int(sha256(token).hexdigest()[:13], 16) + .5) / 2**52
        # Equivalent independent calculation: weight by reciprocal class size.
        groups = [a[1] for a in arms]
        top = max(a[2] for a in arms)
        weights = [math.exp(v-top) / groups.count(g) for _,g,v in arms]
        total = math.fsum(weights)
        probs = [x/total for x in weights]
        selected = next((j for j in range(len(arms))
                         if math.fsum(probs[:j+1]) > u), len(arms)-1)
    elif arms:
        selected = max(range(len(arms)), key=lambda j: arms[j][2])
        probs = [float(j == selected) for j in range(len(arms))]
    else:
        selected, probs = None, []

    p = [0.] * len(legal)
    p_keep = None
    for (i, _, _), mass in zip(arms, probs):
        if i is None:
            p_keep = mass
        else:
            p[i] = mass
    if arms:
        index, choice, _ = arms[selected]
        target = keep if index is None else legal[index]
        chosen = probs[selected]
    else:
        index, choice, target, chosen = -1, "empty", None, None
    g3 = dict(schema="intent-behavior/1", contract=PIN, tag=tag, reason=reason,
              draw=draw, u=u, pKeep=p_keep, p=p, chosenProb=chosen,
              logProb=math.log(chosen) if chosen is not None else None)
    return dict(inputs=inputs, goal=target, index=index, choice=choice, g3=g3)


def examples():
    if sha256((ROOT/"contract.json").read_bytes()).hexdigest() != PIN:
        raise ValueError("contract hash")
    cue = dict(goal=40, confirmed=True, covered=False)
    current = dict(legal=[40, 19, 60, 71], scores=[0., 0., 0., 0.],
                   mask=[True, False, True, True], keep=19, keepScore=0.)
    rows = {
        "empty": example([], []),
        "all_blocked": example([40, 19], [.2, .1], mask=[False, False]),
        "forced_keep": example([19], [.3], keep=19, keepScore=.3, mask=[False]),
        "forced_new": example([19, 40], [10., -2.], mask=[False, True]),
        "open": example([19, 40, 60], [0., 0., 0.]),
        "open_signal": example([19, 40, 60], [0., 0., 0.], signal=cue, seat="h1"),
        "masked": example([40, 19, 60], [30., .7, .1], mask=[False, True, True],
                          signal=cue, tag="a1"),
        "unconfirmed": example(**current, signal=dict(cue, confirmed=False)),
        "covered": example(**current, signal=dict(cue, covered=True)),
        "same_goal": example(**current, signal=dict(cue, goal=19)),
        "cue_keep": example(**current, signal=cue, nextDraw=2),
        "cue_investigate": example(**current, signal=cue),
        "cue_patrol": example(**current, signal=cue, tag="b0", seat="h1"),
        "cue_used": example(**current, signal=cue, cueUsed=True, nextDraw=3),
        "greedy_switch": example([19, 40], [.1, .4], keep=19, keepScore=.1,
                                 mask=[False, True], cueUsed=True, signal=cue),
        "mixed": example([40, 19, 60, 71], [-1.1, .2, .5, -.06], keep=19, keepScore=.2,
                         mask=[True, False, True, True], signal=cue, tag="b1", nextDraw=12),
    }
    return dict(schema="intent-behavior-examples/1", source="synthetic", cases=rows)


if __name__ == "__main__":
    json.dump(examples(), sys.stdout, allow_nan=False, sort_keys=True, separators=(",", ":"))
    print()
