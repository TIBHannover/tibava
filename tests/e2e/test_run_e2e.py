"""Offline-Tests fuer den E2E-Test selbst (keine Netzwerkzugriffe).

Ausfuehren:  python -m unittest discover -s tests/e2e -v
"""

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import config as cfg
import promql_checks as pc
import run_e2e
from sportvid_client import ApiError, SportvidClient


# --- Fakes --------------------------------------------------------------------

class FakeProm(pc.Prometheus):
    """Antwortet je nach Query-Inhalt; Default: Wert 5 (Last sichtbar)."""

    def __init__(self, up=None, values=None, fail=False):
        super().__init__("http://localhost:9090")
        # up: Target-Name -> Wert; None = keine Serie (Target fehlt ganz)
        self.up = up if up is not None else {t: 1 for t in cfg.PRECHECK_TARGETS}
        self.values = values or {}
        self.fail = fail
        self.queries = []

    def query(self, promql, at):
        self.queries.append(promql)
        if self.fail:
            raise pc.PrometheusError("connection refused")
        for name, selector in cfg.PRECHECK_TARGETS.items():
            if promql == pc.precheck_query(selector):
                v = self.up.get(name)
                return [] if v is None else [{"metric": {}, "value": [at, str(v)]}]
        for needle, value in self.values.items():
            if needle in promql:
                return [] if value is None else [{"metric": {}, "value": [at, str(value)]}]
        if "error" in promql or "failed" in promql or "5.." in promql or cfg.OOM_METRIC in promql:
            return [{"metric": {}, "value": [at, "0"]}]
        if "avg_over_time" in promql:  # Baseline
            return [{"metric": {}, "value": [at, "1"]}]
        return [{"metric": {}, "value": [at, "50"]}]


class FakeClient:
    # Default: alle Szenario-Plugins verfuegbar
    ALL_PLUGINS = sorted({s["plugin"] for specs in cfg.SCENARIOS.values() for s in specs})

    def __init__(self, plugin_status="DONE", start_error=None, available=ALL_PLUGINS):
        self.plugin_status = plugin_status
        self.start_error = start_error
        self.available = available
        self.started = []
        self.deleted = []
        self.server_errors = []

    def available_plugins(self):
        return self.available

    def upload_video(self, path, title, fields):
        return "vid1"

    def video_status(self, video_id):
        return "D"

    def start_plugin(self, plugin, video_id, parameters):
        if self.start_error and plugin == self.start_error:
            raise ApiError("plugin/run/new: validation_error Unknown plugin (HTTP 400)", 400)
        self.started.append((plugin, parameters))
        return f"run{len(self.started)}"

    def plugin_runs(self, video_id):
        return [{"id": f"run{i + 1}", "status": self.plugin_status} for i in range(len(self.started))]

    def delete_video(self, video_id):
        self.deleted.append(video_id)


def make_args(**kw):
    defaults = dict(video="clip.mp4", video_timeout=5, plugin_timeout=5, poll_interval=0,
                    settle=0, keep=False, grafana_url="http://localhost:3000")
    defaults.update(kw)
    return SimpleNamespace(**defaults)


class Clock:
    def __init__(self):
        self.t = 1_700_000_000.0

    def __call__(self):
        self.t += 30
        return self.t


def run(name, client, prom, **kw):
    return run_e2e.run_scenario(name, client, prom, make_args(**kw), sleep=lambda s: None, clock=Clock())


# --- Tests ----------------------------------------------------------------------

class GuardTests(unittest.TestCase):
    def test_prod_host_rejected(self):
        """Der E2E-Test laedt Videos hoch und loescht sie wieder: gegen Prod darf er nie laufen."""
        with self.assertRaises(SystemExit):
            run_e2e.check_targets("https://sportvid.dshs-koeln.de", "http://localhost:9090")

    def test_http_rejected(self):
        """Nur HTTPS: Login-Daten gehen nie unverschluesselt raus."""
        with self.assertRaises(SystemExit):
            run_e2e.check_targets("http://dev.sportvid.dshs-koeln.de", "http://localhost:9090")

    def test_remote_prometheus_rejected(self):
        """Prometheus nur ueber localhost (SSH-Tunnel), nie direkt ueber das Netz."""
        with self.assertRaises(SystemExit):
            run_e2e.check_targets("https://dev.sportvid.dshs-koeln.de", "http://172.20.5.25:9090")

    def test_dev_accepted(self):
        """Der Normalfall: Dev ueber HTTPS, Prometheus lokal."""
        run_e2e.check_targets("https://dev.sportvid.dshs-koeln.de", "http://127.0.0.1:9090")

    def test_dry_run_prod_rejected(self):
        """Auch ein Dry-Run gegen Prod bricht ab, bevor irgendetwas passiert."""
        with self.assertRaises(SystemExit):
            run_e2e.main(["--dry-run", "--base-url", "https://sportvid.dshs-koeln.de"])

    def test_foreign_connect_ip_rejected(self):
        """--connect-ip darf den Dev-Host nur auf eine lokale Adresse umbiegen."""
        with self.assertRaises(SystemExit):
            run_e2e.check_targets("https://dev.sportvid.dshs-koeln.de", "http://localhost:9090", "8.8.8.8")

    def test_local_connect_ip_accepted(self):
        run_e2e.check_targets("https://dev.sportvid.dshs-koeln.de", "http://localhost:9090", "127.0.0.1")


class VideoTests(unittest.TestCase):
    def test_video_per_scenario(self):
        """Jedes Szenario hat sein eigenes Testvideo."""
        args = SimpleNamespace(video=None)
        self.assertTrue(run_e2e.video_for("standard", args).endswith("e2e_clip.mp4"))
        self.assertTrue(run_e2e.video_for("plugins", args).endswith("e2e_clip_faces.mp4"))

    def test_video_override(self):
        """--video ersetzt das Szenario-Video."""
        self.assertEqual(run_e2e.video_for("plugins", SimpleNamespace(video="x.mp4")), "x.mp4")

    def test_tiny_file_rejected(self):
        """Ein LFS-Pointer oder eine abgebrochene Kopie wird erkannt, bevor ein kaputtes Video hochgeladen wird."""
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video:
            video.write(b"version https://git-lfs.github.com/spec/v1\n")
            video.flush()
            with self.assertRaises(SystemExit) as ctx:
                run_e2e.main(["--video", video.name])
        self.assertIn("unvollstaendig", str(ctx.exception))

    def test_video_dir_from_env(self):
        """E2E_VIDEO_DIR legt fest, wo die Testvideos auf dem Runner liegen."""
        old = os.environ.get("E2E_VIDEO_DIR")
        os.environ["E2E_VIDEO_DIR"] = "/opt/e2e-data"
        try:
            self.assertEqual(run_e2e.video_for("plugins", SimpleNamespace(video=None)),
                             "/opt/e2e-data/e2e_clip_faces.mp4")
        finally:
            if old is None:
                os.environ.pop("E2E_VIDEO_DIR")
            else:
                os.environ["E2E_VIDEO_DIR"] = old


class PinHostTests(unittest.TestCase):
    def test_only_target_host_redirected(self):
        """pin_host leitet nur den Dev-Host um; alle anderen Verbindungen bleiben unberuehrt."""
        import urllib3.util.connection as conn

        seen = []
        original = conn.create_connection
        conn.create_connection = lambda address, *a, **kw: seen.append(address)
        try:
            from sportvid_client import pin_host

            pin_host("dev.sportvid.dshs-koeln.de", "127.0.0.1")
            conn.create_connection(("dev.sportvid.dshs-koeln.de", 443))
            conn.create_connection(("github.com", 443))
        finally:
            conn.create_connection = original
        self.assertEqual(seen, [("127.0.0.1", 443), ("github.com", 443)])


class ScenarioTests(unittest.TestCase):
    def test_standard_pass_and_cleanup(self):
        """Standard-Szenario: nur object_tracker, PASS, und das Video wird danach geloescht."""
        client = FakeClient()
        res = run("standard", client, FakeProm())
        self.assertEqual(res.status, pc.PASS, res.errors)
        self.assertEqual([p for p, _ in client.started], ["object_tracker"])
        self.assertEqual(client.deleted, ["vid1"])

    def test_plugins_pass_tracker_run_id(self):
        """team_clustering bekommt die Run-ID des object_tracker, ohne die Szenario-Konfiguration zu veraendern."""
        client = FakeClient()
        res = run("plugins", client, FakeProm())
        self.assertEqual(res.status, pc.PASS, res.errors)
        started = dict(client.started)
        self.assertEqual(list(started), ["object_tracker", "team_clustering"])
        # PluginRun-ID des object_tracker (run1) geht an team_clustering
        self.assertEqual(started["team_clustering"]["object_tracker_id"], "run1")
        # Config-Objekt darf nicht mutiert werden
        self.assertNotIn("object_tracker_id", cfg.TEAM_CLUSTERING["parameters"])

    def test_unavailable_plugin_inconclusive_without_upload(self):
        """Fehlt ein Plugin im Katalog, ist das Ergebnis INCONCLUSIVE, und es wird gar nicht erst hochgeladen."""
        client = FakeClient(available=["thumbnail", "object_tracker"])
        res = run("plugins", client, FakeProm())
        self.assertEqual(res.status, run_e2e.INCONCLUSIVE)
        self.assertIsNone(res.video_id)
        self.assertEqual(client.started, [])
        self.assertTrue(any("team_clustering" in e for e in res.errors))

    def test_unknown_catalogue_still_runs(self):
        """plugin/available = null (Backend erreicht den Analyser nicht): kein Vorcheck, der Lauf geht weiter."""
        res = run("standard", FakeClient(available=None), FakeProm())
        self.assertEqual(res.status, pc.PASS, res.errors)

    def test_ray_app_checks_per_scenario(self):
        """Fuer jedes Plugin des Szenarios gibt es einen Check, dass seine Ray-Application Requests bekam."""
        res = run("plugins", FakeClient(), FakeProm())
        names = [c["name"] for c in res.checks]
        self.assertIn("Ray Serve Requests object_tracker", names)
        self.assertIn("Ray Serve Requests team_clustering", names)

    def test_plugin_app_without_requests_fails(self):
        """Lief der Upload, aber object_tracker bekam keinen Request, ist das ein FAIL."""
        prom = FakeProm(values={'application="object_tracker"': 0})
        res = run("standard", FakeClient(), prom)
        self.assertEqual(res.status, pc.FAIL)
        self.assertIn("Check fehlgeschlagen: Ray Serve Requests object_tracker", res.errors)

    def test_missing_target_inconclusive_without_upload(self):
        """Ein Scrape-Target ist DOWN: ohne Metriken laesst sich nichts pruefen, also INCONCLUSIVE ohne Upload."""
        client = FakeClient()
        up = {t: 1 for t in cfg.PRECHECK_TARGETS}
        up["inference_ray_dev"] = 0
        res = run("standard", client, FakeProm(up=up))
        self.assertEqual(res.status, run_e2e.INCONCLUSIVE)
        self.assertEqual(client.started, [])
        self.assertIsNone(res.video_id)

    def test_absent_target_inconclusive(self):
        """Keine up-Serie (z.B. falsches job-Label) zaehlt wie DOWN."""
        up = {t: 1 for t in cfg.PRECHECK_TARGETS}
        up["inference_ray_dev"] = None
        res = run("standard", FakeClient(), FakeProm(up=up))
        self.assertEqual(res.status, run_e2e.INCONCLUSIVE)
        self.assertTrue(any("inference_ray_dev" in e for e in res.errors))

    def test_prometheus_down_inconclusive(self):
        """Ohne Prometheus ist kein Urteil moeglich: INCONCLUSIVE, nicht FAIL."""
        res = run("standard", FakeClient(), FakeProm(fail=True))
        self.assertEqual(res.status, run_e2e.INCONCLUSIVE)

    def test_plugin_error_fails_but_cleans_up(self):
        """Ein Plugin-Run endet in ERROR: FAIL, und das Video wird trotzdem geloescht."""
        client = FakeClient(plugin_status="ERROR")
        res = run("standard", client, FakeProm())
        self.assertEqual(res.status, pc.FAIL)
        self.assertEqual(client.deleted, ["vid1"])

    def test_unknown_plugin_fails_but_cleans_up(self):
        """Das Backend lehnt den Run ab: FAIL mit der Fehlermeldung, Video trotzdem geloescht."""
        client = FakeClient(start_error="team_clustering")
        res = run("plugins", client, FakeProm())
        self.assertEqual(res.status, pc.FAIL)
        self.assertTrue(any("Unknown plugin" in e for e in res.errors))
        self.assertEqual(client.deleted, ["vid1"])

    def test_keep_skips_cleanup(self):
        """--keep laesst das Video zur Fehlersuche stehen."""
        client = FakeClient()
        run("standard", client, FakeProm(), keep=True)
        self.assertEqual(client.deleted, [])

    def test_no_ray_requests_fails(self):
        """Gar keine Ray-Requests im Zeitfenster: FAIL."""
        prom = FakeProm(values={"ray_serve_num_http_requests_total": None})
        res = run("standard", FakeClient(), prom)
        self.assertEqual(res.status, pc.FAIL)

    def test_server_errors_fail(self):
        """Ein 5xx des Backends waehrend des Laufs ist ein FAIL, auch wenn die Runs fertig wurden."""
        client = FakeClient()
        client.server_errors.append("video/get: HTTP 502")
        res = run("standard", client, FakeProm())
        self.assertEqual(res.status, pc.FAIL)


class CheckTests(unittest.TestCase):
    def results(self, prom):
        return {r.name: r for r in pc.run_checks(prom, pc.default_checks(), 1000.0, 1400.0)}

    def test_queries_rendered(self):
        """Alle Platzhalter der PromQL-Vorlagen sind ersetzt; Zeitfenster und Baseline-Fenster stimmen."""
        prom = FakeProm()
        self.results(prom)
        for q in prom.queries:
            self.assertNotIn("{w}", q)
            self.assertNotIn("{{", q)
        self.assertTrue(any('sum(increase(ray_serve_num_http_requests_total{environment="dev"}[400s]))' in q
                            for q in prom.queries))
        # Baseline-Fenster = BASELINE_WINDOW
        self.assertTrue(any(f"[{cfg.BASELINE_WINDOW}s" in q and "avg_over_time" in q for q in prom.queries))

    def test_empty_error_counter_counts_as_zero(self):
        """Ein Fehler-Counter ohne Serie (noch nie ein Fehler) ist 0, kein fehlender Wert."""
        prom = FakeProm(values={"ray_serve_num_http_error_requests_total": None})
        r = self.results(prom)["Ray Serve HTTP-Fehler"]
        self.assertEqual(r.status, pc.PASS)
        self.assertIn("als 0 gewertet", r.note)

    def test_errors_fail(self):
        """Fehlgeschlagene Celery-Tasks im Zeitfenster: FAIL."""
        prom = FakeProm(values={"celery_task_failed_total": 2})
        self.assertEqual(self.results(prom)["Celery Tasks fehlgeschlagen"].status, pc.FAIL)

    def test_gpu_below_baseline_only_warns(self):
        """GPU-Auslastung unter der Baseline ist nur ein WARN: die GPU ist mit Prod geteilt, ihre Auslastung also kein sicheres Signal."""
        prom = FakeProm(values={"max_over_time(ray_node_gpus_utilization": 5})
        self.assertEqual(self.results(prom)["GPU-Auslastung (Ray)"].status, pc.WARN)

    def test_gpu_saturated_baseline_noted(self):
        """War die GPU schon vorher ausgelastet, sagt der Vergleich wenig; das steht in der Notiz."""
        prom = FakeProm(values={"avg_over_time(ray_node_gpus_utilization": 95})
        r = self.results(prom)["GPU-Auslastung (Ray)"]
        self.assertIn("gesaettigt", r.note)

    def test_oom_kill_fails(self):
        # seit 2026-11-12 verifiziert -> harter Check
        """OOM-Kills auf Dev im Zeitfenster: FAIL."""
        prom = FakeProm(values={cfg.OOM_METRIC: 3})
        self.assertEqual(self.results(prom)["OOM-Kills dev (cAdvisor)"].status, pc.FAIL)

    def test_generic_ray_requests_only_warns(self):
        # allgemeiner Zaehler ist nur weich, der Nachweis laeuft je Application
        prom = FakeProm(values={"ray_serve_num_http_requests_total{environment": None})
        self.assertEqual(self.results(prom)["Ray Serve HTTP-Requests"].status, pc.WARN)

    def test_ray_app_query_rendered(self):
        """Ein Plugin, das in mehreren Szenario-Schritten vorkommt, wird nur einmal abgefragt."""
        prom = FakeProm()
        pc.run_checks(prom, pc.default_checks(["object_tracker", "object_tracker"]), 1000.0, 1400.0)
        sel = 'ray_serve_num_http_requests_total{environment="dev",application="object_tracker"}'
        self.assertEqual(len([q for q in prom.queries if sel in q]), 1)  # Duplikate entfernt

    def test_counter_born_in_window_counted(self):
        # 2026-11-19: erster Aufruf nach Ray-Neustart -> Serie entsteht erst im Lauf,
        # increase() allein liefert 0. Der zweite Summand zaehlt neue Serien voll.
        q = pc.window_increase('x_total{a="b"}').replace("{w}", "400")
        self.assertEqual(
            q,
            '(sum(increase(x_total{a="b"}[400s])) or vector(0))'
            ' + (sum(x_total{a="b"} unless x_total{a="b"} offset 400s) or vector(0))',
        )

    def test_all_counter_checks_catch_new_series(self):
        # Gerade Fehler-Counter entstehen erst mit dem ersten Fehler
        for c in pc.default_checks(["object_tracker"]):
            if "increase(" in c.query:
                self.assertIn(" unless ", c.query, c.name)


class ReportTests(unittest.TestCase):
    def test_reports_written_and_overall(self):
        """report.md und report.json werden geschrieben; ein FAIL in einem Szenario macht das Gesamtergebnis FAIL."""
        a = run("standard", FakeClient(), FakeProm())
        b = run("plugins", FakeClient(plugin_status="ERROR"), FakeProm())
        # In GitHub Actions (tests.yml) ist GITHUB_STEP_SUMMARY gesetzt. Ohne das Entfernen
        # landete dieser Fake-Report (FAIL, Jahr 2023, Werte 50) in der Job-Summary von
        # "tests" und sah aus wie ein echter E2E-Lauf (2026-11-19).
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ):
            os.environ.pop("GITHUB_STEP_SUMMARY", None)
            overall = run_e2e.write_reports([a, b], d)
            self.assertEqual(overall, pc.FAIL)
            md = open(os.path.join(d, "report.md"), encoding="utf-8").read()
            self.assertIn("Szenario `plugins`: **FAIL**", md)
            self.assertIn("/d/rayServeDashboard?from=", md)
            self.assertTrue(os.path.isfile(os.path.join(d, "report.json")))


# --- Client gegen Fake-Session ------------------------------------------------

class FakeResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.headers = {}
        self.cookies = {}
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(("GET", url, kw))
        if url.endswith("/user/csrf"):
            self.cookies["csrftoken"] = "tok"
        return self.responses.pop(0)

    def post(self, url, **kw):
        self.calls.append(("POST", url, kw))
        return self.responses.pop(0)


class ClientTests(unittest.TestCase):
    def test_login_sends_csrf_and_referer(self):
        """Login wie der Browser: erst das CSRF-Cookie holen, dann Token und Referer mitschicken (Django prueft beides bei HTTPS)."""
        s = FakeSession([FakeResponse(200, {"status": "ok"}), FakeResponse(200, {"status": "ok"})])
        c = SportvidClient("https://dev.sportvid.dshs-koeln.de", session=s)
        c.login("u", "p")
        method, url, kw = s.calls[1]
        self.assertEqual(url, "https://dev.sportvid.dshs-koeln.de/api/user/login")
        self.assertEqual(kw["headers"]["X-CSRFToken"], "tok")
        self.assertEqual(s.headers["Referer"], "https://dev.sportvid.dshs-koeln.de/")

    def test_5xx_tracked_and_raised(self):
        """Ein 5xx wird gemerkt (fuer test_server_errors_fail) und als ApiError geworfen."""
        s = FakeSession([FakeResponse(502, None)])
        c = SportvidClient("https://dev.sportvid.dshs-koeln.de", session=s)
        with self.assertRaises(ApiError):
            c.video_status("x")
        self.assertEqual(len(c.server_errors), 1)

    def test_basic_auth_set_on_session(self):
        """Dev liegt hinter nginx-Basic-Auth; die Zugangsdaten gehen mit jeder Anfrage mit."""
        s = FakeSession([])
        SportvidClient("https://dev.sportvid.dshs-koeln.de", session=s, basic_auth=("nginx", "pw"))
        self.assertEqual(s.auth, ("nginx", "pw"))

    def test_missing_basic_auth_aborts(self):
        """Ohne E2E_BASIC_USER bricht der Test sofort mit einer klaren Meldung ab, statt an einem 401 zu scheitern."""
        env = {"E2E_USER": "u", "E2E_PASSWORD": "p"}
        old = {k: os.environ.pop(k, None) for k in ("E2E_BASIC_USER", "E2E_BASIC_PASSWORD")}
        os.environ.update(env)
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp4") as video:
                video.write(b"x" * 2048)
                video.flush()
                with self.assertRaises(SystemExit) as ctx:
                    run_e2e.main(["--video", video.name])
            self.assertIn("E2E_BASIC_USER", str(ctx.exception))
        finally:
            for k in env:
                os.environ.pop(k, None)
            os.environ.update({k: v for k, v in old.items() if v is not None})

    def test_network_error_becomes_api_error(self):
        """Netzwerkfehler werden zu ApiError mit verstaendlicher Meldung."""
        import requests

        class DownSession(FakeSession):
            def get(self, url, **kw):
                raise requests.ConnectionError("timed out")

        c = SportvidClient("https://dev.sportvid.dshs-koeln.de", session=DownSession([]))
        with self.assertRaises(ApiError) as ctx:
            c.video_status("x")
        self.assertIn("Verbindungsfehler", str(ctx.exception))

    def test_plugin_params_sent_as_dict(self):
        """Plugin-Parameter gehen als JSON-Objekt raus, nicht als String."""
        s = FakeSession([FakeResponse(200, {"status": "ok", "plugin_run_id": "r1"})])
        c = SportvidClient("https://dev.sportvid.dshs-koeln.de", session=s)
        self.assertEqual(c.start_plugin("object_tracker", "v", {"fps": 10}), "r1")
        import json
        sent = json.loads(s.calls[0][2]["data"])
        self.assertEqual(sent["parameters"], {"fps": 10})

    def test_available_plugins(self):
        """plugin/available: eine Liste, oder None, wenn das Backend den Katalog nicht kennt."""
        s = FakeSession([FakeResponse(200, {"status": "ok", "plugins": ["object_tracker"]}),
                         FakeResponse(200, {"status": "ok", "plugins": None})])
        c = SportvidClient("https://dev.sportvid.dshs-koeln.de", session=s)
        self.assertEqual(c.available_plugins(), ["object_tracker"])
        self.assertIsNone(c.available_plugins())
        self.assertTrue(s.calls[0][1].endswith("/api/plugin/available"))


if __name__ == "__main__":
    unittest.main()
