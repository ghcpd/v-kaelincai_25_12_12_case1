#!/usr/bin/env bash
set -euo pipefail
# Run pytest and ensure results artifact is generated in results/
pytest -q || true
# print summary artifact if produced
if [ -f results/results_post.json ]; then
  echo "\n=== results/results_post.json ==="
  cat results/results_post.json
else
  echo "No results_post.json produced. Check tests/ for conftest that writes artifacts."
fi
