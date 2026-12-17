"""Compare locations and time parsing alone, excluding JSON and dumps."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
DRIVER = """
import ast, json, sys, time, gc
sys.path.insert(0, sys.argv[1])
import candidate
rows = [json.loads(line) for line in sys.stdin]
for mode, src in rows:
    try:
        tree = candidate.parse(src, mode=mode, type_comments=True)
        print(json.dumps(ast.dump(tree, include_attributes=True)))
    except SyntaxError:
        print('null')
for parse in (ast.parse, candidate.parse):
    times = []
    for i in range(6):
        gc.collect()
        start = time.ticks_us()
        for mode, src in rows:
            try:
                parse(src, mode=mode, type_comments=True)
            except SyntaxError:
                pass
        times.append(time.ticks_diff(time.ticks_us(), start))
    print(sorted(times[1:])[2])
"""


def main():
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, HERE / 'generate.py', Path(tmp) / 'candidate.py'], check=True)
        data = subprocess.check_output([sys.executable, HERE.parent / 'vis-ast.py', '--emit', '--locations'])
        rows = [json.loads(line) for line in data.splitlines()]
        inputs = ''.join(json.dumps([r['mode'], r['source']]) + '\n' for r in rows)
        output = subprocess.check_output([sys.argv[1], '-X', 'heapsize=32m', '-c', DRIVER, tmp],
                                         input=inputs, text=True).splitlines()
    errors = [r['source'] for r, line in zip(rows, output[:-2], strict=True) if r['dump'] != json.loads(line)]
    print(f'{len(rows)-len(errors)}/{len(rows)}; median us baseline, generated:', *output[-2:])
    if errors:
        sys.exit(repr(errors[:3]))


if __name__ == '__main__':
    main()
