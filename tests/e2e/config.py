"""Zentrale Konfiguration fuer den E2E-Test gegen sportvid **dev**.

Alles, was umgebungs- oder versionsabhaengig ist (Hostnamen, Metrik-/Container-
Namen, Plugin-Parameter, Schwellwerte), steht hier gebuendelt. Werte mit
"UNVERIFIED" waeren aus Code/Dashboards abgeleitet, aber noch nicht gegen die
echte Prometheus-Instanz auf sportvid01 geprueft.
"""

# --- Ziel-Guard -------------------------------------------------------------
# Der Test darf ausschliesslich gegen dev laufen (geteilter Host/GPU mit prod,
# siehe Servermonitoring docs/e2e-tests.md). run_e2e.py bricht hart ab, wenn
# --base-url auf einen anderen Host zeigt.
ALLOWED_APP_HOSTS = {"dev.sportvid.dshs-koeln.de"}
DEFAULT_BASE_URL = "https://dev.sportvid.dshs-koeln.de"

# Prometheus ist auf sportvid01 nur an 127.0.0.1:9090 gebunden - der Test
# laeuft deshalb auf dem Self-Hosted-Runner und fragt lokal ab.
ALLOWED_PROM_HOSTS = {"localhost", "127.0.0.1"}
DEFAULT_PROM_URL = "http://localhost:9090"

# Grafana ist nicht oeffentlich; Links im Report setzen einen SSH-Tunnel
# (localhost:3000) voraus.
DEFAULT_GRAFANA_URL = "http://localhost:3000"
GRAFANA_DASHBOARDS = {
    "Ray Serve": "rayServeDashboard",
    "Ray Default": "rayDefaultDashboard",
    "cAdvisor Container": "cadvisorContainerResources",
    "SportVid App-Metriken": "sportvidAppMetrics",
}

# --- Testlaeufe -------------------------------------------------------------
# Nur Plugins, deren Ray-Plugins auf dev deployt sind. Felder je Plugin: tests/e2e/README.md (Konfiguration).
OBJECT_TRACKER = {
    "plugin": "object_tracker",
    # detector/tracker wie Frontend-Default; fps 10 (Server-Default) statt Video-fps drittelt Laufzeit und GPU-Last.
    "parameters": {"fps": 10, "detector": "yolox_sportsmot", "tracker": "bytetrack"},
    "ray_apps": ["object_tracker"],
}
TEAM_CLUSTERING = {
    "plugin": "team_clustering",
    # Server-Defaults (KMEANS, K=3, 2 Teams), siehe serializers/team_clustering.py.
    # Braucht die Tracklets (TYPE_BBOXES) eines object_tracker-Runs.
    "parameters": {},
    "ray_apps": ["team_clustering"],
    "needs": {"object_tracker_id": "object_tracker"},
}

SCENARIOS = {
    # Lauf A: Upload (HLS) + Spieler-Tracking (GPU)
    "standard": [OBJECT_TRACKER],
    # Lauf B: Tracking, danach Team-Zuordnung auf dessen Ergebnis (nacheinander)
    "plugins": [OBJECT_TRACKER, TEAM_CLUSTERING],
}

# Testvideo je Szenario, aus E2E_VIDEO_DIR (nicht im Repo, siehe tests/e2e/README.md, Testvideo).
SCENARIO_VIDEOS = {
    "standard": "e2e_clip.mp4",
    "plugins": "e2e_clip_faces.mp4",
}

UPLOAD_FIELDS = {"sport": "soccer"}

# --- Timeouts / Timing (Sekunden) --------------------------------------------
VIDEO_TIMEOUT = 10 * 60
PLUGIN_TIMEOUT = 20 * 60
POLL_INTERVAL = 10
# Scrape-Intervall ist 15s - nach Abschluss warten, bis Prometheus die letzten
# Werte sicher eingesammelt hat.
SCRAPE_SETTLE = 60
BASELINE_WINDOW = 5 * 60

# --- Prometheus-Labels/Namen --------------------------------------------------
ENV_LABEL = 'environment="dev"'
# cAdvisor-Containernamen der dev-Umgebung; PromQL-Regex sind voll verankert, die Namen muessen exakt passen.
DEV_CONTAINER_REGEX = "analyser_dev|inference_ray_dev|celery-gpu_dev"
# OOM-Kills der dev-Container laut cAdvisor (Ray exportiert keinen Eviction-Counter, tests/e2e/README.md, Konfiguration).
OOM_METRIC = "container_oom_events_total"

# Vorcheck: jedes Target muss UP sein (min(up) == 1), sonst INCONCLUSIVE. Ray setzt job="ray", daher der
# Filter ueber das environment-Label (tests/e2e/README.md, Konfiguration).
PRECHECK_TARGETS = {
    "inference_ray_dev": 'up{environment="dev",job=~"ray|inference_ray_dev"}',
    "sportvid_backend_dev": 'up{job="sportvid_backend_dev"}',
    "sportvid_celery_dev": 'up{job="sportvid_celery_dev"}',
    "cadvisor": 'up{job="cadvisor"}',
}

# --- Hairpin-Workaround (tests/e2e/README.md, Konfiguration) -----------------------------------
DEFAULT_CONNECT_IP = "127.0.0.1"
ALLOWED_CONNECT_IPS = {"127.0.0.1", "172.20.5.25"}

# Mindestanstieg gegenueber Baseline, damit "Last sichtbar" als erfuellt gilt.
GPU_UTIL_MIN_DELTA = 20.0  # Prozentpunkte
GPU_BASELINE_SATURATED = 80.0  # darueber ist der Vergleich nicht aussagekraeftig
CPU_MIN_DELTA_CORES = 0.2
