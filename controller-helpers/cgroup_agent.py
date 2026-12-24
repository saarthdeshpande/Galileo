"""Drop-in replacements for common_utils' ssh-based CPU functions, using scripts/cgroup-agent.

    python cgroup_agent.py <app>    checks that every service's CPU can be read and capped
"""
import json
import os
import subprocess
import sys
import threading
import time

import requests

MAX_ALLOC = 800000  # what Galileo treats as "allocation 1.0"
REFRESH = 5  # seconds between pod list refreshes

_local = threading.local()
_lock = threading.Lock()
_urls = {}
_refreshed = float("-inf")


def _pods(*args):
    return json.loads(subprocess.check_output(["kubectl", "get", "pods", "-n", os.environ["NAMESPACE"], "-o", "json", *args], timeout=30))["items"]


def _pod_urls(service):
    """Agent URL of each running pod of the Deployment named `service`."""
    global _urls, _refreshed
    with _lock:
        if time.monotonic() - _refreshed > REFRESH:
            agents = {p["spec"]["nodeName"]: p["status"]["podIP"]
                      for p in _pods("-l", "app=galileo-cgroup-agent")
                      if p["status"].get("podIP")}
            urls = {}
            for p in _pods():
                owner = p["metadata"].get("ownerReferences", [{}])[0].get("name", "")
                if p["status"].get("phase") == "Running" and "deletionTimestamp" not in p["metadata"]:
                    urls.setdefault(owner.rsplit("-", 1)[0], []).append(
                        f"http://{agents[p['spec']['nodeName']]}:8080/{p['metadata']['uid']}")
            _urls, _refreshed = urls, time.monotonic()
        return _urls.get(service, [])


def _call(method, url):
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
        _local.session.trust_env = False
    r = _local.session.request(method, url, timeout=5)
    r.raise_for_status()
    return r.text.split()  # nr_throttled usage_usec nr_periods quota


def get_service_stats(service):
    try:
        return "\n".join("Stats: " + " ".join(_call("GET", u)[:3]) for u in _pod_urls(service))
    except Exception as e:
        print(f"############# Error getting stats for {service}: {e}")
        return ""


def get_current_alloc(service):
    try:
        quota = _call("GET", _pod_urls(service)[0])[3]
        return MAX_ALLOC if quota == "max" else int(quota)
    except Exception as e:
        print(f"############# Error getting current allocation for {service}: {e}")
        return -1


def change_resource_allocation(service, alloc):
    try:
        for url in _pod_urls(service):
            _call("PUT", f"{url}/{int(alloc)}")
    except Exception as e:
        print(f"############# Error changing resources for {service}: {e}")


def check(services):
    """Cap every service, read the caps back, and make sure its CPU use is visible."""
    bad = []
    for service in services:
        try:
            urls = _pod_urls(service)
            assert len(urls) == 1, f"{len(urls)} running pods, expected 1"
            _, usage, _, quota = _call("PUT", f"{urls[0]}/{MAX_ALLOC}")
            assert int(quota) == MAX_ALLOC, f"cap reads back as {quota}"
            assert int(usage) > 0, "pod cgroup shows no CPU use (containers are outside it)"
        except Exception as e:
            bad.append(f"{service}: {e}")
    return bad


if __name__ == "__main__":
    import appl_graphs

    graph = {"boutique": appl_graphs.online_boutique, "teastore": appl_graphs.teastore,
             "social": appl_graphs.social_network}[sys.argv[1]]
    problems = check(graph["services"])
    print("\n".join(problems) or f"CPU caps work for all {len(graph['services'])} services")
    sys.exit(bool(problems))
