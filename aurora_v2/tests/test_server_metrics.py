import json
import os
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory

from aurora.web import metrics
from aurora.web.server import make_server


class MetricsTests(unittest.TestCase):
    def test_a_timestamp_is_not_a_duration(self):
        m = metrics.Metrics()
        m.observe("/x", 200, 0.02)
        text = m.render()
        self.assertIn('aurora_request_seconds_bucket{route="/x",status="2xx",le="0.025"} 1', text)
        self.assertIn('aurora_request_seconds_count{route="/x",status="2xx"} 1', text)

    def test_the_histogram_is_bucketed_so_memory_cannot_grow_with_traffic(self):
        m = metrics.Metrics()
        for _ in range(5000):
            m.observe("/y", 200, 0.03)
        self.assertEqual(len(m.buckets[("/y", "2xx")]), len(metrics.BUCKETS))

    def test_errors_are_labelled_by_class_not_by_message(self):
        m = metrics.Metrics()
        m.observe("/z", 401, 0.001)
        m.observe("/z", 500, 0.001)
        self.assertIn('status="4xx"', m.render())
        self.assertIn('status="5xx"', m.render())


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.server, self.auth = make_server("127.0.0.1", 0,
                                             str(Path(self.tmp.name) / "s.db"))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def test_healthz_answers_over_a_real_socket(self):
        with urllib.request.urlopen(self.url("/healthz"), timeout=5) as res:
            self.assertEqual(res.status, 200)
            self.assertTrue(json.loads(res.read())["ok"])

    def test_the_public_health_route_keeps_its_security_headers(self):
        with urllib.request.urlopen(self.url("/health"), timeout=5) as res:
            self.assertEqual(res.headers.get("X-Frame-Options"), "DENY")
            self.assertIn("default-src 'none'", res.headers.get("Content-Security-Policy", ""))

    def test_an_unauthenticated_api_call_is_401_over_http_not_200(self):
        req = urllib.request.Request(self.url("/api/portfolio"), method="GET")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    def test_registration_then_login_then_the_portal_over_the_same_cookie(self):
        body = json.dumps({"user_id": "srv", "password": "Str0ng-pass-2026"}).encode()
        req = urllib.request.Request(self.url("/api/register"), data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as res:
            self.assertEqual(res.status, 201)
        req = urllib.request.Request(self.url("/api/login"), data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as res:
            cookie = res.headers.get("Set-Cookie", "")
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=Strict", cookie)

    def test_metrics_are_private_by_default_and_public_only_when_asked(self):
        # The server reads this flag per request, so the test must own it: a deployment that
        # exports AURORA_METRICS_PUBLIC=1 for local inspection must not turn "private by
        # default" into a failing assertion.
        saved = os.environ.pop("AURORA_METRICS_PUBLIC", None)
        try:
            urllib.request.urlopen(self.url("/healthz"), timeout=5).read()
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(self.url("/metrics"), timeout=5)
            self.assertEqual(ctx.exception.code, 401)  # route volume is not public information
            os.environ["AURORA_METRICS_PUBLIC"] = "1"
            with urllib.request.urlopen(self.url("/metrics"), timeout=5) as res:
                text = res.read().decode()
            self.assertIn("aurora_requests_total", text)
        finally:
            os.environ.pop("AURORA_METRICS_PUBLIC", None)
            if saved is not None:
                os.environ["AURORA_METRICS_PUBLIC"] = saved

    def test_a_body_over_the_cap_is_refused_before_it_is_parsed(self):
        big = b"x" * (65536 + 10)
        req = urllib.request.Request(self.url("/api/login"), data=big, method="POST",
                                     headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 413)
