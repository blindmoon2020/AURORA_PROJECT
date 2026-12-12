"""External uptime probe: tell a human when the service stops answering, and when it comes back.

Weakness W15 in the panel review is that nothing watches the platform from outside. A health
route that only the process itself calls proves nothing; this probe is meant to run from cron (or
another host) and shout when `/health` stops answering.

Two decisions keep it honest:

* The probe is injected. `step()` is a pure state machine over "did the last probe succeed", so
  the tests exercise the exact thresholds and the recovery path without opening a socket.
* The state lives in a small JSON file, because "three consecutive failures" is only meaningful
  across runs. The alert fires once when the threshold is crossed, not on every failed probe after
  it — an alerting channel that repeats itself gets muted, and a muted channel is no alerting.

    python3 scripts/uptime_check.py --once
    python3 scripts/uptime_check.py --once --url https://example.com/health --webhook $HOOK
"""
import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.monitoring import security_events as events

DEFAULT_URL = "http://127.0.0.1:8000/health"
DEFAULT_STATE = "journal/uptime_state.json"
DEFAULT_THRESHOLD = 3
RULE_DOWN = "uptime_down"
RULE_RECOVERED = "uptime_recovered"


def probe(url: str, timeout: float = 3.0) -> bool:
    """True when the route answers 2xx. The only function in this file that touches the network."""
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return 200 <= int(getattr(response, "status", 200)) < 300
    except Exception:      # noqa: BLE001 - any failure to answer is a failed probe
        return False


def load_state(path: str | Path) -> Dict[str, Any]:
    target = Path(path)
    if not target.exists():
        return {"consecutive_failures": 0, "alerting": False, "last_ts": None}
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {"consecutive_failures": 0, "alerting": False, "last_ts": None}
    return {"consecutive_failures": int(payload.get("consecutive_failures", 0)),
            "alerting": bool(payload.get("alerting", False)),
            "last_ts": payload.get("last_ts")}


def save_state(path: str | Path, state: Dict[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(state, ensure_ascii=False, sort_keys=True) + "\n",
                      encoding="utf-8")


def step(state: Dict[str, Any], ok: bool, now_ts: int,
         threshold: int = DEFAULT_THRESHOLD, url: str = "") -> Tuple[Dict[str, Any], List[events.Alert]]:
    """Advance the state machine one probe and return the alerts that transition produces."""
    failures = 0 if ok else int(state.get("consecutive_failures", 0)) + 1
    alerting = bool(state.get("alerting", False))
    alerts: List[events.Alert] = []

    if ok and alerting:
        alerts.append(events.Alert(
            rule=RULE_RECOVERED, severity="info", subject=url or "service", count=1,
            first_ts=now_ts, last_ts=now_ts,
            message="سرویس دوباره پاسخ می‌دهد؛ هشدار قطعی بسته شد"))
        alerting = False
    elif not ok and not alerting and failures >= threshold:
        alerts.append(events.Alert(
            rule=RULE_DOWN, severity="critical", subject=url or "service", count=failures,
            first_ts=now_ts, last_ts=now_ts,
            message=f"{failures} کاوش پیاپی بی‌پاسخ — سرویس از بیرون در دسترس نیست"))
        alerting = True

    return ({"consecutive_failures": failures, "alerting": alerting, "last_ts": int(now_ts)},
            alerts)


def run(url: str = DEFAULT_URL, state_path: str | Path = DEFAULT_STATE,
        threshold: int = DEFAULT_THRESHOLD, sinks: Sequence[events.Sink] = (),
        prober: Callable[[str], bool] = probe, now_ts: int | None = None) -> int:
    """One probe, one state transition, one delivery. Returns 1 only when a new alert went out."""
    state = load_state(state_path)
    ok = prober(url)
    new_state, alerts = step(state, ok, int(now_ts if now_ts is not None else time.time()),
                             threshold=threshold, url=url)
    save_state(state_path, new_state)
    if alerts:
        events.deliver(alerts, sinks)
        for alert in alerts:
            print(alert.line())
        return 1
    print(f"uptime ok={ok} consecutive_failures={new_state['consecutive_failures']} "
          f"alerting={new_state['alerting']}")
    return 0


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description="probe /health from outside and alert on failure")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--state", default=DEFAULT_STATE)
    parser.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD)
    parser.add_argument("--webhook", default="", help="optional URL; empty means file/console only")
    parser.add_argument("--once", action="store_true", help="probe once (the cron mode)")
    parser.add_argument("--interval", type=int, default=60, help="seconds between probes")
    args = parser.parse_args(list(argv[1:]))

    sinks: List[events.Sink] = [events.file_sink("journal/uptime_alerts.jsonl")]
    if args.webhook:
        sinks.append(events.webhook_sink(args.webhook))

    if args.once:
        return run(args.url, args.state, args.threshold, sinks)

    while True:
        run(args.url, args.state, args.threshold, sinks)
        time.sleep(max(1, args.interval))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
