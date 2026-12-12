"""Every threshold is tested from both sides, and no test opens a socket: the poster and the
prober are injected, so the alerting path is exercised for real without touching the network.
"""
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

from aurora.monitoring import security_events as ev

ROOT = Path(__file__).resolve().parents[1]
NOW = 1_800_000_000


def record(name, ts=NOW - 10, **extra):
    payload = {"event": name, "ts": ts}
    payload.update(extra)
    return payload


def _uptime_script():
    spec = importlib.util.spec_from_file_location("uptime_script", ROOT / "scripts/uptime_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FailedLoginTests(unittest.TestCase):
    def test_four_failures_are_below_the_threshold(self):
        rows = [record("login_failed", user="ali") for _ in range(4)]
        self.assertEqual(ev.evaluate(rows, NOW), [])

    def test_five_failures_for_one_subject_fire_once_with_the_count(self):
        rows = [record("login_failed", user="ali") for _ in range(5)]
        alerts = ev.evaluate(rows, NOW)
        self.assertEqual(len(alerts), 1)
        self.assertEqual((alerts[0].rule, alerts[0].severity, alerts[0].count),
                         (ev.RULE_FAILED_LOGINS, "warning", 5))
        self.assertEqual(alerts[0].subject, "ali")

    def test_failures_for_different_subjects_do_not_add_up(self):
        rows = [record("login_failed", user=f"user{i}") for i in range(5)]
        self.assertEqual(ev.evaluate(rows, NOW), [])

    def test_records_outside_the_window_are_ignored(self):
        rows = [record("login_failed", ts=NOW - 1000, user="ali") for _ in range(5)]
        self.assertEqual(ev.evaluate(rows, NOW, window_seconds=900), [])

    def test_a_record_from_the_future_does_not_fire_early(self):
        rows = [record("login_failed", ts=NOW + 5, user="ali") for _ in range(5)]
        self.assertEqual(ev.evaluate(rows, NOW), [])

    def test_six_failures_are_still_one_alert(self):
        rows = [record("login_failed", user="ali") for _ in range(6)]
        alerts = ev.evaluate(rows, NOW)
        self.assertEqual((len(alerts), alerts[0].count), (1, 6))


class SingleRecordRulesTests(unittest.TestCase):
    def test_a_lockout_is_critical_immediately(self):
        alerts = ev.evaluate([record("account_locked", user="ali")], NOW)
        self.assertEqual([(a.rule, a.severity) for a in alerts],
                         [(ev.RULE_LOCKOUT, "critical")])

    def test_disabling_the_second_factor_is_critical(self):
        alerts = ev.evaluate([record("mfa_disabled", user="ali")], NOW)
        self.assertEqual([a.rule for a in alerts], [ev.RULE_MFA_DISABLED])

    def test_a_vault_failure_is_critical(self):
        alerts = ev.evaluate([ev.vault_fail_closed_record("no cryptography", ts=NOW)], NOW)
        self.assertEqual([a.rule for a in alerts], [ev.RULE_VAULT_FAIL_CLOSED])

    def test_a_broken_audit_chain_is_critical(self):
        alerts = ev.evaluate([ev.chain_break_record(42, ts=NOW)], NOW)
        self.assertEqual([(a.rule, a.severity) for a in alerts],
                         [(ev.RULE_AUDIT_CHAIN_BREAK, "critical")])

    def test_rate_limit_needs_three_from_one_address(self):
        two = [record("rate_limited", ip="1.2.3.4") for _ in range(2)]
        three = two + [record("rate_limited", ip="1.2.3.4")]
        self.assertEqual(ev.evaluate(two, NOW), [])
        alerts = ev.evaluate(three, NOW)
        self.assertEqual([(a.rule, a.severity, a.count) for a in alerts],
                         [(ev.RULE_RATE_LIMIT, "info", 3)])

    def test_unknown_events_are_ignored(self):
        self.assertEqual(ev.evaluate([record("page_viewed", user="ali")], NOW), [])


class OrderingTests(unittest.TestCase):
    def test_the_most_serious_alert_comes_first_and_the_order_is_stable(self):
        rows = [record("login_failed", user="ali") for _ in range(5)]
        rows += [record("account_locked", user="sara"), record("mfa_disabled", user="reza")]
        first = ev.evaluate(rows, NOW)
        second = ev.evaluate(rows, NOW)
        self.assertEqual(first, second)
        self.assertEqual(first[0].severity, "critical")


class SinkTests(unittest.TestCase):
    def test_the_file_sink_writes_jsonl_that_round_trips(self):
        alerts = ev.evaluate([record("account_locked", user="ali")], NOW)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "alerts.jsonl"
            ev.deliver(alerts, [ev.file_sink(path)])
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["rule"], ev.RULE_LOCKOUT)
        self.assertEqual(rows[0]["subject"], "ali")

    def test_the_webhook_posts_one_payload_per_alert(self):
        calls = []
        sink = ev.webhook_sink("https://hooks.example/x", poster=lambda url, body: calls.append((url, body)))
        alerts = ev.evaluate([record("account_locked", user="ali")], NOW)
        self.assertEqual(ev.deliver(alerts, [sink]), 1)
        self.assertEqual(calls[0][0], "https://hooks.example/x")
        self.assertEqual(calls[0][1]["rule"], ev.RULE_LOCKOUT)

    def test_an_unconfigured_webhook_is_silent_and_does_not_raise(self):
        calls = []
        sink = ev.webhook_sink("", poster=lambda url, body: calls.append(url))
        ev.deliver(ev.evaluate([record("account_locked", user="ali")], NOW), [sink])
        self.assertEqual(calls, [])

    def test_one_broken_transport_does_not_stop_the_others(self):
        alerts = ev.evaluate([record("account_locked", user="ali")], NOW)

        def broken(_alert):
            raise RuntimeError("webhook down")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "alerts.jsonl"
            delivered = ev.deliver(alerts, [broken, ev.file_sink(path)])
            self.assertEqual(delivered, 1)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)


class UptimeStateTests(unittest.TestCase):
    def setUp(self):
        self.script = _uptime_script()
        self.state = {"consecutive_failures": 0, "alerting": False, "last_ts": None}

    def test_two_failures_are_quiet_and_the_third_alerts_once(self):
        state, alerts = self.script.step(self.state, False, NOW, threshold=3)
        self.assertEqual((state["consecutive_failures"], alerts), (1, []))
        state, alerts = self.script.step(state, False, NOW, threshold=3)
        self.assertEqual((state["consecutive_failures"], alerts), (2, []))
        state, alerts = self.script.step(state, False, NOW, threshold=3)
        self.assertEqual(len(alerts), 1)
        self.assertEqual((alerts[0].rule, alerts[0].severity), ("uptime_down", "critical"))
        self.assertTrue(state["alerting"])

    def test_a_fourth_failure_does_not_repeat_the_alert(self):
        state, _ = self.script.step(self.state, False, NOW, threshold=1)
        state, alerts = self.script.step(state, False, NOW, threshold=1)
        self.assertEqual(alerts, [])

    def test_recovery_alerts_once_and_resets_the_counter(self):
        state, _ = self.script.step(self.state, False, NOW, threshold=1)
        state, alerts = self.script.step(state, True, NOW, threshold=1)
        self.assertEqual([a.rule for a in alerts], ["uptime_recovered"])
        self.assertFalse(state["alerting"])
        self.assertEqual(state["consecutive_failures"], 0)
        state, alerts = self.script.step(state, True, NOW, threshold=1)
        self.assertEqual(alerts, [])

    def test_the_state_file_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            self.script.save_state(path, {"consecutive_failures": 2, "alerting": True, "last_ts": NOW})
            self.assertEqual(self.script.load_state(path),
                             {"consecutive_failures": 2, "alerting": True, "last_ts": NOW})

    def test_a_missing_or_corrupt_state_file_starts_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            self.assertEqual(self.script.load_state(path)["consecutive_failures"], 0)
            path.write_text("not json", encoding="utf-8")
            self.assertEqual(self.script.load_state(path)["alerting"], False)

    def test_run_delivers_through_the_sinks_and_writes_the_state(self):
        sent = []
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state.json"
            for _ in range(3):
                code = self.script.run(url="http://example.test/health", state_path=state_path,
                                       threshold=3, sinks=[sent.append],
                                       prober=lambda _url: False, now_ts=NOW)
            self.assertEqual(len(sent), 1)
            self.assertEqual(code, 1)
            self.assertTrue(json.loads(state_path.read_text())["alerting"])

    def test_a_healthy_probe_sends_nothing(self):
        sent = []
        with tempfile.TemporaryDirectory() as tmp:
            code = self.script.run(state_path=Path(tmp) / "state.json", sinks=[sent.append],
                                   prober=lambda _url: True, now_ts=NOW)
        self.assertEqual((code, sent), (0, []))


if __name__ == "__main__":
    unittest.main()
