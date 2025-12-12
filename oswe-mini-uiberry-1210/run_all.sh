#!/usr/bin/env bash
set -euo pipefail
./run_tests.sh
# Generate a simple compare report stub
python - <<'PY'
import json,os
rpath='results/results_post.json'
if os.path.exists(rpath):
    with open(rpath) as f:
        data=json.load(f)
else:
    data={'error':'no results'}
with open('compare_report.md','w') as f:
    f.write('# Compare Report (post-change)\n\n')
    f.write('Results snapshot:\n\n')
    json.dump(data,f,indent=2)
print('compare_report.md written')
PY
