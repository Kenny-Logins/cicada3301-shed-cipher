#!/usr/bin/env python3
"""Discover and run every LPKnife / Workbench test script.

Finds:
  - lpknife/lpknife.py selftest
  - any *_synth_test.py
  - any test_*.py

Skips virtualenvs, caches, run folders and VCS metadata. Exits non-zero if any
script fails. Prints per-script counts and a final total.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKIP_DIRS = {
    '.git', '.hg', '.svn', '__pycache__', '.venv', 'venv', 'env',
    'lpk_runs', 'shed_out', 'presets_user', 'node_modules', 'images',
}


def _iter_scripts():
    found = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith('.')]
        for name in filenames:
            if name.endswith('_synth_test.py') or (name.startswith('test_') and name.endswith('.py')):
                found.append(Path(dirpath) / name)
    return sorted(found)


def _parse_counts(text, returncode):
    """Return (passed, failed, ran) parsed from common test output shapes."""
    passed = failed = ran = None
    m = re.search(r'(?m)^Ran (\d+) tests?', text)
    if m:
        ran = int(m.group(1))
        fails = len(re.findall(r'(?m)^(?:FAIL|ERROR):', text))
        # unittest prints FAIL/ERROR headers; also "FAILED (failures=N, errors=M)"
        fm = re.search(r'FAILED \((?:failures=(\d+))?(?:, )?(?:errors=(\d+))?\)', text)
        if fm:
            failed = int(fm.group(1) or 0) + int(fm.group(2) or 0)
        elif re.search(r'(?m)^OK$', text) or 'OK' in text.splitlines()[-3:]:
            failed = 0
        else:
            failed = fails
        passed = ran - (failed or 0)
        return passed, failed or 0, ran
    m = re.search(r'(?m)(\d+)/(\d+) passed', text)
    if m:
        passed, ran = int(m.group(1)), int(m.group(2))
        return passed, ran - passed, ran
    pairs = re.findall(r'(?m)(\d+) passed, (\d+) failed', text)
    if pairs:
        passed = sum(int(a) for a, _ in pairs)
        failed = sum(int(b) for _, b in pairs)
        return passed, failed, passed + failed
    passes = len(re.findall(r'(?m)^PASS\b', text))
    fails = len(re.findall(r'(?m)^FAIL\b', text))
    if passes or fails:
        return passes, fails, passes + fails
    if 'SELFTEST PASSED' in text or 'SYNTHETIC PASS' in text:
        return (1, 0, 1) if returncode == 0 else (0, 1, 1)
    if returncode == 0:
        return 1, 0, 1
    return 0, 1, 1


def _run(label, cmd, cwd):
    print(f'\n=== {label} ===', flush=True)
    proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)
    out = (proc.stdout or '') + (proc.stderr or '')
    sys.stdout.write(out)
    if out and not out.endswith('\n'):
        sys.stdout.write('\n')
    passed, failed, ran = _parse_counts(out, proc.returncode)
    ok = proc.returncode == 0 and failed == 0
    print(f'--- {label}: {passed} passed, {failed} failed, {ran} ran, exit {proc.returncode} ---', flush=True)
    return ok, passed, failed, ran


def main():
    jobs = [('lpknife selftest', [sys.executable, 'lpknife.py', 'selftest'], ROOT / 'lpknife')]
    for path in _iter_scripts():
        rel = path.relative_to(ROOT)
        jobs.append((str(rel), [sys.executable, str(path)], ROOT))

    total_p = total_f = total_r = 0
    failed_jobs = []
    print(f'Discovered {len(jobs)} test job(s):')
    for label, _, _ in jobs:
        print(f'  - {label}')

    for label, cmd, cwd in jobs:
        ok, p, f, r = _run(label, cmd, cwd)
        total_p += p
        total_f += f
        total_r += r
        if not ok:
            failed_jobs.append(label)

    print('\n========== run_all_tests summary ==========')
    print(f'jobs: {len(jobs) - len(failed_jobs)}/{len(jobs)} passed')
    print(f'checks: {total_p} passed, {total_f} failed, {total_r} ran')
    if failed_jobs:
        print('failed jobs:')
        for name in failed_jobs:
            print(f'  - {name}')
        print('ALL TESTS FAILED')
        return 1
    print('ALL TESTS PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
