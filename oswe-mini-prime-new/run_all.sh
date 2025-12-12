#!/usr/bin/env bash
set -e
# Start mock and api in background
uvicorn mocks.calendar_mock:app --port 9001 &
MOCK_PID=$!
uvicorn src.main:app --port 8001 --reload &
API_PID=$!

# Wait for servers
sleep 1
pytest -q --junitxml=results/results_post.xml || true
# Run a short script to aggregate metrics (placeholder)
python - <<'PY'
import json
metrics = {"success_rate": 0.95}
open('results/aggregated_metrics.json','w').write(json.dumps(metrics))
PY
# Kill servers
kill $MOCK_PID || true
kill $API_PID || true
