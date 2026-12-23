#!/bin/bash
# Run Galileo on an existing kubeadm cluster, from its control-plane node:
#
#   ./run_experiments.sh 6h             # OB, then SN, then TS: first 6h of the Alibaba trace each
#   ./run_experiments.sh 6h OB          # just one app (or several: OB TS)
#   CONTROLLER=autothrottle ./run_experiments.sh 6h
#
# The SLO is P95 latency <= 300 ms; change with PERCENTILE and SLO. Other knobs: DELTA and ETA (default 0.2 and 16).
# Results go to results/<app>_<duration>_<controller>_<time>/.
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
  galileo-sigmoid) CONTROLLER_ARGS=(--cert_type gradient --delta "$DELTA" --eta "$ETA" --reward_type sigmoid) ;;
  autothrottle) CONTROLLER_ARGS=(--reward_type scaled) ;;
  *) die "unknown CONTROLLER $CONTROLLER (use galileo-shield, galileo-sigmoid or autothrottle)" ;;
esac

export KUBECONFIG=${KUBECONFIG:-$HOME/.kube/config}
kubectl get nodes > /dev/null || die "kubectl can't reach the cluster; run this on the control-plane node"
LEFTOVER=$(kubectl get deployments,hpa -o name; kubectl get vpa -o name 2> /dev/null || true)
[[ -z $LEFTOVER ]] || die "the default namespace is in use; delete these first:"$'\n'"$LEFTOVER"
! (exec 3<> /dev/tcp/127.0.0.1/50051) 2> /dev/null || die "port 50051 is in use (another Galileo run?)"
NODE_IP=$(kubectl get nodes -l node-role.kubernetes.io/control-plane \
  -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')

if [[ ! -e venv/.ready ]]; then
  echo ">>> Installing Python dependencies (first run only)"
  # An activated venv can hold a "python3.10" that is really another version, so check.
  PYTHON=""
  for p in $(type -ap python3.10); do
    if [[ $("$p" -V 2>&1) == "Python 3.10."* ]]; then PYTHON=$p; break; fi
  done
  rm -rf venv
  "${PYTHON:-python3.10-not-found}" -m venv venv || die "install Python 3.10 first: sudo apt install -y python3.10 python3.10-venv"
  venv/bin/pip install -q -r requirements.txt
  touch venv/.ready
fi
export PATH=$PWD/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONWARNINGS=ignore GALILEO_CGROUP_AGENT=1
for d in client controller-helpers; do
  (cd $d && python -m grpc_tools.protoc -I=. --python_out=. --grpc_python_out=. protos/collector.proto)
done

PIDS=() MANIFEST=""
stop_app() {
  local pid i
  for pid in "${PIDS[@]}"; do kill -- "-$pid" 2> /dev/null || true; done
  for pid in "${PIDS[@]}"; do
    for i in {1..20}; do kill -0 -- "-$pid" 2> /dev/null || break; sleep 0.5; done
    kill -9 -- "-$pid" 2> /dev/null || true
  done
  PIDS=()
  [[ -z $MANIFEST ]] || { echo ">>> Deleting the app"; kubectl delete -f "$MANIFEST" --ignore-not-found > /dev/null || true; }
  MANIFEST=""
}
cleanup() {
  trap - EXIT
  stop_app
  kubectl -n kube-system delete daemonset,configmap galileo-cgroup-agent --ignore-not-found > /dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP

echo ">>> Starting the per-node CPU agent"
kubectl -n kube-system create configmap galileo-cgroup-agent --from-file=scripts/cgroup-agent/agent.py \
  --dry-run=client -o yaml | kubectl apply -f - > /dev/null
kubectl apply -f scripts/cgroup-agent/daemonset.yaml > /dev/null
kubectl -n kube-system rollout status daemonset galileo-cgroup-agent --timeout=5m > /dev/null || die "the CPU agent did not start"

run_app() {
  local name=$1 app settle path=/ out i
  # Settling times match the data_collector.py of each app.
  case $name in
    OB) app=boutique settle=60 ;;
    SN) app=social settle=60 ;;
    TS) app=teastore settle=240 path=/tools.descartes.teastore.webui/ ;;
  esac
  out=$PWD/results/${name}_${DURATION}_${CONTROLLER}_$(date +%m%d-%H%M)
  mkdir -p "$out/logs"
  echo ">>> $name: deploying (results: $out)"
  MANIFEST=$PWD/scripts/deployment/$app/manifest.yaml
  kubectl apply -f "$MANIFEST" > /dev/null
  kubectl wait --for=condition=Available deployment --all --timeout=15m > /dev/null || die "$name did not start"
  sleep "${SETTLE:-$settle}"
  for i in {1..6}; do
    ! curl -sf -o /dev/null --max-time 10 "http://$NODE_IP:32000$path" || break
    [[ $i != 6 ]] || die "$name does not answer on http://$NODE_IP:32000$path"
    sleep 5
  done
  python controller-helpers/cgroup_agent.py $app || die "CPU caps don't work on this cluster (see above)"

  echo ">>> $name: running $CONTROLLER for $DURATION (SLO: P$PERCENTILE <= $SLO ms), until about $(date -d "+$((SECONDS_TO_RUN + 100)) seconds" +%H:%M)"
  rm -f controller-helpers/current_grads.pkl client/request.log
  # Three spare minutes, so the load outlasts the controller, which starts after it.
  seq $((SECONDS_TO_RUN + 180)) | sed 's/.*/1/' > "$out/seconds.txt"
  # HOME: Galileo writes to ~/logs. One locust worker, like our other runs.
  (cd client && HOME=$out exec setsid python execute_workload.py "$out" locust_$app.py "http://$NODE_IP:32000" 1 1 "$out/seconds.txt" 0 0 1) > "$out/workload.out" 2>&1 &
  local load=$!
  PIDS+=($load)
  sleep 5
  (cd autoscaler && HOME=$out exec setsid python controller.py --logs_dir "$out/logs" --app $app --workload alibaba --workload_ip 127.0.0.1 \
    --duration $((SECONDS_TO_RUN + 60)) --slo "$SLO" --percentile "$PERCENTILE" "${CONTROLLER_ARGS[@]}") > "$out/controller.out" 2>&1 &
  local controller=$!
  PIDS+=($controller)
  if [[ $CONTROLLER == galileo-* ]]; then
    (cd controller-helpers && HOME=$out exec setsid python perturber.py --app $app --workload_ip 127.0.0.1) > "$out/perturber.out" 2>&1 &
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
  stop_app
  gzip -c client/request.log > "$out/request.log.gz" && rm -f client/request.log
  kubectl wait --for=delete pod --all --timeout=5m > /dev/null 2>&1 || true
  echo ">>> $name: done"
}

for app in "${APPS[@]}"; do run_app "$app"; done
echo "All done."
