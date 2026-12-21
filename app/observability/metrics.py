"""Opt-in, per-worker Prometheus exposition for the bounded chat surface."""

from pathlib import Path
from threading import Lock
from time import process_time

from starlette.responses import Response

from app.security.policies import Action

BUCKETS = (
    0.00025,
    0.0005,
    0.001,
    0.002,
    0.004,
    0.008,
    0.016,
    0.032,
    0.064,
    0.128,
    0.256,
    0.512,
    1,
    2,
    5,
    10,
)
PREFIX = "securellm_"


def resident_bytes():
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


class Metrics:
    def __init__(self, provider=None, local=False):
        self.provider = provider
        self.local = (
            dict.fromkeys(
                (
                    "stop",
                    "length",
                    "model_not_ready",
                    "runtime_untrusted",
                    "model_busy",
                    "model_unavailable",
                    "invalid_request",
                    "model_error",
                    "model_timeout",
                    "cancelled",
                    "client_disconnected",
                ),
                0,
            )
            if local
            else {}
        )
        self.lock = Lock()
        self.active = 0
        self.responses = dict.fromkeys(("2xx", "3xx", "4xx", "5xx", "aborted"), 0)
        self.buckets = dict.fromkeys(BUCKETS, 0)
        self.seconds = 0.0
        self.hits = {
            (stage, engine, action): 0
            for stage in ("INPUT", "OUTPUT")
            for engine, action in (
                ("native", Action.MASK),
                ("native", Action.BLOCK),
                ("nemo", Action.BLOCK),
            )
        }

    def decision(self, stage: str, engine: str, action: Action) -> None:
        key = stage, engine, action
        if key in self.hits:
            with self.lock:
                self.hits[key] += 1

    def local_call(self, outcome: str) -> None:
        with self.lock:
            if outcome in self.local:
                self.local[outcome] += 1

    def start(self) -> None:
        with self.lock:
            self.active += 1

    def finish(self, status: int | None, elapsed: float) -> None:
        group = f"{status // 100}xx" if status is not None else "aborted"
        with self.lock:
            self.active -= 1
            self.responses[group if group in self.responses else "aborted"] += 1
            self.seconds += elapsed
            for bound in BUCKETS:
                if elapsed <= bound:
                    self.buckets[bound] += 1

    def scrape(
        self, runtime: str = "", *, shared=None, balances=None, backlog=None
    ) -> Response:
        with self.lock:
            responses = self.responses.copy()
            active = self.active
            buckets = self.buckets.copy()
            seconds = self.seconds
            hits = self.hits.copy()
            local = self.local.copy()
        count = sum(responses.values())
        lines = []

        def family(key, kind, description):
            name = PREFIX + key
            lines.extend([f"# HELP {name} {description}", f"# TYPE {name} {kind}"])
            return name

        req = family("requests_total", "counter", "Chat requests by response class.")
        lines.extend(f'{req}{{result="{r}"}} {n}' for r, n in responses.items())
        inflight = family("in_flight", "gauge", "Active chat requests.")
        lines.append(f"{inflight} {active}")
        hist = family("request_duration_seconds", "histogram", "Chat ASGI wall time.")
        lines.extend(f'{hist}_bucket{{le="{b}"}} {n}' for b, n in buckets.items())
        lines.extend(
            [
                f'{hist}_bucket{{le="+Inf"}} {count}',
                f"{hist}_count {count}",
                f"{hist}_sum {seconds}",
            ]
        )
        policy = family("policy_hits_total", "counter", "Mask or block decisions by stage.")
        for (stage, engine, action), n in hits.items():
            labels = f'stage="{stage}",engine="{engine}",action="{action}"'
            lines.append(f"{policy}{{{labels}}} {n}")
        if shared is not None:
            name = family("shared_quota_up", "gauge", "Redis quota snapshot available.")
            lines.append(f"{name} {int(balances is not None)}")
            if backlog is not None:
                name = family("shared_quota_outstanding", "gauge", "Sent and review tickets.")
                lines.append(f"{name} {backlog}")
            name = family("shared_quota_events_total", "counter", "Worker quota transitions.")
            for outcome in (
                "admitted",
                "limited",
                "duplicate",
                "unavailable",
                "reserve",
                "dispatch",
                "settle",
                "cancel",
                "replayed",
                "conflict",
                "exhausted",
                "expired",
            ):
                lines.append(f'{name}{{outcome="{outcome}"}} {shared.events[outcome]}')
        cpu = family("process_cpu_seconds_total", "counter", "Worker CPU seconds.")
        lines.append(f"{cpu} {process_time()}")
        rss = resident_bytes()
        if rss is not None:
            mem = family("process_resident_memory_bytes", "gauge", "Worker RSS on Linux.")
            lines.append(f"{mem} {rss}")
        if local:
            calls = family(
                "local_inference_total", "counter", "Local calls before output checks."
            )
            lines.extend(f'{calls}{{outcome="{k}"}} {v}' for k, v in local.items())
        if runtime:
            lines.append(runtime)
        if self.provider is not None:
            lines.extend(self.provider.exposition(balances))
        return Response(
            "\n".join(lines) + "\n", media_type="text/plain; version=0.0.4; charset=utf-8"
        )
