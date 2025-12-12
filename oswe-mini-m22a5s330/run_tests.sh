#!/usr/bin/env bash
# Run pytest and capture output
pytest -q

# show results
echo "Results stored in results/results_post.json"
ls -l results || true
