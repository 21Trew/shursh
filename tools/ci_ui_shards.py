"""Exact staged UI acceptance on the same five disposable CI runners."""
import argparse
import json
import os
from pathlib import Path
import shutil
from statistics import median
import sys
import xml.etree.ElementTree as ET

if __package__:
    from .ci_auth_preflight import SUITE, selected_nodes, collect_nodes, run_selected, verify_results, require_disposable_environment
else:
    from ci_auth_preflight import SUITE, selected_nodes, collect_nodes, run_selected, verify_results, require_disposable_environment

SHARDS = ('soak-chromium','soak-webkit','ui-0','ui-1','ui-2')
GATE = 'ui-0'
REGRESSION = ('ui-1','ui-2')
SOAK = 'test_performance_soak_real_polling_session_and_retention'


def partition(nodes,timings=None):
    if timings is None:
        timings=json.loads(Path(__file__).with_name('ci_ui_timings.json').read_text())['seconds']
    if not nodes or len(nodes)!=len(set(nodes)) or any(not n.startswith(SUITE+'::') for n in nodes):
        raise ValueError('Empty, duplicate or invalid collection')
    groups={shard:[] for shard in SHARDS}
    focus=set(selected_nodes(nodes))
    groups[GATE]=[n for n in nodes if n in focus]
    ordinary=[]
    for node in nodes:
        if node in focus:
            continue
        name=node.split('::',1)[1]
        if name==SOAK+'[chromium]':
            groups['soak-chromium'].append(node)
        elif name==SOAK+'[webkit]':
            groups['soak-webkit'].append(node)
        else:
            ordinary.append(node)
    if any(len(groups[s])!=1 for s in SHARDS[:2]):
        raise ValueError('Real-time soak must run once per browser on dedicated runners')
    known=[timings[n] for n in ordinary if n in timings]
    default=median(known) if known else 1.0
    loads=dict.fromkeys(REGRESSION,0.0)
    position={node:i for i,node in enumerate(nodes)}
    for node in sorted(ordinary,key=lambda n:(-timings.get(n,default),position[n])):
        shard=min(loads,key=lambda s:(loads[s],len(groups[s]),s))
        groups[shard].append(node)
        loads[shard]+=timings.get(node,default)
    for group in groups.values():
        group.sort(key=position.__getitem__)
    if any(not group for group in groups.values()):
        raise ValueError('Empty shard')
    return groups


def run(shard):
    require_disposable_environment()
    out=Path('artifacts/ci-timing');out.mkdir(parents=True,exist_ok=True)
    nodes=collect_nodes()
    selected=partition(nodes)[shard]
    sha=os.environ.get('GITHUB_SHA','')
    (out/'manifest.json').write_text(json.dumps({'shard':shard,'collected':nodes,'selected':selected,'sha':sha},indent=2))
    return run_selected(selected,out/'junit.xml')


def verify(root,target,timings=None,expected_sha=None):
    inventory=None
    seen=set()
    count=0
    # Verify gate first. No diagnostic-only or partial inventory can be promoted.
    for shard in (GATE,*[s for s in SHARDS if s!=GATE]):
        source=root/('ci-ui-shard-'+shard)
        timing=source/'ci-timing'
        manifest=json.loads((timing/'manifest.json').read_text())
        nodes=manifest['collected']
        if inventory is None:
            inventory=nodes
        if nodes!=inventory or manifest['shard']!=shard or (expected_sha is not None and manifest.get('sha')!=expected_sha):
            raise ValueError('Inconsistent collection or SHA: '+shard)
        selected=partition(nodes,timings)[shard]
        if selected!=manifest['selected'] or seen.intersection(selected):
            raise ValueError('Missing or overlapping selection: '+shard)
        count+=verify_results(timing/'junit.xml',selected)
        seen.update(selected)
        for path in (source/'pr4-ui').rglob('*'):
            if path.is_file():
                dest=target/path.relative_to(source/'pr4-ui')
                if dest.exists():
                    raise ValueError('Duplicate UI artifact: '+str(dest))
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(path,dest)
        cases=ET.parse(timing/'junit.xml').findall('.//testcase')
        print(f'{shard}: {len(cases)} tests, {sum(float(c.attrib["time"]) for c in cases):.2f}s')
    if seen!=set(inventory or []):
        raise ValueError('Full UI coverage not preserved')
    print(f'Verified {count} distinct passing UI tests across {len(SHARDS)} isolated runners')
    return count


def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='command',required=True)
    runner=sub.add_parser('run');runner.add_argument('shard',choices=SHARDS)
    verifier=sub.add_parser('verify');verifier.add_argument('root',type=Path);verifier.add_argument('target',type=Path)
    verifier.add_argument('--sha',required=True)
    args=parser.parse_args()
    if args.command=='run':
        return run(args.shard)
    verify(args.root,args.target,expected_sha=args.sha)
    return 0


if __name__=='__main__':
    sys.exit(main())
