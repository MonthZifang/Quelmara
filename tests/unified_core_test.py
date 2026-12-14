#!/usr/bin/env python3
"""Linux x86-64: check qlmc serial/default execution with Wine and strace."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


FIXTURES = Path(__file__).resolve().parent / 'unified_core'
N = 2_000_000
TOTAL = f'{7 + (N - 1) * N * (2 * N - 1) // 6}\n'
# Each ELF is traced separately so explicit concurrency cannot mask missed promotion.
CASES = {
    'ordinary': (TOTAL, True),
    'explicit': (TOTAL, True),
    'spawn': ('144\n', True),
    'effect': ('1000000\n' + TOTAL, False),
    'small': ('499503\n', False),   # span=1000 < AUTO_MIN_SPAN：不许提升
}


def run(cmd):
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=90,
                            errors='replace', env={**os.environ, 'WINEDEBUG': '-all'})
    if result.returncode:
        raise RuntimeError(f'rc={result.returncode}: {result.stdout} {result.stderr}')
    return result.stdout


def check(compiler, tmp, name, target, serial):
    expected, parallel = CASES[name]
    out = tmp / (name + ('-serial' if serial else '-default'))
    if target == 'win':
        out = out.with_suffix('.exe')
    cmd = [*compiler, 'build', FIXTURES / f'{name}.qma', '--target', target, '-o', out]
    if serial:
        cmd.append('--serial')
    run(cmd)
    if target == 'win':
        stdout = run(['wine', out])
    else:
        out.chmod(0o755)
        trace = out.with_suffix('.trace')
        stdout = run(['strace', '-e', 'trace=clone,clone3', '-o', trace, out])
    if stdout != expected:
        raise RuntimeError(f'expected stdout {expected!r}, got {stdout!r}')
    if target == 'elf':
        calls = [line for line in trace.read_text().splitlines()
                 if line.startswith(('clone(', 'clone3('))]
        if parallel and not serial:
            if not any(re.search(r'= [1-9]\d*$', line) for line in calls):
                raise RuntimeError(f'no successful clone: {calls[:2]}')
        elif calls:
            raise RuntimeError(f'unexpected clone: {calls[0]}')
        return f'clone calls={len(calls)}'
    return ''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qlmc', type=Path, default=Path('build/qlmc.exe'))
    args = parser.parse_args()
    compiler = [args.qlmc.resolve()]
    with args.qlmc.open('rb') as f:
        if f.read(2) == b'MZ':
            compiler.insert(0, 'wine')
    failures = 0
    with tempfile.TemporaryDirectory(prefix='unified-core-') as tmp:
        for serial in (False, True):
            for target in ('elf', 'win'):
                for name in CASES:
                    label = f"{target} {name} {'--serial' if serial else 'default'}"
                    try:
                        detail = check(compiler, Path(tmp), name, target, serial)
                    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                        failures += 1
                        print('FAIL', label, exc, flush=True)
                    else:
                        print('PASS', label, detail, flush=True)
    print(f'{failures}/{len(CASES) * 4} failed')
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
