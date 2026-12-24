"""The logging half of our apps' data_collector.py (functions copied from Online Boutique's).

    python data_collector.py <app> <seconds>    writes cpu_memory_/<service>.txt
"""
import json
import logging
import os
import sys
import threading
import time

from kubernetes import client, config

import appl_graphs
from cgroup_agent import get_current_alloc

logging.basicConfig(level=logging.INFO)

app, duration = sys.argv[1:]
microservices = {"boutique": appl_graphs.online_boutique, "teastore": appl_graphs.teastore,
                 "social": appl_graphs.social_network}[app]["services"]
label = "run" if app == "teastore" else "app"
namespace = os.environ["NAMESPACE"]

config.load_kube_config()
# Shared by all threads, reuse connections
core_api = client.CoreV1Api()
metrics_api = client.CustomObjectsApi()


def parse_quantity(quantity):
    """
    Parse kubernetes resource quantity to raw value.
    m -> milli (values / 1000)
    Ki -> 1024
    Mi -> 1024^2
    Gi -> 1024^3
    """
    if not quantity:
        return 0

    # Handle millicores
    if quantity.endswith('m'):
        return int(quantity[:-1])

    # Handle limits (bytes)
    multipliers = {
        'k': 1000,
        'M': 1000 ** 2,
        'G': 1000 ** 3,
        'Ki': 1024,
        'Mi': 1024 ** 2,
        'Gi': 1024 ** 3,
        'Ti': 1024 ** 4
    }

    for suffix, multiplier in multipliers.items():
        if quantity.endswith(suffix):
            return int(float(quantity[:-len(suffix)]) * multiplier)

    # Plain integer
    return int(quantity)


def to_millicores(quantity):
    """CPU quantity ("250m", "1", "1.5", "123456n") -> millicores."""
    quantity = str(quantity)
    scale = {'n': 1e-6, 'u': 1e-3, 'm': 1}.get(quantity[-1])
    return float(quantity[:-1]) * scale if scale else float(quantity) * 1000


def get_k8s_metrics(microservice):
    """
    One sample, parsed by utils.parse_vpa_output: the CPU and memory requests
    currently applied to the service's pod (what VPA has allocated), averaged
    over running pods and excluding sidecars, plus actual usage (metrics API):
      NAME CPU MEM CPU_USAGE MEM_USAGE AGE
    CPU in millicores ("m"), memory in Mi; "-" means no running pod/no metrics.
    """
    age = "<none>"
    try:
        # _preload_content=False: raw JSON, skips building model objects
        res = core_api.list_namespaced_pod(namespace, label_selector=f"{label}={microservice}",
                                           _preload_content=False, _request_timeout=5).data
    except Exception as e:
        logging.warning(f"Could not list pods for {microservice}: {e}")
        res = None

    cpu_req, mem_req, req_pods = 0, 0, 0
    if res:
        for pod in json.loads(res).get("items", []):
            if pod.get("status", {}).get("phase") != "Running":
                continue
            req_pods += 1
            # With in-place resize, status holds the requests actually applied;
            # spec holds the desired ones (they differ while a resize is pending)
            applied = {cs["name"]: (cs.get("resources") or {}).get("requests")
                       for cs in pod.get("status", {}).get("containerStatuses", []) or []}
            for c in pod["spec"]["containers"]:
                if c["name"] == "istio-proxy":
                    continue
                rq = applied.get(c["name"]) or (c.get("resources") or {}).get("requests") or {}
                cpu_req += to_millicores(rq.get("cpu", 0))
                mem_req += parse_quantity(rq.get("memory", "0"))

    # Galileo caps CPU in the pod's cgroup, not its spec: log the cap (us per 100 ms) as the request
    cap = get_current_alloc(microservice)
    cpu = f"{cap // 100}m" if cap >= 0 else "-"
    mem = f"{int(mem_req / req_pods / 1024 ** 2)}Mi" if req_pods else "-"

    try:
        pods = metrics_api.list_namespaced_custom_object(
            "metrics.k8s.io", "v1beta1", namespace, "pods",
            label_selector=f"{label}={microservice}", _request_timeout=5)["items"]
    except Exception as e:
        logging.warning(f"No usage metrics for {microservice}: {e}")
        pods = []
    usage = [c["usage"] for p in pods for c in p["containers"] if c["name"] != "istio-proxy"]
    cpu_use = f"{int(sum(to_millicores(u['cpu']) for u in usage) / len(pods))}m" if pods else "-"
    mem_use = f"{int(sum(parse_quantity(u['memory']) for u in usage) / len(pods) / 1024 ** 2)}Mi" if pods else "-"
    return f"{microservice} {cpu} {mem} {cpu_use} {mem_use} {age}"


def record_vpa_numbers(microservice, metric, duration):
    start_time = time.time()
    duration_in_seconds = int(duration)
    output_filename = f"{metric}/{microservice}.txt"

    try:
        with open(output_filename, "w") as vpa_output_file:
            # Current (applied) allocation per sample; see get_k8s_metrics
            vpa_output_file.write("NAME CPU MEM CPU_USAGE MEM_USAGE AGE\n")
            while time.time() - start_time < duration_in_seconds:
                line = get_k8s_metrics(microservice)

                if line:
                    if line.endswith("<none>"):
                        elapsed = int(time.time() - start_time)
                        m, s = divmod(elapsed, 60)
                        computed_age = f"{m}m{s}s" if m else f"{s}s"
                        line = line[:-len("<none>")] + computed_age
                    vpa_output_file.write(line)
                    vpa_output_file.write("\n")
                    vpa_output_file.flush()

                time.sleep(15)

        if os.path.exists(output_filename) and os.stat(output_filename).st_size == 0:
            os.remove(output_filename)
            logging.info(f"Removed empty file for {microservice}")

        logging.info(f"Completed VPA monitoring for {microservice}")
    except Exception as e:
        logging.error(f"Error monitoring VPA for {microservice}: {str(e)}")


if __name__ == "__main__":
    for microservice in microservices:
        threading.Thread(target=record_vpa_numbers, args=(microservice, "cpu_memory_", duration)).start()
