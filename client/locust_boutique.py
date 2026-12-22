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

# Online Boutique v0.10.3. Request types must match
# appl_graphs.online_boutique["request_types"]["by_type"]; the mix follows the
# parent project's workload (cola/locustfiles/ob_cola.py).
PRODUCT_IDS = [
    "OLJCESPC7Z", "66VCHSJNUP", "1YMWWN1N4O", "L9ECAV7KIM",
    "2ZYFJ3GM2N", "0PUK6V6EV0", "LS4PSXUNUM", "9SIQT8TOJO",
    "6E92ZMYYFZ",
]
CURRENCIES = ["USD", "EUR", "GBP", "CAD", "JPY"]
CHECKOUT_FORM = {
    "email": "someone@example.com",
    "street_address": "1600 Amphitheatre Parkway",
    "zip_code": "94043",
    "city": "Mountain View",
    "state": "CA",
    "country": "US",
    "credit_card_number": "4432801561520454",
    "credit_card_expiration_month": "1",
    "credit_card_expiration_year": "2030",
    "credit_card_cvv": "672",
}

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
    # POSTs here answer with a 302; count every hop, not just the final page.
    hops = list(getattr(response, "history", [])) + [response]
    return sum(r.elapsed.total_seconds() for r in hops) * 1000


class OnlineBoutiqueUser(HttpUser):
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

    @task(15)
    def index(self):
        self._send("GET", "/", "index")

    @task(10)
    def set_currency(self):
        self._send("POST", "/setCurrency", "setCurrency", data={"currency_code": random.choice(CURRENCIES)})

    @task(30)
    def browse_product(self):
        self._send("GET", "/product/" + random.choice(PRODUCT_IDS), "browseProduct")

    @task(20)
    def add_to_cart(self):
        self._send("POST", "/cart", "addToCart", data={"product_id": random.choice(PRODUCT_IDS), "quantity": 1})

    @task(8)
    def view_cart(self):
        self._send("GET", "/cart", "viewCart")

    @task(4)
    def checkout(self):
        self._send("POST", "/cart/checkout", "checkout", data=CHECKOUT_FORM)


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
