"""Reads and caps pod CPU through the node's cgroup v2 tree. Runs on every node (daemonset.yaml).

GET /<pod uid>          -> "<nr_throttled> <usage_usec> <nr_periods> <quota>"
PUT /<pod uid>/<quota>  -> writes the quota (us per period) to the pod's cpu.max
"""
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.environ.get("CGROUP_ROOT", "/sys/fs/cgroup")


def pod_dir(uid):
    if not re.fullmatch(r"[0-9a-f-]{32,36}", uid):
        raise FileNotFoundError(uid)
    u = uid.replace("-", "_")
    for path in (
        # systemd cgroup driver (kubeadm's default), then cgroupfs
        f"kubepods.slice/kubepods-burstable.slice/kubepods-burstable-pod{u}.slice",
        f"kubepods.slice/kubepods-besteffort.slice/kubepods-besteffort-pod{u}.slice",
        f"kubepods.slice/kubepods-pod{u}.slice",
        f"kubepods/burstable/pod{uid}",
        f"kubepods/besteffort/pod{uid}",
        f"kubepods/pod{uid}",
    ):
        if os.path.isdir(f"{ROOT}/{path}"):
            return f"{ROOT}/{path}"
    raise FileNotFoundError(uid)


def read(path):
    with open(path) as f:
        return f.read()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def reply(self, code, text):
        body = text.encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_pod(self, quota=None):
        try:
            parts = self.path.strip("/").split("/")
            d = pod_dir(parts[0])
            if self.command == "PUT":
                period = read(f"{d}/cpu.max").split()[1]
                with open(f"{d}/cpu.max", "w") as f:
                    f.write(f"{int(parts[1])} {period}")
            stat = dict(line.split() for line in read(f"{d}/cpu.stat").splitlines())
            quota = read(f"{d}/cpu.max").split()[0]
            self.reply(200, f"{stat.get('nr_throttled', 0)} {stat['usage_usec']} {stat.get('nr_periods', 0)} {quota}")
        except FileNotFoundError as e:
            self.reply(404, str(e))
        except Exception as e:
            self.reply(500, repr(e))

    do_GET = do_PUT = handle_pod

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("", 8080), Handler).serve_forever()
