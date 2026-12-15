"""Opt-in offline variant. No live packet or existing verifier accepts this test ABI."""
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'intent_gate'))
from gate_project import once, project as original_projection

BASE = '5acdd37d67e8cef0a93dd424b826aae6b609784e3b95e454743ce9e3b21c016e'


def protect(gate):
    if sha256(gate.encode()).hexdigest()!=BASE:
        raise ValueError('different gate source')
    # Carry the provenance on this exact rank, scoped to the seat and cleared with the game.
    gate = once(gate, 'dda.patrol.intent.live/1', 'dda.patrol.intent.commitment-fixture/1')
    gate = once(gate, 'patrol-intent-gate/1', 'patrol-intent-commitment-fixture/1')
    gate = once(gate, 'int? Goal,string Binding);','int? Goal,string Binding,bool ByPolicy);')
    gate = once(gate, 'index<0 ? null : legal[index],hash);',
                'index<0 ? null : legal[index],hash,r.Applied);')
    gate = once(gate, 'bool Eligible, Suggested, Applied;', 'bool Eligible, Suggested, Applied, Veto;')
    gate = once(gate, 'r.Applied = r.Suggested && mode == "active";',
                '''r.Veto = r.Suggested && mode == "active" && r.Prior is { ByPolicy: true };
            r.Applied = r.Suggested && mode == "active" && !r.Veto;''')
    gate = once(gate, 'suggested=r.Suggested, applied=r.Applied,',
                'suggested=r.Suggested, protectedRank=r.Prior?.ByPolicy ?? false, veto=r.Veto, applied=r.Applied,')
    return gate


def project(sources):
    projected = original_projection(sources)
    return dict(projected,IntentGate=protect(projected['IntentGate']))
