"""Coverage gates reject missing, repeated, stale or non-passing cases."""
import json
from collections import Counter
import xml.etree.ElementTree as ET

import pytest

from tools.ci_auth_preflight import ENGINES, TARGETS, selected_nodes, verify_results, require_disposable_environment
from tools.ci_ui_shards import SHARDS, GATE, REGRESSION, SOAK, SUITE, partition, verify

FOCUS = [f'{SUITE}::{name}[{engine}]' for name in TARGETS for engine in ENGINES]
NODES = [SUITE + '::' + SOAK + '[' + engine + ']' for engine in ENGINES]
NODES += [SUITE + '::test_case_' + str(i) for i in range(30)] + FOCUS
WEIGHTS = {node: i + 1 for i, node in enumerate(NODES)}
SHA='a'*40


def test_partition_exact_inventory_and_stable_order():
    groups = partition(NODES, WEIGHTS)
    assert Counter(n for group in groups.values() for n in group) == Counter(NODES)
    assert groups['soak-chromium'] == NODES[:1]
    assert groups['soak-webkit'] == NODES[1:2]
    assert groups[GATE] == FOCUS
    assert all(group == sorted(group, key=NODES.index) for group in groups.values())
    assert groups == partition(NODES, WEIGHTS)


def test_partition_balances_heavy_cases():
    weights = dict.fromkeys(NODES, 1.0)
    for node in NODES[2:2 + len(REGRESSION)]:
        weights[node] = 100.0
    groups = partition(NODES, weights)
    loads = [sum(weights[n] for n in groups[s]) for s in REGRESSION]
    assert max(loads) - min(loads) <= 1


def test_partition_keeps_new_case_without_timing():
    added = SUITE + '::test_new'
    groups = partition(NODES + [added], WEIGHTS)
    assert sum(group.count(added) for group in groups.values()) == 1


@pytest.mark.parametrize('bad', [NODES[:1] + NODES[2:], NODES + NODES[2:3], NODES[:3], [], NODES[:-1]])
def test_partition_rejects_invalid_collection(bad):
    with pytest.raises(ValueError):
        partition(bad, WEIGHTS)


def test_profiles_are_exact_and_disjoint():
    session=set(selected_nodes(NODES,'session'))
    overlays=set(selected_nodes(NODES,'overlays'))
    assert len(session)==4 and len(overlays)==6
    assert not session & overlays
    assert session | overlays == set(selected_nodes(NODES)) == set(FOCUS)
    for node in FOCUS:
        with pytest.raises(ValueError):
            selected_nodes([n for n in NODES if n!=node])
    with pytest.raises(ValueError):
        selected_nodes(NODES+[FOCUS[0]])


@pytest.fixture
def artifacts(tmp_path):
    root, target = tmp_path / 'input', tmp_path / 'output'
    for shard, selected in partition(NODES, WEIGHTS).items():
        source = root / ('ci-ui-shard-' + shard)
        timing = source / 'ci-timing'
        timing.mkdir(parents=True)
        (timing / 'manifest.json').write_text(json.dumps(
            {'shard': shard, 'collected': NODES, 'selected': selected, 'sha': SHA}))
        suite = ET.Element('testsuite')
        for node in selected:
            ET.SubElement(suite, 'testcase', name=node.split('::', 1)[1], time='0.1')
        ET.ElementTree(suite).write(timing / 'junit.xml')
        shots = source / 'pr4-ui'
        shots.mkdir()
        (shots / (shard + '.png')).write_bytes(b'fixture')
    return root, target


def test_gate_restores_all_cases_and_artifacts(artifacts):
    root, target = artifacts
    assert verify(root, target, WEIGHTS, SHA) == len(NODES)
    assert len(list(target.glob('*.png'))) == len(SHARDS)


@pytest.mark.parametrize('defect', ['missing','duplicate','skipped','failure','error','inconsistent','duplicate-artifact','stale-sha','wrong-selection','wrong-node'])
def test_gate_rejects_invalid_artifacts(artifacts, defect):
    root, target = artifacts
    timing = root / 'ci-ui-shard-ui-0' / 'ci-timing'
    xml = timing / 'junit.xml'
    tree = ET.parse(xml)
    suite = tree.getroot()
    if defect == 'missing':
        suite.remove(suite[0])
    elif defect == 'duplicate':
        suite.append(suite[0])
    elif defect in ('skipped','failure','error'):
        ET.SubElement(suite[0], defect)
    elif defect in ('inconsistent','stale-sha','wrong-selection'):
        manifest = timing / 'manifest.json'
        data = json.loads(manifest.read_text())
        if defect=='inconsistent': data['collected'].pop()
        elif defect=='stale-sha': data['sha']='b'*40
        else: data['selected'].pop()
        manifest.write_text(json.dumps(data))
    elif defect == 'duplicate-artifact':
        (root / 'ci-ui-shard-ui-1' / 'pr4-ui' / 'ui-0.png').write_bytes(b'duplicate')
    else:
        suite[0].set('name','unexpected-test')
    tree.write(xml)
    with pytest.raises(ValueError):
        verify(root, target, WEIGHTS, SHA)


def test_focused_only_is_not_full_acceptance(artifacts):
    import shutil
    root,target=artifacts
    for shard in SHARDS:
        if shard!=GATE:
            shutil.rmtree(root/('ci-ui-shard-'+shard))
    assert verify_results(root/'ci-ui-shard-ui-0'/'ci-timing'/'junit.xml',FOCUS)==10
    with pytest.raises(FileNotFoundError):
        verify(root,target,WEIGHTS,SHA)


@pytest.mark.parametrize('dsn', ['', 'postgresql://user@remote.example/shursh_ci','postgresql://user@localhost/production','postgresql://user@localhost/shursh_ci?host=remote.example','postgresql://user@localhost/shursh_ci#bad'])
def test_rejects_non_disposable_database_before_browser_import(monkeypatch,dsn):
    monkeypatch.setenv('SHURSH_DATABASE_URL',dsn)
    monkeypatch.setenv('SHURSH_RATE_SECRET','fixture')
    with pytest.raises(SystemExit,match='disposable local'):
        require_disposable_environment()


def test_rejects_hostaddr_override(monkeypatch):
    monkeypatch.setenv('SHURSH_DATABASE_URL','postgresql://user@localhost/shursh_ci')
    monkeypatch.setenv('SHURSH_RATE_SECRET','fixture')
    monkeypatch.setenv('PGHOSTADDR','192.0.2.1')
    with pytest.raises(SystemExit,match='disposable local'):
        require_disposable_environment()
