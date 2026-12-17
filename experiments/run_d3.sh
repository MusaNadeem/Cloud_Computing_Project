#!/usr/bin/env bash
# Deliverable 3 evidence, run after the follow-up matrix (about 1.75 hours):
# low/normal/peak runs, resource use per component, operational scenarios, tables and figures.
set -u
PY=${PY:-.venv/bin/python}
# control plane 0.4 only adds the predictscale_selected_model gauge; behaviour is unchanged
docker build -q -f Dockerfile.platform -t predictscale/platform:0.4 . && \
  kind load docker-image predictscale/platform:0.4 --name predictscale && \
  kubectl -n predictscale set image deploy/controlplane controlplane=predictscale/platform:0.4 && \
  kubectl -n predictscale set image deploy/agent agent=predictscale/platform:0.4 && \
  kubectl -n predictscale rollout status deploy/controlplane --timeout=180s || echo "FAILED: platform 0.4"
start=$(date +%s)
experiments/run_levels.sh
end=$(date +%s)
"$PY" -m analysis.platform_usage --start "$start" --end "$end" || echo "FAILED: platform_usage"
docker build -q -t predictscale/app:0.3 --build-arg APP_VERSION=0.3 app && \
  kind load docker-image predictscale/app:0.3 --name predictscale || echo "FAILED: build app 0.3"
for s in rolling_update controlplane_restart node_drain; do
  "$PY" -m experiments.ops "$s" || echo "FAILED: ops $s"
done
kubectl uncordon predictscale-worker predictscale-worker2 >/dev/null 2>&1 || true
"$PY" -m analysis.levels || echo "FAILED: levels table"
"$PY" -m analysis.summary >/dev/null && "$PY" -m analysis.charts >/dev/null || echo "FAILED: summary/charts"
echo ALL_DONE_D3
