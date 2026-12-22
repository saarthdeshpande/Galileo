from locust import HttpUser, LoadTestShape, task, events
import locust.stats
import random
import logging
import time
import json
import socket

from pathlib import Path

locust.stats.CONSOLE_STATS_INTERVAL_SEC = 180
locust.stats.HISTORY_STATS_INTERVAL_SEC = 60
locust.stats.CSV_STATS_INTERVAL_SEC = 60
locust.stats.CSV_STATS_FLUSH_INTERVAL_SEC = 60
locust.stats.CURRENT_RESPONSE_TIME_PERCENTILE_WINDOW = 60
locust.stats.PERCENTILES_TO_REPORT = [0.50, 0.90, 0.95, 0.99, 0.999, 1.0]

random.seed(time.time())
logging.basicConfig(level=logging.INFO)

# TeaStore. Request types must match appl_graphs.teastore["request_types"]["by_type"];
# the mix follows the parent project's workload (cola/locustfiles/ts_cola.py).
BASE = "/tools.descartes.teastore.webui"
CATEGORY_IDS = list(range(2, 8))   # 6 tea categories
PRODUCT_IDS = list(range(7, 43))   # ~36 products

mean_iat = 1  # seconds

request_log_file = open("request.log", "a")


@events.init_command_line_parser.add_listener
def _(parser):
    parser.add_argument(
        '--use-proxy',
        help="Use topfull proxy",
        default=False
    )


def elapsed_ms(response):
    # TeaStore actions answer with a 302; count every hop, not just the final page.
    hops = list(getattr(response, "history", [])) + [response]
    return sum(r.elapsed.total_seconds() for r in hops) * 1000


class TeaStoreUser(HttpUser):
    # return wait time in second
    def wait_time(self):
        global mean_iat
        return random.expovariate(lambd=1 / mean_iat)

    def on_start(self):
        if self.environment.parsed_options.use_proxy:
            self.client.proxies = {"http": "http://10.10.1.1:8090"}
            self.client.verify = False

        # Create UNIX socket once per user, with retry loop
        max_retries = 20
        retry_delay = 0.5  # seconds
        self.sock = None
        for attempt in range(1, max_retries + 1):
            try:
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.connect("/tmp/locust_log.sock")
                break
            except Exception as e:
                logging.warning(f"Attempt {attempt}: Failed to connect to UNIX socket: {e}")
                self.sock = None
                time.sleep(retry_delay)

        if self.sock is None:
            logging.error(f"Failed to connect to UNIX socket after {max_retries} attempts.")

        self._send("GET", f"{BASE}/", "index")
        self._send("POST", f"{BASE}/loginAction", "login", data={"username": "user1", "password": "password"})

    def on_stop(self):
        # Close UNIX socket on user stop
        if self.sock:
            try:
                self.sock.close()
            except Exception as e:
                logging.error(f"Failed to close UNIX socket: {e}")

    def log_request(self, response_time, context, exception=None):
        log_data = json.dumps({
            "time": time.time(),
            "latency": response_time,
            "context": context,
            "failed": "True" if exception else "False",
        }) + "\n"

        # Also log to local file for backup
        request_log_file.write(log_data)

        if self.sock:
            try:
                self.sock.sendall(log_data.encode())
            except Exception as e:
                logging.error(f"Failed to send log to UNIX socket: {e}")
        else:
            logging.error("No UNIX socket available for logging.")

    def _send(self, method, path, req_type, **kwargs):
        try:
            response = self.client.request(method, path, name=req_type, context={"type": req_type}, **kwargs)
            self.log_request(elapsed_ms(response), {"type": req_type})
        except Exception as e:
            self.log_request(None, {"type": req_type}, exception=e)

    @task(10)
    def index(self):
        self._send("GET", f"{BASE}/", "index")

    @task(30)
    def browse_category(self):
        self._send("GET", f"{BASE}/category?category={random.choice(CATEGORY_IDS)}&page=1", "browseCategory")

    @task(20)
    def view_product(self):
        self._send("GET", f"{BASE}/product?id={random.choice(PRODUCT_IDS)}", "viewProduct")

    @task(30)
    def add_to_cart(self):
        self._send("POST", f"{BASE}/cartAction?productid={random.choice(PRODUCT_IDS)}&addToCart=Add+to+Cart", "addToCart")

    @task(20)
    def view_cart(self):
        self._send("GET", f"{BASE}/cart", "viewCart")

    @task(10)
    def checkout(self):
        self._send("POST", f"{BASE}/cartAction", "checkout", data={"checkout": "Proceed to Checkout"})
        self._send("POST", f"{BASE}/cartAction", "checkout_confirm", data={"confirm": "Confirm"})


RPS = list(map(int, Path("rps.txt").read_text().splitlines()))


class CustomShape(LoadTestShape):
    time_limit = len(RPS)
    spawn_rate = 100

    def tick(self):
        run_time = self.get_run_time()
        if run_time < self.time_limit:
            user_count = RPS[int(run_time)]
            return (user_count, self.spawn_rate)
        return None
