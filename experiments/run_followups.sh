#!/usr/bin/env bash
# Follow-up runs after the first matrix (about 3.5 hours). Same trace, seeds and runner as run_all.sh.
set -u
PY=${PY:-.venv/bin/python}
run() { "$PY" -m experiments.run "$@" || echo "FAILED: $*"; }
for rep in 1 2 3; do run reactive_tuned --rep $rep; done      # stronger reactive baseline (30 % CPU target)
run spike_reactive --rep 2                                     # repeat of the contaminated run
for rep in 1 2; do run spike_predictive_hold --rep $rep; done  # fallback fix, burst scenario
for rep in 2 3; do run fixed --rep $rep; done                  # more fixed-reserve runs
run predictive_hold --rep 1                                    # fallback fix must not hurt the surge day
echo ALL_DONE_FOLLOWUPS
