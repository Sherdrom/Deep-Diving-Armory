"""Exact two-agent policy-gradient check on a synthetic fork, never on game logs."""
from collections import Counter
from itertools import product
from math import exp, isclose

from harness.action_rollout import assemble


def fixture():
    """Enumerate the environment, including both orders and the independent priority flip.

    Each seat tries one of two rooms. The first arrival occupies it. The other
    seat gets an explicit rejection there, or can be preempted on the free route.
    Only that seat gets one retry. This rule deliberately makes feedback useful.
    """
    rooms = [20, 30]
    actors = ["a", "b"]
    ledger, actions = [], []
    for first, priority, left, right in product(range(2), range(2), rooms, rooms):
        goals = (left, right)
        other = 1-first
        conflict = left == right
        for retry in rooms if conflict or priority else [None]:
            key = str(len(ledger))
            counts = dict.fromkeys(actors, 1)

            def move(seat, target, end, outcome, reason, seq=1):
                actions.append(dict(episode=key, actor=actors[seat], seq=seq,
                                    previousSeq=1 if seq == 2 else None,
                                    start=0 if seq == 1 else 4, issued=1 if seq == 1 else 5,
                                    end=end, origin=10, legal=rooms, target=target,
                                    outcome=outcome, reason=reason))

            move(first, goals[first], 2, 'completed', 'entered')
            if retry is None:
                move(other, goals[other], 3, 'completed', 'entered')
            else:
                if conflict:
                    move(other, goals[other], 3, 'failed', 'occupied')
                else:
                    move(other, goals[other], 3, 'interrupted', 'priority')
                if retry == goals[first]:
                    move(other, retry, 6, 'failed', 'occupied', 2)
                else:
                    move(other, retry, 6, 'completed', 'entered', 2)
                counts[actors[other]] += 1
            destination = goals[other] if retry is None else retry
            ledger.append(dict(episode=key, layout='synthetic', actors=actors, counts=counts,
                               end=6, won=destination != goals[first], truncated=False))
    return assemble(ledger, actions)


def policy(obs, weights, feedback):
    # On a retry both policies know their own previous target. Only one knows why it ended.
    if obs.previous is None:
        key, positive = 'initial', obs.legal[0]
    else:
        key = obs.previous.outcome if feedback else 'retry'
        positive, = (room for room in obs.legal if room != obs.previous.target)
    return key, positive, 1 / (1 + exp(-weights[key]))


def objective(episodes, weights, feedback):
    """Sum trajectory probabilities and score-function gradients, one return per team."""
    mass = value = 0.0
    gradient = Counter()
    for ep in episodes:
        probability = 0.25  # Two equiprobable orders times two equiprobable priority states.
        score = Counter()
        for step in ep.steps:
            key, positive, p = policy(step.obs, weights, feedback)
            chosen = step.result.target == positive
            probability *= p if chosen else 1-p
            score[key] += int(chosen)-p
        mass += probability
        if ep.won:
            value += probability
            for key, derivative in score.items():
                gradient[key] += probability * derivative
    if not isclose(mass, 1.0):
        raise ValueError("Missing or duplicate probability mass")
    return value, gradient


def train(feedback, iterations=100):
    env, weights = fixture(), Counter()
    for _ in range(iterations):
        _, gradient = objective(env, weights, feedback)
        weights.update(gradient)
    return objective(env, weights, feedback)[0]


if __name__ == '__main__':
    print("Synthetic fork only. Exact expected team return.")
    print("initial", train(False, 0), "blind", train(False), "feedback", train(True))
