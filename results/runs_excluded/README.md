# Excluded runs

* `spike_reactive_rep2` (first matrix): contaminated. The HPA ran with `minReplicas = 3` for the whole run
  (a stale predictive floor written by the agent while it was shutting down), so it was not a pure reactive
  baseline. The runner now waits for the agent to exit and checks `minReplicas == 1` before every run
  (commit "Fix runner race ..."). The run was repeated; the original data is kept here for transparency.
