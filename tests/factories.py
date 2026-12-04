"""Small builders for the rows most tests need, and for running a plugin task. Keyword arguments override any
field."""
from backend.models import PluginRun, SportVidUser, Video

PASSWORD = "Correct-Horse-Battery-42"


def make_user(username="alice", role="user", **fields):
    user = SportVidUser.objects.create_user(username, f"{username}@example.org", PASSWORD)
    user.role = role
    for name, value in fields.items():
        setattr(user, name, value)
    user.save()
    return user


def make_video(owner, **fields):
    fields = {"name": "video", "ext": ".mp4", "duration": 10.0, "fps": 25.0, "width": 1920, "height": 1080, **fields}
    return Video.objects.create(owner=owner, **fields)


def make_run(video, type="object_tracker", status=PluginRun.STATUS_QUEUED, **fields):
    return PluginRun.objects.create(video=video, type=type, status=status, **fields)


def run_payload(run, parameters=None, plugin=None):
    """The Celery payload of run_plugin for ``run``, as PluginManager.run enqueues it."""
    return {
        "plugin": plugin or run.type,
        "parameters": parameters or {},
        "video": str(run.video.id),
        "user": str(run.video.owner.id),
        "plugin_run": str(run.id),
        "dry_run": False,
    }


def run_plugin_now(video, plugin, parameters=None):
    """Create a QUEUED run of ``plugin`` and execute its task in this process (no Celery); returns the run as the
    task left it."""
    from backend.plugin_manager import run_plugin

    run = make_run(video, type=plugin)
    run_plugin(run_payload(run, parameters))
    run.refresh_from_db()
    return run
