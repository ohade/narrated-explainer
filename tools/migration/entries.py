"""Generate local discovery entries from public templates and explicit host values.

No arguments/help only reads. --dry-run previews exact paths and hashes. Existing
entries require --replace; callers retain their reviewed originals for rollback.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile


def render(config,public):
    local_keys = ('schema','host','public_skill','workflow_url','adapter_url','reference_dir',
                  'video_cli','python','models','cue_check_url')
    bindings = {key:config[key] for key in local_keys}
    policy_keys = ('policy_python','policy_script','worker_model_id')
    if any(key in config for key in policy_keys):
        if not all(config.get(key) for key in policy_keys):
            raise ValueError('provide complete policy bindings or omit the entire group')
        bindings.update({key:config[key] for key in policy_keys})
    titles = ('Collect','Direct','Fact-check','Build','QA','Render')
    profiles = ('runner','director','factchecker','runner','qa','runner')
    phases = [dict(title=title,model=config['models'][profile]['model']) for title,profile in zip(titles,profiles)]
    metadata = {'name':'explainer-video','description':'Build a narrated video from a finished report','phases':phases}
    workflow = (public/'entrypoints/workflow.js.tmpl').read_text().replace(
        '@METADATA@',json.dumps(metadata,indent=2)).replace('@CONFIG_PATH@',json.dumps(config['local_config_path']))
    skill = (public/'entrypoints/explain.md.tmpl').read_text().replace(
        '@PUBLIC_SKILL@',config['public_skill']).replace('@WORKFLOW_ENTRY@',config['workflow_entry_path'])
    return {'skills/explain/SKILL.md':skill,'skills/explain/local-config.json':json.dumps(bindings,indent=2)+'\n',
            'project-git/workflows/explainer-video.js':workflow}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--public',required=True,type=Path)
    parser.add_argument('--config',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--dry-run',action='store_true')
    parser.add_argument('--replace',action='store_true')
    arguments = sys.argv[1:] if argv is None else argv
    if not arguments:
        parser.print_help()
        return 0
    args = parser.parse_args(arguments)
    try:
        config = json.loads(args.config.read_text())
        config['local_config_path'] = str(args.out.resolve()/'skills/explain/local-config.json')
        config['workflow_entry_path'] = str(args.out.resolve()/'project-git/workflows/explainer-video.js')
        outputs = render(config,args.public)
        if not args.replace and any((args.out/path).exists() for path in outputs):
            raise ValueError('entries exist; preview, preserve originals, then use --replace for those entries')
        rows = []
        for name,content in outputs.items():
            target = args.out/name
            rows.append({'path':str(target),'sha256':hashlib.sha256(content.encode()).hexdigest()})
        if not args.dry_run:
            for name,content in outputs.items():
                target = args.out/name
                target.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=target.parent,delete=False) as staged:
                    staged.write(content)
                Path(staged.name).replace(target)
    except (OSError,ValueError,KeyError,TypeError) as error:
        print('entries: '+str(error),file=sys.stderr)
        return 1
    print(json.dumps({'schema':1,'dry_run':args.dry_run,'files':rows}))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
