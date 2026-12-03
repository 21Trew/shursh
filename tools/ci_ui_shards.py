"""Deterministic, exhaustive UI test shards on separate disposable CI runners."""
import argparse
import json
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import xml.etree.ElementTree as ET

SUITE = "tests/test_pr4_acceptance.py"
SHARDS = ("soak-chromium", "soak-webkit", "ui-0", "ui-1", "ui-2")
SOAK = "test_performance_soak_real_polling_session_and_retention"
WINTER = tuple(SUITE+"::test_christmas_mode_preference_and_layout["+engine+"]" for engine in ("chromium","webkit"))


def partition(nodes, timings=None, profile=None):
    if timings is None:
        timings = json.loads(Path(__file__).with_name('ci_ui_timings.json').read_text())['seconds']
    if not nodes or len(nodes) != len(set(nodes)):
        raise ValueError("Empty or duplicate collection")
    groups = {shard: [] for shard in SHARDS}
    ordinary = []
    if profile not in (None,'winter'):
        raise ValueError('Unknown diagnostic profile')
    focused=set(WINTER) if profile=='winter' else set()
    if not focused.issubset(nodes):
        raise ValueError('Missing required focused cases')
    for node in nodes:
        if node in focused:
            groups['ui-0'].append(node)
            continue
        name = node.split("::", 1)[1]
        if name == SOAK + "[chromium]":
            groups["soak-chromium"].append(node)
        elif name == SOAK + "[webkit]":
            groups["soak-webkit"].append(node)
        else:
            ordinary.append(node)
    if any(len(groups[s]) != 1 for s in SHARDS[:2]):
        raise ValueError("Real-time soak must run once per browser")
    # Longest processing time first; preserve collection order within each shard.
    # New cases get a median estimate and are never omitted.
    known = [timings[node] for node in ordinary if node in timings]
    default = median(known) if known else 1.0
    loads = {shard: 0.0 for shard in (SHARDS[3:] if focused else SHARDS[2:])}
    position = {node: i for i, node in enumerate(nodes)}
    for node in sorted(ordinary, key=lambda n: (-timings.get(n, default), position[n])):
        shard = min(loads, key=lambda s: (loads[s], len(groups[s]), s))
        groups[shard].append(node)
        loads[shard] += timings.get(node, default)
    for group in groups.values():
        group.sort(key=position.__getitem__)
    if any(not group for group in groups.values()):
        raise ValueError("Empty shard")
    return groups


def run(shard,profile=None):
    import os
    out = Path("artifacts/ci-timing")
    out.mkdir(parents=True, exist_ok=True)
    args = [sys.executable, "-m", "pytest"]
    result = subprocess.run(
        args + ["--collect-only", "-q", SUITE, "-m", "browser"],
        check=True, text=True, stdout=subprocess.PIPE,
    )
    nodes = [line.strip() for line in result.stdout.splitlines()
             if line.startswith(SUITE + "::")]
    selected = partition(nodes,profile=profile)[shard]
    (out / "manifest.json").write_text(json.dumps(
        {"shard": shard, "collected": nodes, "selected": selected,"profile":profile,"sha":os.environ.get("GITHUB_SHA","")}, indent=2))
    report=out/"junit.xml"
    report.unlink(missing_ok=True)
    code=subprocess.call(args + ["-vv", "-s", "--durations=0",
        "--durations-min=0", "--junitxml=" + str(report)] + selected)
    if code:
        return code
    cases=verify_selected_junit(report,selected)
    print(f"Verified {len(cases)} exact passing cases for {shard}")
    return 0


def verify_selected_junit(report, selected):
    cases=ET.parse(report).findall(".//testcase")
    expected=sorted(n.split("::",1)[1] for n in selected)
    if sorted(c.attrib["name"] for c in cases)!=expected:
        raise ValueError("JUnit execution differs from selection")
    if any(c.find(tag) is not None for c in cases for tag in ("failure","error","skipped")):
        raise ValueError("Non-passing UI test")
    return cases


def verify(root, target, timings=None, profile=None, sha=None):
    inventory = None
    seen = set()
    count = 0
    for shard in SHARDS:
        source = root / ("ci-ui-shard-" + shard)
        timing = source / "ci-timing"
        manifest = json.loads((timing / "manifest.json").read_text())
        nodes = manifest["collected"]
        if inventory is None:
            inventory = nodes
        if (nodes != inventory or manifest["shard"] != shard or manifest.get("profile")!=profile
                or (sha is not None and manifest.get("sha")!=sha)):
            raise ValueError("Inconsistent collection/profile/SHA: " + shard)
        selected = partition(nodes, timings, profile=profile)[shard]
        if selected != manifest["selected"] or seen.intersection(selected):
            raise ValueError("Missing or overlapping selection: " + shard)
        cases = verify_selected_junit(timing / "junit.xml", selected)
        seen.update(selected)
        count += len(cases)
        for path in (source / "pr4-ui").rglob("*"):
            if path.is_file():
                dest = target / path.relative_to(source / "pr4-ui")
                if dest.exists():
                    raise ValueError("Duplicate UI artifact: " + str(dest))
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
        print(f"{shard}: {len(cases)} tests, "
              f"{sum(float(c.attrib['time']) for c in cases):.2f}s")
    if seen != set(inventory or []):
        raise ValueError("Full UI coverage not preserved")
    print(f"Verified {count} distinct passing UI tests across {len(SHARDS)} isolated runners")
    return count


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    runner = sub.add_parser("run")
    runner.add_argument("shard", choices=SHARDS)
    runner.add_argument("--profile",choices=("winter",))
    verifier = sub.add_parser("verify")
    verifier.add_argument("root", type=Path)
    verifier.add_argument("target", type=Path)
    verifier.add_argument("--profile",choices=("winter",))
    verifier.add_argument("--sha")
    args = parser.parse_args()
    if args.command == "run":
        return run(args.shard,args.profile)
    verify(args.root,args.target,profile=args.profile,sha=args.sha)
    return 0


if __name__ == "__main__":
    sys.exit(main())
