"""Files uploaded with a plugin run (plugin/run/new, ``file_<name>`` fields). See docs/components/backend/plugin-runs.md (Uploaded files)."""
import logging
import os
import shutil
import tempfile

from django.conf import settings

logger = logging.getLogger(__name__)


def plugin_upload_root():
    return os.path.join(getattr(settings, "DATA_CACHE_ROOT", None) or "/cache/", "plugin_uploads")


def new_upload_dir():
    root = plugin_upload_root()
    os.makedirs(root, exist_ok=True)
    return tempfile.mkdtemp(dir=root, prefix="run-")


def _inside_root(path):
    root = os.path.realpath(plugin_upload_root())
    real = os.path.realpath(path)
    return real if os.path.commonpath([root, real]) == root and real != root else None


def uploaded_file_path(parameters, name):
    """Path of the file uploaded for parameter `name`, or None if there is none."""
    info = ((parameters or {}).get("_files") or {}).get(name)
    path = info.get("path") if isinstance(info, dict) else None
    if not path:
        return None
    real = _inside_root(path)
    if real is None:
        logger.warning("Ignoring upload %s outside %s", name, plugin_upload_root())
    return real


def remove_uploaded_files(parameters):
    """Remove the upload folders of a run's parameters; anything outside the upload root is left alone."""
    files = (parameters or {}).get("_files") or {}
    root = os.path.realpath(plugin_upload_root())
    for name in files:
        path = uploaded_file_path(parameters, name)
        folder = os.path.dirname(path) if path else None
        if folder and os.path.dirname(folder) == root:
            shutil.rmtree(folder, ignore_errors=True)
