"""Prometheus metrics, adopted from AURORA-CAPITAL- and fixed.

Their version appended ``time.time()`` to a list called ``http_duration_seconds``: a timestamp
is not a duration, the list grew without bound, and ``render`` never printed it. A monitoring
endpoint that lies is worse than none, because the dashboard shows a flat green line while the
server is on fire.

Here latency is recorded as elapsed seconds into fixed buckets, the series are labelled by
route and status class, and nothing grows without a cap.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Dict, Tuple

BUCKETS: Tuple[float, ...] = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

_LOCK = threading.Lock()


@dataclass
class Metrics:
    requests: Dict[Tuple[str, str], int] = field(default_factory=dict)
    buckets: Dict[Tuple[str, str], list] = field(default_factory=dict)
    total_seconds: Dict[Tuple[str, str], float] = field(default_factory=dict)

    def observe(self, route: str, status: int, seconds: float) -> None:
        """One request: route label, status class, elapsed seconds."""
        label = (route, f"{status // 100}xx")
        with _LOCK:
            self.requests[label] = self.requests.get(label, 0) + 1
            self.total_seconds[label] = self.total_seconds.get(label, 0.0) + max(seconds, 0.0)
            counts = self.buckets.setdefault(label, [0] * len(BUCKETS))
            for i, edge in enumerate(BUCKETS):
                if seconds <= edge:
                    counts[i] += 1

    def render(self) -> str:
        """Prometheus text exposition format."""
        with _LOCK:
            out = ["# HELP aurora_requests_total HTTP requests by route and status class",
                   "# TYPE aurora_requests_total counter"]
            for (route, cls), n in sorted(self.requests.items()):
                out.append(f'aurora_requests_total{{route="{route}",status="{cls}"}} {n}')
            out += ["# HELP aurora_request_seconds Request latency",
                    "# TYPE aurora_request_seconds histogram"]
            for (route, cls), counts in sorted(self.buckets.items()):
                running = 0
                for edge, c in zip(BUCKETS, counts):
                    running += c
                    out.append(f'aurora_request_seconds_bucket{{route="{route}",status="{cls}",'
                               f'le="{edge}"}} {running}')
                total = self.requests[(route, cls)]
                out.append(f'aurora_request_seconds_bucket{{route="{route}",status="{cls}",'
                           f'le="+Inf"}} {total}')
                out.append(f'aurora_request_seconds_sum{{route="{route}",status="{cls}"}} '
                           f'{self.total_seconds[(route, cls)]:.6f}')
                out.append(f'aurora_request_seconds_count{{route="{route}",status="{cls}"}} {total}')
            return "\n".join(out) + "\n"


METRICS = Metrics()


class timed:
    """Context manager: record elapsed seconds for one route and status."""

    def __init__(self, route: str) -> None:
        self.route = route
        self.status = 500

    def __enter__(self) -> "timed":
        self.started = time.perf_counter()
        return self

    def __exit__(self, *exc: object) -> bool:
        METRICS.observe(self.route, self.status, time.perf_counter() - self.started)
        return False
