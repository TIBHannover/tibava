"""Correlation IDs on log records (ADR 0006 decision 4): ``log_context(...)`` and ``log_event(...)``. Usage: docs/components/backend/api-and-logging.md (Logging).

Loaded by the LOGGING config before the apps are ready, so it must not import Django models.
"""
import contextvars
import json
import logging
import uuid
from contextlib import contextmanager

_fields = contextvars.ContextVar("log_fields", default={})


def _value(value):
    if isinstance(value, uuid.UUID):
        return value.hex
    if isinstance(value, bool):
        return "true" if value else "false"
    return value


def current():
    """The fields bound right now, e.g. to hand the request_id on to a Celery task."""
    return dict(_fields.get())


def bind(**fields):
    """log_context() for code that can't wrap a block (signal handlers); returns the token for unbind()."""
    added = {k: _value(v) for k, v in fields.items() if v is not None}
    return _fields.set({**_fields.get(), **added})


def unbind(token):
    _fields.reset(token)


@contextmanager
def log_context(**fields):
    """Add `fields` to every record logged in this block; None values are left out."""
    token = bind(**fields)
    try:
        yield
    finally:
        unbind(token)


def log_event(logger, event, *, level=logging.INFO, exc_info=None, **fields):
    """Log `event` (a dotted name such as "video.delete") with its own fields after the context's."""
    logger.log(level, event, exc_info=exc_info, stacklevel=2,
               extra={"log_fields": {k: _value(v) for k, v in fields.items() if v is not None}})


def _render(fields):
    parts = []
    for key, value in fields.items():
        text = str(value)
        if not text or any(c in text for c in ' ="\n'):
            text = json.dumps(text)
        parts.append(f"{key}={text}")
    return " ".join(parts)


class ContextFormatter(logging.Formatter):
    """logging.Formatter that appends the bound context and the event's fields to the message line.

    They go before the traceback, so `grep video_id=<id>` finds the line that explains it.
    """

    def formatMessage(self, record):
        fields = {**_fields.get(), **getattr(record, "log_fields", {})}
        line = super().formatMessage(record)
        return f"{line} {_render(fields)}" if fields else line
