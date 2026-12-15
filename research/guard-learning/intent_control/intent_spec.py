"""Portable intent scope. The only allowed module change is the exact gate build."""
import branch_spec as frozen
import openings
from head import need, encode as raw

BASELINE = '0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
LIVE = '956a32a9d2efe200ba7038ba28f1fc6f7fcfc74d8d400d48e5c5f55406e027c0'
IMAGE = 'e404efb859b7e92bc8b81b51be934e1a5b575bf03b5272e8508446189e9b5c73'
DDA = 'LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
POLICY = '9372d4033351a26eefe71ac5321f67d4c0d6ffabf4a20c443b956750a45d3c3f'
FIT = 'ffc20e95d7fc41144b75d4430b79dad972ed26b7ccadb2f14b344a2b8cd38304'
PROTOCOL = '37ebd18bda349dcc8c9986ae11cd73e471befdbc7d74b808a25eeb4c09341a04'
RELEASE = '4c1dd1c96eb3bd62e084952afad04ed875ca287d7916eb30573429e20f04fbe9'
INTEGRATION = '8ce5f303276434bf66ed72821247394a9f300220ad509c2b5991221583f3c735'
ROOTS = '6b4b09a71f3ff6d0c1ab8a0e95d556914cece550b14a038b7f4fdbf945f00ba2'
MODULE = 'c886cc18-0e94-4a45-9f0b-2ab380ca65a7'
TAG = 'patrol-intent'
PREFIX = 'ict'


def check_image(b, original=False):
    """Only accept the exact DDA assembly. Consumer and producer enforce the same invariant."""
    expected = dict(name='Deep-Diving-ArmoryServer', version='0.5.197.0', sha=BASELINE if original else LIVE,
                    mvid='9dea8929-1da1-4092-a88e-a6181eb81eac' if original else MODULE)
    need(b['metadata'][DDA] == expected, 'DDA metadata does not match the pinned assembly')


def check_roots(build, entries):
    from head import digest
    check_image(build)
    images = {row['name']:row for row in build['metadata'].values()}
    need(len(entries)==53 and all(row['image']==images[row['root']['assembly']] for row in entries),
         'clearance image does not match the actual release')
    need(digest(entries)==ROOTS, 'changed root or field token')


def terms(active, extension):
    need(active in ('a','b'), 'active lane')
    base = frozen.terms('fit', extension)
    return dict(base, window='intent', domain=TAG+'/1/', controller=POLICY, fit=FIT,
                protocol=PROTOCOL, release=RELEASE, active=active, build=LIVE, mvid=MODULE,
                image=IMAGE, age=60, perRank=1, integration=INTEGRATION, roots=ROOTS)


def validate(e, collector):
    need(e['collector'] == collector, 'intent code identity')
    frozen.same(e['lanes'], {k:dict(role='L',published=frozen.PUBLICATION) for k in 'ab'},
                'different lower controllers')
    frozen.same(e['study'], terms(e['study']['active'],e['extension']), 'intent binding')


def registered(registry, seeds, engine, template):
    # Always reconstruct and validate the original declarations before substituting one build.
    old = openings.registered(registry, seeds, engine, template)
    need(engine[DDA] == LIVE and template['build'] == BASELINE, 'deployed controller image')
    return [dict(job, build=LIVE) for job in old]


def exact_job(job):
    return job['build'] == LIVE and openings.exact_job(dict(job, build=BASELINE))


def image(engine):
    need(engine[DDA] == BASELINE, 'not the published template')
    return {**engine, DDA:LIVE}


def packet(e, lane, pkt):
    return frozen.packet(e, lane, pkt)


def attach_side(p, j, pkt, load):
    return frozen.attach_side(p, j, pkt, load)


def forward(pkt, i, rows, mask):
    return frozen.forward(pkt, i, rows, mask)
