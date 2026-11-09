"""Check local discovery bindings and exercise all narrated flavor routes.

Release harness: projects must be disposable copies below --out. No environment
identity is changed, and this tool never installs a package or calls a model.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_entries(config):
    skill = Path(config['entries']['skill'])
    workflow = Path(config['entries']['workflow'])
    assert config['public_skill'] in skill.read_text(), 'local explain entry must route to the configured public skill'
    script = workflow.read_text()
    local = skill.with_name('local-config.json')
    bindings = json.loads(local.read_text())
    assert bindings['workflow_url'] == config['workflow_url'] and json.dumps(str(local)) in script, 'local Workflow entry must load the configured public workflow binding'
    assert 'await run(' in script and 'import(config.workflow_url)' in script, 'local Workflow entry must call the configured public workflow'
    assert 'Mechanical Collector:' not in script and 'One Director correction round' not in script, 'pipeline stages must be public'
    return {str(path): digest(path) for path in (skill,workflow,local)}


def route_commands(case):
    route = (case['flavor'],case['form'],case.get('mode'))
    project = str(Path(case['project']).resolve())
    if route == ('material','page',None):
        return [['build',project],['check',project,'--json']]
    if route == ('material','deck',None):
        return [['deck','check',project,'--profile','intermediate','--json']]
    if route in (('code-review','deck','by-commit'),('code-review','deck','whole-pr')):
        review = json.loads((Path(project)/'review.json').read_text())
        assert review.get('mode','by-commit') == case['mode'], 'review mode must match the explicit route'
        return [['review','build',project],['review','check',project]]
    if route == ('report-video','video',None):
        return [['report-video','ready',project,'--status-json']]
    raise ValueError('unsupported flavor/form/mode route')


def verify(config, public, installed, output):
    before = check_entries(config)
    expected = {('material','page',None),('material','deck',None),
                ('code-review','deck','by-commit'),('code-review','deck','whole-pr'),
                ('report-video','video',None)}
    cases = config['cases']
    assert len(cases) == 5 and {(c['flavor'],c['form'],c.get('mode')) for c in cases} == expected, 'supply each of the five positive narrated routes once'
    for case in cases:
        assert Path(case['project']).resolve().is_relative_to(output), 'project must be a disposable copy below --out'
    command = [config['installed_explainer']] if installed else ['uv','run','--frozen','--project',str(public),'explainer']
    rows = []
    output.mkdir(parents=True,exist_ok=True)
    for index,case in enumerate(cases):
        for number,arguments in enumerate(route_commands(case)):
            result = subprocess.run(command+arguments,text=True,capture_output=True,timeout=600)
            stem = 'dispatch-%d-%d' % (index,number)
            (output/(stem+'.stdout.txt')).write_text(result.stdout)
            (output/(stem+'.stderr.txt')).write_text(result.stderr)
            rows.append({'flavor':case['flavor'],'form':case['form'],'mode':case.get('mode'),
                         'command':command+arguments,'exit_code':result.returncode,'receipt':stem})
            assert result.returncode == 0, 'positive narrated route failed: '+stem
    assert all(digest(Path(path)) == value for path,value in before.items()), 'entry changed during acceptance'
    receipt = {'schema':1,'ok':True,'installed':installed,'input_proof':'FIXTURE/REPLAYED as declared by each project',
               'entries':before,'routes':rows}
    (output/'dispatch.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--public',type=Path)
    group.add_argument('--installed',action='store_true')
    parser.add_argument('--config',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    arguments = sys.argv[1:] if argv is None else argv
    if not arguments:
        parser.print_help()
        return 0
    args = parser.parse_args(arguments)
    try:
        receipt = verify(json.loads(args.config.read_text()),args.public,args.installed,args.out.resolve())
    except (OSError,ValueError,KeyError,TypeError,AssertionError,subprocess.TimeoutExpired) as error:
        print('dispatch: '+str(error),file=sys.stderr)
        return 1
    print(json.dumps(receipt))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
