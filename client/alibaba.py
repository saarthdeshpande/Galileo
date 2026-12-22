"""Runs an app's own locustfile.py (byte-identical to the parent project's) under Galileo.

<app>/locustfile.py replays <app>/alibaba_workload/*.csv itself, so the RPS values in rps.txt are ignored:
only its length (seconds) is used, as the run time. User counts match the parent project's data_collector.py."""
import glob
import importlib.util
import json
import logging
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import locust.stats
from locust import LoadTestShape, events

locust.stats.CONSOLE_STATS_INTERVAL_SEC = 180
locust.stats.HISTORY_STATS_INTERVAL_SEC = 60
locust.stats.CSV_STATS_INTERVAL_SEC = 60
locust.stats.CSV_STATS_FLUSH_INTERVAL_SEC = 60
locust.stats.CURRENT_RESPONSE_TIME_PERCENTILE_WINDOW = 60
locust.stats.PERCENTILES_TO_REPORT = [0.50, 0.90, 0.95, 0.99, 0.999, 1.0]

USERS = {"boutique": (100, 1), "social": (1000, 100), "teastore": (100, 1)}  # app: (users, spawn rate)
OB_TYPES = {("GET", "/"): "index", ("POST", "/setCurrency"): "setCurrency", ("POST", "/cart"): "addToCart",
            ("GET", "/cart"): "viewCart", ("POST", "/cart/checkout"): "checkout"}


def request_type(method, name):
    if name.startswith("/product/"):
        return "browseProduct"
    return OB_TYPES.get((method, name), name)  # SN and TS already name requests by type


request_log_file = open("request.log", "a")
sock = None
sock_lock = threading.Lock()  # sendall may yield mid-line to another user


@events.init_command_line_parser.add_listener
def _(parser):
    parser.add_argument("--use-proxy", help="Use topfull proxy", default=False)


@events.test_start.add_listener
def connect(environment, **kwargs):
    """Open this process's connection to execute_workload.py's latency collector."""
    global sock
    if environment.parsed_options.use_proxy:
        raise SystemExit("--use-proxy (admission control) is not supported with the Alibaba locustfiles")
    for _ in range(20):
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect("/tmp/locust_log.sock")
            sock = s
            return
        except OSError as e:
            logging.warning("Failed to connect to UNIX socket: %s", e)
            time.sleep(0.5)
    logging.error("No UNIX socket: latencies only go to request.log")


@events.request.add_listener
def on_request(name, response_time, exception=None, **kwargs):
    line = json.dumps({
        "time": time.time(),
        "latency": response_time,
        "context": {"type": request_type(kwargs["request_type"], name)},
        "failed": "True" if exception else "False",
    }) + "\n"
    request_log_file.write(line)
    if sock:
        try:
            with sock_lock:
                sock.sendall(line.encode())
        except OSError as e:
            logging.error("Failed to send log to UNIX socket: %s", e)


def load(app):
    """The app's locustfile contents plus a load shape, for the locust entry file's globals()."""
    here = Path(__file__).resolve().parent / app
    spec = importlib.util.spec_from_file_location("app_locustfile", str(here / "locustfile.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.glob = SimpleNamespace(glob=lambda pattern: glob.glob(str(here / pattern)))  # this app's CSVs, from any cwd
    module.periodic_rps_writer = lambda: None  # the parent project's logging; would write into our rps.txt

    seconds = len(Path("rps.txt").read_text().splitlines())

    class AlibabaShape(LoadTestShape):
        def tick(self):
            return USERS[app] if self.get_run_time() < seconds else None

    return dict(vars(module), AlibabaShape=AlibabaShape)
