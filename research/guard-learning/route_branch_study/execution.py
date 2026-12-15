"""Export the native rate-bearing receipt from the original unmodified update evidence."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import study
from decisions import D, encode, fields, key, need, read, same
from window import review


def load(archive, folder, grant):
    verified, models = study.verify(archive,folder,grant)
    original = read(folder/'receipt.json',verified['receipt'])
    auth = read(folder/'approval.json',grant)
    request = read(folder/'request.json',auth['request'])
    estimate = read(folder/'estimate.json',request['estimate'])
    fields(request, 'fixed step', rate=D['extension']['rate'],momentum=D['extension']['momentum'])
    fields(estimate, 'actual step', rate=request['rate'],momentum=request['momentum'],
           denominator=4,initial=original['initial'],status='UPDATE')
    rate = estimate['rate']
    for snap in models.values():
        same(snap['theta'][64:], [rate*v for v in snap['velocity'][64:]], 'first-step readout')
    need('rate' not in original, 'wrong source dialect')
    return dict(original,rate=rate),models,verified['receipt']


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive',type=Path)
    p.add_argument('folder',type=Path)
    p.add_argument('grant')
    p.add_argument('execution',type=Path)
    sub = p.add_subparsers(dest='op', required=True)
    sub.add_parser('export')
    check = sub.add_parser('review')
    check.add_argument('archive2',type=Path)
    check.add_argument('anchors',type=Path)
    check.add_argument('pin')
    check.add_argument('out',type=Path)
    a = p.parse_args()
    record, models, original = load(a.archive,a.folder,a.grant)
    result = dict(original=original,execution=key(record),rate=record['rate'],updates=0)
    if a.op=='export':
        study.save(a.execution,record)
    else:
        same(read(a.execution,key(record)),record,'wrong execution receipt')
        _,_,proof = review(a.archive2,'check',read(a.anchors,a.pin),record,models)
        study.save(a.out,proof)
        result.update(audit=key(proof),status='CHECK_RECONSTRUCTED')
    sys.stdout.buffer.write(encode(result))


if __name__=='__main__':
    main()
