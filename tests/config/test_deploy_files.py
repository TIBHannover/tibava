"""The Ray Serve configs, compose files and analyser config agree with each other and with the plugins."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
RAY = ROOT / "inference_ray"

# Ray plugins switched off on purpose in a server config
DISABLED = {}


def ray_plugins():
    """Names registered with @AnalyserPluginManager.export (read from the source: importing needs torch)."""
    names = set()
    for path in (RAY / "src" / "inference_ray").rglob("*.py"):
        names |= set(re.findall(r'AnalyserPluginManager\.export\("([^"]+)"\)', path.read_text()))
    return names


def ray_config(name):
    return yaml.safe_load((RAY / name).read_text())


def applications(name):
    return {app["args"]["model"] for app in ray_config(name)["applications"]}


def dotenv():
    return dict(line.split("=", 1) for line in (ROOT / ".env").read_text().splitlines() if "=" in line and not line.startswith("#"))


RAY_CONFIGS = ["deploy.yml", "deploy.cuda.yml", "deploy.dev.yml", "deploy.prod.yml"]


@pytest.mark.parametrize("name", RAY_CONFIGS)
def test_every_application_is_a_registered_plugin(name):
    """Every deployed application names a plugin that exists (no typo, no removed plugin)."""
    assert applications(name) <= ray_plugins()


@pytest.mark.parametrize("name", RAY_CONFIGS)
def test_every_application_is_named_and_routed_after_its_plugin(name):
    """The analyser calls a plugin at /<plugin name>, so name, model and route prefix must agree."""
    for app in ray_config(name)["applications"]:
        assert app["name"] == app["args"]["model"] and app["route_prefix"] == f"/{app['name']}"


def test_local_configs_deploy_the_same_plugins():
    """The CPU and the GPU local stack offer the same plugins."""
    assert applications("deploy.yml") == applications("deploy.cuda.yml")


@pytest.mark.parametrize("name", ["deploy.dev.yml", "deploy.prod.yml"])
def test_servers_deploy_every_local_plugin(name):
    """A plugin added to the local configs must be added to the server configs too."""
    missing = applications("deploy.cuda.yml") - applications(name) - DISABLED.get(name, set())
    assert not missing, f"{name} lacks {sorted(missing)}"


# Generic building blocks kept without a deployment (plugin cleanup, 2026-11-17): model-free plugins on
# generic data types (scalars, embeddings, clusters, video/audio). Deploy one before a task uses it.
GENERIC_UNDEPLOYED_TASKS = {"aggregate_scalar", "invert_scalar"}
GENERIC_UNUSED_RAY_PLUGINS = {
    "aggregate_list_scalar_per_time", "aggregate_scalar_per_time", "cluster_size_filter", "clustering", "cosine_similarity", "dbscanclustering",
    "min_max_norm", "scalar_threshold", "timeline_video_sampler", "video_to_audio", "video_to_video",
}


def backend_tasks():
    import backend.tasks  # noqa: F401  (registers the plugins)
    from backend.plugin_manager import PluginManager

    return dict(PluginManager._plugins)


@pytest.mark.django_db
def test_every_backend_plugin_can_run_on_the_local_stack():
    """A task whose Ray plugins are not deployed is never offered; it must not pile up unnoticed again."""
    deployed = applications("deploy.cuda.yml")
    undeployed = {name for name, cls in backend_tasks().items()
                  if not set(getattr(cls, "ray_plugins", ())) <= deployed}
    assert undeployed == GENERIC_UNDEPLOYED_TASKS


@pytest.mark.django_db
def test_every_ray_plugin_is_used_by_a_backend_plugin():
    """Guard: Ray plugins no task calls must be listed in GENERIC_UNUSED_RAY_PLUGINS on purpose."""
    used = {name for cls in backend_tasks().values() for name in getattr(cls, "ray_plugins", ())}
    assert ray_plugins() - used == GENERIC_UNUSED_RAY_PLUGINS


def test_local_stack_ray_port():
    """Both local Ray configs listen on the port the analyser is told in .env."""
    port = int(dotenv()["INFERENCE_RAY_PORT"])
    assert ray_config("deploy.yml")["http_options"]["port"] == port
    assert ray_config("deploy.cuda.yml")["http_options"]["port"] == port


def server_services(env):
    return yaml.safe_load((ROOT / f"docker-compose.{env}.yml").read_text())["services"]


@pytest.mark.parametrize("env, port", [("dev", 8001), ("prod", 8000)])
def test_server_stack_uses_its_own_ray_config_and_port(env, port):
    """Each server stack starts its own Ray config, and its analyser calls that config's port."""
    services = server_services(env)
    assert f"/app/inference_ray/deploy.{env}.yml" in str(services["inference_ray"]["command"])
    assert f"INFERENCE_RAY_PORT={port}" in [e.split(" ")[0] for e in services["analyser"]["environment"]]
    assert ray_config(f"deploy.{env}.yml")["http_options"]["port"] == port


@pytest.mark.parametrize("env", ["dev", "prod"])
def test_every_server_service_reads_its_env_file_and_configures_logging(env):
    """Every service of a server stack reads that stack's env file and sets its log options."""
    for name, service in server_services(env).items():
        assert f"/opt/deploy/.env.{env}" in service.get("env_file", [f"/opt/deploy/.env.{env}"]), name
        assert "logging" in service, name


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.cuda.yml",
                                  "docker-compose.dev.yml", "docker-compose.prod.yml"])
def test_containers_never_build_packages_at_startup(name):
    """The images install the workspace; a sync at startup makes every container build the
    packages in the shared bind-mounted sources at once, and they break each other's build/ dirs."""
    for service, config in yaml.safe_load((ROOT / name).read_text())["services"].items():
        command = config.get("command") or ""
        command = " ".join(command) if isinstance(command, list) else command
        runs = re.findall(r"\buv run\b[^\n&|;]*", re.sub(r"\s+", " ", command).replace("uv run", "\nuv run"))
        for run in runs:
            assert "--no-sync" in run and "--no-editable" not in run, f"{service}: {run}"


def test_images_install_the_workspace():
    """The images must contain the workspace packages, since containers never sync at startup (above)."""
    assert "--no-install-workspace" not in (ROOT / "Dockerfile").read_text()
    assert "--no-install-workspace" not in (RAY / "Dockerfile").read_text()


def test_analyser_config_only_uses_variables_from_the_env_file():
    """Every ${VAR} in analyser/config.yml is defined in .env."""
    text = "\n".join(l for l in (ROOT / "analyser" / "config.yml").read_text().splitlines() if not l.lstrip().startswith("#"))
    assert set(re.findall(r"\$\{(\w+)\}", text)) <= set(dotenv())


COMPOSE_FILES = ["docker-compose.yml", "docker-compose.cuda.yml", "docker-compose.dev.yml", "docker-compose.prod.yml"]


@pytest.mark.parametrize("name", COMPOSE_FILES)
def test_every_stack_runs_one_beat_for_the_scheduled_tasks(name):
    """CELERY_BEAT_SCHEDULE does nothing without a beat process; it runs the workers' image and mounts."""
    services = yaml.safe_load((ROOT / name).read_text())["services"]
    beat, worker = services["celery-beat"], services["celery-io"]
    assert "beat" in beat["command"] and "worker" not in beat["command"]
    # the schedule file must be writable: the image's working dir is a read-only bind mount for some users
    assert "--schedule=/tmp/celerybeat-schedule" in beat["command"] and "/tmp" in beat["tmpfs"]
    for key in ("image", "volumes", "env_file", "secrets", "working_dir"):
        assert beat[key] == worker[key], key


@pytest.mark.parametrize("env", ["dev", "prod"])
def test_server_valkey_keeps_the_queue_across_restarts(env):
    """Without it, `manage.sh … down` empties the broker and QUEUED runs wait forever."""
    valkey = yaml.safe_load((ROOT / f"docker-compose.{env}.yml").read_text())["services"]["valkey"]
    command = valkey["command"]
    assert command[command.index("--appendonly") + 1] == "yes"
    assert command[command.index("--dir") + 1] == "/data"
    assert "${DATA_PATH}/valkey:/data" in valkey["volumes"]
