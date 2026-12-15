"""Build the isolated game assembly twice, without a game launch or deployment."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys
from types import FunctionType, SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import project

DUTY_OUT = '60ab0e21da2fa90f6c41fd67f5b8b2b90d4a14f4a4e7e6c9a60d597dd1e31125'


def build(work):
    if work.resolve()!=work or work.parent!=Path('/private/tmp') or work.stat().st_uid!=os.getuid() or work.stat().st_mode&0o077:
        raise ValueError('use a new private mktemp directory under /private/tmp')
    project.model_bytes()
    project.parent.model_bytes()
    image = runpy.run_path(str(HERE.parent/'intent_control/image.py'))
    recipe = image['recipe']
    duty = str(recipe.AI/'GuardDutyController.cs')
    graph = SimpleNamespace(project=project.project,sha=lambda raw:sha256(raw).hexdigest())
    original = FunctionType(image['source'].__code__,dict(image,gate_project=graph))

    def source():
        texts, base, target, delta = original()
        if target[duty]!=project.DUTY:
            raise ValueError('unexpected duty parent')
        return texts,base,{**target,duty:DUTY_OUT},{**delta,duty:DUTY_OUT}

    def stage(tmp):
        inputs=recipe.stage(tmp)
        path=tmp/'source'/duty
        path.write_text(project.project_duty(path.read_text()))
        if sha256(path.read_bytes()).hexdigest()!=DUTY_OUT:
            raise ValueError('unexpected duty projection')
        return inputs

    # Reuse the isolated compile recipe and its exact source-tree, package and path checks.
    fork=SimpleNamespace(**dict(vars(recipe),stage=stage))
    compile_image=FunctionType(image['build'].__code__,dict(image,source=source,recipe=fork))
    for name in ('first-image','live-image'):
        compile_image(work/name)
    for name in ('module.dll','image.json'):
        if (work/'first-image'/name).read_bytes()!=(work/'live-image'/name).read_bytes():
            raise ValueError('non-repeatable build '+name)
    print(json.loads((work/'live-image/image.json').read_bytes())['tree'])


if __name__=='__main__':
    os.umask(0o077)
    build(Path(sys.argv[1]))
