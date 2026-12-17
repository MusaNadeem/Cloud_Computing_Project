# How to run (macOS, Apple Silicon)

## 1. One-time setup
```bash
brew install colima docker kind kubernetes-cli helm gh python@3.12
colima start --cpu 4 --memory 8 --disk 40          # Docker runtime without Docker Desktop
/opt/homebrew/bin/python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

## 2. Cluster, monitoring, images
```bash
kind create cluster --config k8s/kind-config.yaml
helm repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add grafana https://grafana.github.io/helm-charts
helm upgrade --install metrics-server metrics-server/metrics-server -n kube-system \
  --set args="{--kubelet-insecure-tls,--metric-resolution=15s,--kubelet-request-timeout=5s}"
kubectl create ns monitoring
helm upgrade --install prometheus prometheus-community/prometheus -n monitoring -f k8s/monitoring/prometheus-values.yaml
helm upgrade --install grafana grafana/grafana -n monitoring -f k8s/monitoring/grafana-values.yaml
kubectl apply -k k8s/monitoring/dashboards         # PredictScale dashboard

docker build -t predictscale/app:0.2 app
docker build -f Dockerfile.platform -t predictscale/platform:0.3 .
kind load docker-image predictscale/app:0.2 predictscale/platform:0.3 --name predictscale
kubectl apply -f k8s/app.yaml -f k8s/hpa-reactive.yaml -f k8s/predictscale.yaml
kubectl -n predictscale scale deploy/agent --replicas=0   # the runner starts it when needed
```
Prometheus: http://localhost:30090, Grafana: http://localhost:30300 (admin / predictscale),
sample app: http://localhost:30080/work.
Dashboard: http://localhost:30300/d/predictscale. It only shows data while an experiment is running or
for the time range of a past run. Example from a short predictive demo run (not part of `results/`):

![PredictScale Grafana dashboard](img/grafana-dashboard.png)

## 3. Experiments
```bash
.venv/bin/python -m experiments.run reactive --rep 1          # one run
experiments/run_all.sh                                        # whole matrix, ~5 h
.venv/bin/python -m analysis.summary && .venv/bin/python -m analysis.charts
.venv/bin/python -m forecaster.evaluate [--sarima]            # forecast cross-validation
.venv/bin/python -m analysis.cost                             # cost from measured pod-hours, A2 prices
.venv/bin/python -m pytest -q tests
```
Do not run anything CPU-heavy on the laptop while the matrix runs: it shares cores with the cluster.

## 4. Tear down
```bash
kind delete cluster --name predictscale && colima stop
```
