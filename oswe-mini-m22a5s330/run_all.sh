#!/usr/bin/env bash
set -e
./setup.sh
./run_tests.sh
python - <<'PY'
import json, os
pre = {}
if os.path.exists('results/results_pre.json'):
    with open('results/results_pre.json') as f: pre=json.load(f)
post = {}
with open('results/results_post.json') as f: post=json.load(f)
report = {'pre': pre, 'post': post, 'summary': {'tests_run': len(post.get('tests', []))}}
with open('results/compare_report.json', 'w') as f: json.dump(report, f, indent=2)
print('Wrote results/compare_report.json')
PY
