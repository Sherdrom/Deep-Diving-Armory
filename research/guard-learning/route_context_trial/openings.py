"""Portable W107 provenance. Only the two historical job declarations, never their suffixes."""
from head import digest as key, encode as raw, need

ARCHIVE = 'n8-adjudication-20261214-V8P4Knmk.zip'
ORIGIN = '7758a1d96ab3b2c76c438a7a85108303ff2e1d855343757c4eb76036c0709825'
W = (27255, 27262)
DECLARATIONS = (
    'f6bf34297777073ed9e83c9d68bb3eb3ba3dede149f4470bec7c9a8eec1bb76e',
    'cbeea4ee13a2bfd7e4af7d5787d2f430904fd0fd3d60f679ff90cf32b074a05b')
DEPLOYED = (
    '6a0bcbb5495a58b4a2ce4de8f90c6950a6749867190afda13b158ba0fc7d849e',
    '4f630a64abd2b1adb4c2a8c07c029778ef4536b906484ba468e7bd79bada3dd9')


def exact_job(job):
    return job['seed'] in W and key(dict(job, episode=None)) == DEPLOYED[W.index(job['seed'])]


def registered(registry, seeds, engine, template):
    need(raw(seeds) == raw(W) and raw(registry) == raw(dict(schema='ctx-w107/1',
         set='ctxdev-w107', archive=ORIGIN, openings=registry['openings'])) and
         tuple(map(key, registry['openings'])) == DECLARATIONS, 'W107 declarations or order')
    jobs = []
    for j in registry['openings']:
        # Keep the original job's own fixture, kit, inventory profile and sub, including kit 2.
        job = dict(j, episode=template['episode'], build=template['build'], lifeRule=template['lifeRule'])
        need(exact_job(job) and engine[job['start']['sub_path']] == job['sub'], 'W107 deployment')
        jobs.append(job)
    need(raw(jobs[0]) == raw(template), 'W107 first template')
    return jobs
