# PredictScale – Predictive Autoscaling for Kubernetes Workloads

SE-315 Cloud Computing, BESE-15A (Track A: Solutions for Cloud).
Ali Abdullah (501454), Musa Nadeem (501775), Omer Irfan (502830). Instructor: Ayesha Maqbool.

PredictScale forecasts request demand 15 minutes ahead with a seasonal statistical
model, converts the forecast into a pod count and raises the HPA `minReplicas` (a
*predictive floor*) before a surge arrives. The reactive HPA stays active above the
floor as a safety net. This repository is the local prototype (Deliverable 3) of the
design in Assignment 2.

**Status:** work in progress. See `docs/` for calibration, design notes and results.
All traffic used in experiments is **synthetic** (clearly labelled) and time-compressed.
