#!/usr/bin/env bash
# Full experiment matrix (about 5 hours). Results go to results/runs/<scenario>_rep<N>/.
# Usage: experiments/run_all.sh   (from the repo root, with the venv active or .venv present)
set -u
PY=${PY:-.venv/bin/python}
run() { "$PY" -m experiments.run "$@" || echo "FAILED: $*"; }
for rep in 1 2 3; do
  run reactive   --rep $rep
  run predictive --rep $rep
  [ $rep -le 2 ] && run spike_reactive   --rep $rep
  [ $rep -le 2 ] && run spike_predictive --rep $rep
  [ $rep -eq 1 ] && run fixed --rep 1
  [ $rep -le 2 ] && run failure --rep $rep
done
echo ALL_DONE
