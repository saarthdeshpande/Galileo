#!/bin/bash
# Run Galileo on an existing kubeadm cluster, from its control-plane node:
#
#   ./run_experiments.sh 6h             # OB, then SN, then TS: first 6h of the Alibaba trace each
#   ./run_experiments.sh 6h OB          # just one app; OB, SN and TS can run at the same time, one per terminal
#   CONTROLLER=autothrottle ./run_experiments.sh 6h
#
# The SLO is P95 latency <= 300 ms; change with PERCENTILE and SLO. Other knobs: DELTA and ETA (default 0.2 and 16).
# Results go to results/<app>_<duration>_<controller>_<time>/; run data_process.py there for the usual CSV.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

DURATION=${1:?usage: $0 <duration, e.g. 6h> [OB|SN|TS ...]}
shift
APPS=("${@:-OB SN TS}")
read -ra APPS <<< "${APPS[*]}"
CONTROLLER=${CONTROLLER:-galileo-shield}
SLO=${SLO:-300} PERCENTILE=${PERCENTILE:-95} DELTA=${DELTA:-0.2} ETA=${ETA:-16}

die() { echo "ERROR: $*" >&2; exit 1; }

[[ $DURATION =~ ^([0-9]+)([smh])$ ]] || die "duration must look like 6h, 30m or 90s"
case ${BASH_REMATCH[2]} in s) UNIT=1 ;; m) UNIT=60 ;; h) UNIT=3600 ;; esac
SECONDS_TO_RUN=$((BASH_REMATCH[1] * UNIT))
for app in "${APPS[@]}"; do [[ $app =~ ^(OB|SN|TS)$ ]] || die "unknown app $app (use OB, SN or TS)"; done
case $CONTROLLER in
  galileo-shield) CONTROLLER_ARGS=(--cert_type gradient --delta "$DELTA" --eta "$ETA" --reward_type sigmoid --use_shield) ;;
  autothrottle) CONTROLLER_ARGS=(--reward_type scaled) ;;
  *) die "unknown CONTROLLER $CONTROLLER (use galileo-shield or autothrottle)" ;;
esac

export KUBECONFIG=${KUBECONFIG:-$HOME/.kube/config}
kubectl get nodes > /dev/null || die "kubectl can't reach the cluster; run this on the control-plane node"
kubectl get --raw /apis/metrics.k8s.io/v1beta1/nodes > /dev/null || die "metrics-server is not working; CPU and memory usage need it"
NODE_IP=$(kubectl get nodes -l node-role.kubernetes.io/control-plane \
  -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')

exec 9> .venv.lock
flock 9  # runs started together: one installs, the others wait
if [[ requirements.txt -nt venv/.ready ]]; then
  echo ">>> Installing Python dependencies (first run, or after they change)"
  # An activated venv can hold a "python3.10" that is really another version, so check.
  PYTHON=""
  for p in $(type -ap python3.10); do
    if [[ $("$p" -V 2>&1) == "Python 3.10."* ]]; then PYTHON=$p; break; fi
  done
  "${PYTHON:-python3.10-not-found}" -m venv venv || die "install Python 3.10 first: sudo apt install -y python3.10 python3.10-venv"
  venv/bin/pip install -q -r requirements.txt
  touch venv/.ready
fi
export PATH=$PWD/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONWARNINGS=ignore GALILEO_CGROUP_AGENT=1
exec 9>&-

PIDS=() NAMESPACE=""
stop_app() {
  local pid i
  for pid in "${PIDS[@]}"; do kill -- "-$pid" 2> /dev/null || true; done
  for pid in "${PIDS[@]}"; do
    for i in {1..20}; do kill -0 -- "-$pid" 2> /dev/null || break; sleep 0.5; done
    kill -9 -- "-$pid" 2> /dev/null || true
  done
  PIDS=()
  [[ -z $NAMESPACE ]] || { echo ">>> Deleting the app"; kubectl delete namespace "$NAMESPACE" > /dev/null || true; }
  NAMESPACE=""
}
trap 'trap - EXIT; stop_app' EXIT
trap 'exit 130' INT TERM HUP

run_app() {
  local name=$1 app settle path=/ out i n url
  # Settling times match the data_collector.py of each app. n keeps the apps' ports apart.
  case $name in
    OB) app=boutique n=1 settle=60 ;;
    SN) app=social n=2 settle=60 ;;
    TS) app=teastore n=3 settle=240 path=/tools.descartes.teastore.webui/ ;;
  esac
  out=$PWD/results/${name}_${DURATION}_${CONTROLLER}_$(date +%m%d-%H%M%S)
  url=http://$NODE_IP:3200$n
  export COLLECTOR_PORT=5006$n LOCUST_MASTER_BIND_PORT=556$n LOCUST_MASTER_NODE_PORT=556$n LOCUST_LOG_SOCK=/tmp/locust_log_$app.sock
  kubectl create namespace galileo-$app > /dev/null || die "$name is already running, or a killed run left it behind: kubectl delete namespace galileo-$app"
  export NAMESPACE=galileo-$app
  mkdir -p "$out/logs" "$out/cpu_memory_"
  echo ">>> $name: deploying (results: $out)"
  # Galileo keeps its working files next to its code, so each run gets a copy.
  mkdir "$out/code"
  cp -r autoscaler client controller-helpers jaeger-collector "$out/code"
  for i in client controller-helpers; do
    (cd "$out/code/$i" && python -m grpc_tools.protoc -I=. --python_out=. --grpc_python_out=. protos/collector.proto)
  done
  kubectl -n $NAMESPACE create configmap galileo-cgroup-agent --from-file=scripts/cgroup-agent/agent.py > /dev/null
  kubectl -n $NAMESPACE apply -f scripts/cgroup-agent/daemonset.yaml > /dev/null
  sed "s/nodePort: 32000/nodePort: 3200$n/; s/\.default\.svc/.$NAMESPACE.svc/" scripts/deployment/$app/manifest.yaml | kubectl -n $NAMESPACE apply -f - > /dev/null
  kubectl -n $NAMESPACE rollout status daemonset galileo-cgroup-agent --timeout=5m > /dev/null || die "the CPU agent did not start"
  kubectl -n $NAMESPACE wait --for=condition=Available deployment --all --timeout=15m > /dev/null || die "$name did not start"
  sleep "${SETTLE:-$settle}"
  for i in {1..6}; do
    ! curl -sf -o /dev/null --max-time 10 "$url$path" || break
    [[ $i != 6 ]] || die "$name does not answer on $url$path"
    sleep 5
  done
  python "$out/code/controller-helpers/cgroup_agent.py" $app || die "CPU caps don't work on this cluster (see above)"

  echo ">>> $name: running $CONTROLLER for $DURATION (SLO: P$PERCENTILE <= $SLO ms), until about $(date -d "+$((SECONDS_TO_RUN + 100)) seconds" +%H:%M)"
  # Three spare minutes, so the load outlasts the controller, which starts after it.
  seq $((SECONDS_TO_RUN + 180)) | sed 's/.*/1/' > "$out/seconds.txt"
  # HOME: Galileo writes to ~/logs. One locust worker, like our other runs.
  (cd "$out/code/client" && HOME=$out APP=$app METRICS_DIR=$out/cpu_memory_ exec setsid python execute_workload.py "$out" locust_alibaba.py "$url" 1 1 "$out/seconds.txt" 0 0 1) > "$out/workload.out" 2>&1 &
  local load=$!
  PIDS+=($load)
  (cd "$out" && exec setsid python code/controller-helpers/data_collector.py $app $SECONDS_TO_RUN) > "$out/collector.out" 2>&1 &
  local collector=$!
  PIDS+=($collector)
  sleep 5
  kill -0 $collector 2> /dev/null || die "the metrics collector died: $out/collector.out"
  (cd "$out/code/autoscaler" && HOME=$out exec setsid python controller.py --logs_dir "$out/logs" --app $app --workload alibaba --workload_ip 127.0.0.1 \
    --duration $((SECONDS_TO_RUN + 60)) --slo "$SLO" --percentile "$PERCENTILE" "${CONTROLLER_ARGS[@]}") > "$out/controller.out" 2>&1 &
  local controller=$!
  PIDS+=($controller)
  if [[ $CONTROLLER == galileo-shield ]]; then
    (cd "$out/code/controller-helpers" && HOME=$out exec setsid python perturber.py --app $app --workload_ip 127.0.0.1) > "$out/perturber.out" 2>&1 &
    local perturber=$!
    PIDS+=($perturber)
  fi
  local dead=""
  while kill -0 $controller 2> /dev/null; do
    kill -0 $load 2> /dev/null || dead="load generator died: $out/workload.out"
    [[ -z ${perturber:-} ]] || kill -0 $perturber 2> /dev/null || dead="perturber died: $out/perturber.out"
    if [[ -n $dead ]]; then
      # At a normal end these stop just before the controller does.
      sleep 10
      ! kill -0 $controller 2> /dev/null || die "the $dead"
      break
    fi
    sleep 5
  done
  wait $controller || die "the controller failed: $out/controller.out"
  wait $collector || echo "WARNING: the metrics collector failed: $out/collector.out" >&2
  stop_app
  gzip -c "$out/code/client/request.log" > "$out/request.log.gz"
  sed -i "$((SECONDS_TO_RUN / 15 + 1)),\$d" "$out/cpu_memory_/rps.txt"  # the load ran a little longer than the collector
  rm -rf "$out/code"
  echo ">>> $name: done"
}

for app in "${APPS[@]}"; do run_app "$app"; done
echo "All done."
