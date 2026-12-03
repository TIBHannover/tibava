"""Server-sent-event fan-out from the celery workers to the gunicorn processes over valkey pub/sub, one channel per user. See docs/components/backend/plugin-runs.md (Live events)."""

import os
import json
import logging
import threading
import contextvars
from contextlib import contextmanager

from backend.log_context import log_event

logger = logging.getLogger(__name__)

CHANNEL_PREFIX = "sportvid:events"
CANCEL_CHANNEL_PREFIX = "sportvid:cancel"
STREAM_MAX_LIFETIME = 600.0
STREAM_KEEPALIVE_INTERVAL = 20.0

_client = None
_client_lock = threading.Lock()


def channel_for_user(user_id) -> str:
    return f"{CHANNEL_PREFIX}:{user_id}"


def get_client():
    """Lazy thread-safe valkey client, shared per process."""
    global _client
    if _client is not None:
        return _client
    with _client_lock:
        if _client is None:
            import valkey
            from django.conf import settings
            _client = valkey.Valkey(
                host=settings.VALKEY_HOST, port=settings.VALKEY_PORT,
                password=settings.VALKEY_PASSWORD, socket_keepalive=True,
            )
    return _client


def publish(user_id, payload: dict) -> None:
    """Publishes to channel_for_user(user_id) via Valkey. """
    if user_id is None:
        return
    try:
        from django.core.serializers.json import DjangoJSONEncoder

        get_client().publish(
            channel_for_user(user_id), json.dumps(payload, cls=DjangoJSONEncoder)
        )
    except Exception:
        logger.warning("Failed to publish event to user %s", user_id, exc_info=True)


def owner_id_for_video(video_id):
    """Video owner behind a plugin run, may be cached.
    This is hit on every progress tick.
    Tries cache first; on miss, queries DB.
    Finally caches the result on success.
    """
    if video_id is None:
        return None
    from django.core.cache import cache
    from backend.models import Video

    key = f"event_video_owner:{video_id}"
    try:
        owner_id = cache.get(key)
    except Exception:
        logger.debug("Owner cache lookup failed", exc_info=True)
        owner_id = None
    if owner_id is not None:
        return owner_id
    owner_id = (
        Video.objects.filter(id=video_id).values_list("owner_id", flat=True).first()
    )
    if owner_id is not None:
        try:
            cache.set(key, owner_id)
        except Exception:
            logger.debug("Owner cache write failed", exc_info=True)
    return owner_id


def publish_plugin_run(plugin_run) -> None:
    owner_id = owner_id_for_video(plugin_run.video_id)
    if owner_id is None: return
    publish(owner_id, {"type": "plugin_run.update", "entry": plugin_run.to_dict()})


def publish_plugin_run_deleted(plugin_run) -> None:
    owner_id = owner_id_for_video(plugin_run.video_id)
    if owner_id is None: return
    publish(owner_id, {"type": "plugin_run.deleted", "id": plugin_run.id.hex})


def publish_video(video) -> None:
    """Argument `video` may be a Video instance or an id.
    The latter for the queryset-update paths in convert_video.py, which don't hold a fresh instance.
    """
    from backend.models import Video

    if not isinstance(video, Video):
        video = Video.objects.filter(id=video).first()
        if video is None:
            return
    if video.owner_id is None:
        return
    publish(video.owner_id, {"type": "video.update", "entry": video.to_dict()})


def subscribe(user_id):
    """Generator instance that yields raw event payload strings for `user_id` until the stream's lifetime is up.
    Emits SSE keepalive comments so the connection isn't mistaken for dead by proxies,
    and closes itself after STREAM_MAX_LIFETIME -- the client reconnects.
    """
    import time

    pubsub = get_client().pubsub(ignore_subscribe_messages=True)
    pubsub.subscribe(channel_for_user(user_id))
    try:
        yield ": connected\n\n"
        deadline = time.monotonic() + STREAM_MAX_LIFETIME
        last_keepalive = time.monotonic()
        while time.monotonic() < deadline:
            message = pubsub.get_message(timeout=1.0)
            if message and message.get("type") == "message":
                data = message["data"]
                if isinstance(data, bytes):
                    data = data.decode("utf-8")
                yield f"data: {data}\n\n"
                continue
            now = time.monotonic()
            if now - last_keepalive >= STREAM_KEEPALIVE_INTERVAL:
                last_keepalive = now
                yield ": keepalive\n\n"
    finally:
        try:
            pubsub.close()
        except Exception:
            logger.debug("Failed to close pubsub cleanly", exc_info=True)

# Long-running tasks subscribe to their own cancel channel (same valkey helper as the event stream).
def cancel_channel(kind, resource_id) -> str:
    return f"{CANCEL_CHANNEL_PREFIX}:{kind}:{resource_id}"

def publish_cancel(kind, resource_id) -> bool:
    """ Publishes a (fire-and-forget) cancellation message for a specific resource, such as:
        - video: <video_id>
        - plugin_run: <plugin_run_id>
    Returns whether Valkey took the message (not whether anyone was listening).
    """
    try:
        get_client().publish(cancel_channel(kind, resource_id), "cancel")
        return True
    except Exception:
        logger.warning("Failed to publish cancel for %s %s", kind, resource_id, exc_info=True)
        return False

@contextmanager
def cancellation_watcher(kind, resource_id, on_cancel=None):
    """Yields a threading.Event that is set the moment publish_cancel(kind, resource_id) is called, for the
    lifetime of the ``with`` block. A daemon thread listens on the resource's valkey channel and optionally runs
    ``on_cancel()``; the pub/sub connection closes on exit."""
    event = threading.Event()

    try:
        pubsub = get_client().pubsub(ignore_subscribe_messages=True)
        pubsub.subscribe(cancel_channel(kind, resource_id))
    except Exception:
        logger.warning(
            "Cancellation watcher unavailable for %s %s -- delete won't cancel it instantly",
            kind, resource_id, exc_info=True,
        )
        yield event
        return

    stop = threading.Event()

    def _listen():
        try:
            while not stop.is_set():
                try:
                    message = pubsub.get_message(timeout=1.0)
                except Exception:
                    # socket closed / bad descriptor / connection lost --> exit cleanly.
                    logger.debug(
                        "Cancellation listener lost connection for %s %s",
                        kind, resource_id, exc_info=True,
                    )
                    return
                
                if message and message.get("type") == "message":
                    log_event(logger, "cancel.received", kind=kind, resource_id=resource_id)
                    event.set()
                    if on_cancel is not None:
                        try:
                            on_cancel()
                        except Exception:
                            logger.exception(
                                "on_cancel callback failed for %s %s", kind, resource_id
                            )
                    return
        finally:
            try:
                pubsub.close()
            except Exception:
                pass

    # copy_context: the listener (and on_cancel) logs with the task's correlation IDs
    thread = threading.Thread(
        target=contextvars.copy_context().run, args=(_listen,),
        name=f"cancel-watch-{kind}-{resource_id}", daemon=True,
    )
    thread.start()
    try:
        yield event
    finally:
        # Not joined on purpose -- the listener notices `stop` and exits within one
        # get_message() timeout (<=1s) on its own; waiting for that here would make
        # every normal (non-cancelled) completion pay up to a second for nothing.
        stop.set()
        try:
            pubsub.close()
        except Exception:
            pass
