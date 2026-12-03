#!/usr/bin/env python3
"""Focused diagnostic gate. NOT a replacement for full Shursh CI."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
import zipfile

SUITE = 'tests/test_pr4_acceptance.py'
ENGINES = ('chromium', 'webkit')
PROFILES = {
    'session': (
        'test_transient_owner_401_preserves_session_and_revocation_clears_it',
        'test_session_reconnect_without_broadcast_channel',
    ),
    'overlays': (
        'test_auth_footer_and_global_notice_geometry',
        'test_christmas_mode_preference_and_layout',
        'test_managed_support_admin_preview_save_and_disable',
    ),
}
TARGETS = tuple(name for group in PROFILES.values() for name in group)


def selected_nodes(inventory, profile='all'):
    if len(inventory) != len(set(inventory)):
        raise ValueError('Duplicate collection')
    names = TARGETS if profile == 'all' else PROFILES[profile]
    expected = [f'{SUITE}::{name}[{engine}]' for name in names for engine in ENGINES]
    for node in expected:
        if inventory.count(node) != 1:
            raise ValueError(f'Missing target: {node}')
    return expected


def verify_results(path, selected):
    cases = ET.parse(path).findall('.//testcase')
    expected = sorted(n.split('::', 1)[1] for n in selected)
    actual = sorted(c.attrib['name'] for c in cases)
    if actual != expected:
        raise ValueError('Execution did not cover the exact inventory')
    if any(c.find(tag) is not None for c in cases for tag in ('failure', 'error', 'skipped')):
        raise ValueError('Test failed, errored or skipped')
    return len(cases)


def require_disposable_environment():
    dsn = urlsplit(os.environ.get('SHURSH_DATABASE_URL', ''))
    if (dsn.scheme not in ('postgresql', 'postgres') or dsn.hostname not in ('localhost','127.0.0.1')
            or dsn.path != '/shursh_ci' or dsn.query or dsn.fragment
            or any(os.environ.get(key) for key in ('PGHOSTADDR','PGSERVICE','PGSERVICEFILE'))):
        raise SystemExit('Refusing to run: disposable local shursh_ci database required')
    if not os.environ.get('SHURSH_RATE_SECRET'):
        raise SystemExit('Missing existing test rate-limit configuration')
    if not Path(SUITE).is_file():
        raise SystemExit('Run from the existing repository checkout')
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        for engine in ENGINES:
            if not Path(getattr(p, engine).executable_path).exists():
                raise SystemExit(f'Existing {engine} binary required; no installation attempted')


def collect_nodes():
    result = subprocess.run([sys.executable,'-m','pytest','--collect-only','-q',SUITE,'-m','browser'],
                            check=True,text=True,stdout=subprocess.PIPE)
    return [line.strip() for line in result.stdout.splitlines() if line.startswith(SUITE+'::')]


def run_selected(selected, report):
    if not selected or len(selected) != len(set(selected)):
        raise ValueError('Empty or duplicate execution selection')
    report.parent.mkdir(parents=True,exist_ok=True)
    report.unlink(missing_ok=True)
    code = subprocess.call([sys.executable,'-m','pytest','-vv','-s','--durations=0','--durations-min=0',
                            '--junitxml='+str(report)]+selected)
    if code:
        return code
    print(f'{verify_results(report,selected)} exact cases passed.')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',choices=('all',*PROFILES),default='all')
    parser.add_argument('--inventory-zip',type=Path,help='Validate selection only; no tests executed')
    args = parser.parse_args()
    if args.inventory_zip:
        with zipfile.ZipFile(args.inventory_zip) as z:
            inventory=json.loads(z.read('ci-timing/manifest.json'))['collected']
        print('\n'.join(selected_nodes(inventory,args.profile)))
        print('Inventory validation only; no tests executed.')
        return 0
    require_disposable_environment()
    selected=selected_nodes(collect_nodes(),args.profile)
    out=Path('artifacts/auth-preflight');out.mkdir(parents=True,exist_ok=True)
    (out/'manifest.json').write_text(json.dumps({'scope':'diagnostic-only','selected':selected},indent=2))
    code=run_selected(selected,out/'junit.xml')
    if not code:
        print('FULL CI STILL REQUIRED.')
    return code


if __name__=='__main__':
    sys.exit(main())
