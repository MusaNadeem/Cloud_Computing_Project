#!/usr/bin/env bash
# Deliverable 3, section 3.3: low / normal / peak demand, 2 runs each (about 75 minutes).
set -u
PY=${PY:-.venv/bin/python}
run() { "$PY" -m experiments.run "$@" || echo "FAILED: $*"; }
for rep in 1 2; do
  for s in level_low level_normal level_peak; do run $s --rep $rep; done
done
echo ALL_DONE_LEVELS
