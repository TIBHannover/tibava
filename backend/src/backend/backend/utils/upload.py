import os
import shutil
import cgi
import mimetypes
import logging
import requests
from pathlib import Path
from urllib.parse import unquote


logger = logging.getLogger(__name__)


def file_extension(filename, extensions=None):
    """The extension a file is stored under.

    With `extensions`, the allowed extension the name ends with, in lower case, or None if
    it ends with none of them. Case and dots in the name don't matter: `GX010001.MP4` and
    `u17.final.mp4` both give ".mp4". Without `extensions`, all suffixes as given
    (`data.tar.gz` gives ".tar.gz").
    """
    name = Path(str(filename)).name
    if not extensions:
        return "".join(Path(name).suffixes)
    if isinstance(extensions, str):
        extensions = (extensions,)
    lowered = name.lower()
    for ext in sorted((e.lower() for e in extensions), key=len, reverse=True):
        # a name that is only the extension (".mp4") has none
        if lowered.endswith(ext) and len(lowered) > len(ext):
            return ext
    return None


def check_extension(filename, extensions) -> bool:
    return file_extension(filename, extensions) is not None


def download_file(file, output_dir, output_name=None, max_size=None, extensions=None):
    """Store an uploaded file. The result's "ext" is the extension it was stored under."""
    try:
        ext = file_extension(file.name, extensions)
        if ext is None:
            return {"status": "error", "type": "wrong_file_extension"}
        if output_name is not None:
            output_path = os.path.join(output_dir, f"{output_name}{ext}")
        else:
            output_path = os.path.join(output_dir, f"{file.name}")
        if max_size and file.size > max_size:
            return {"status": "error", "type": "file_too_large"}

        os.makedirs(output_dir, exist_ok=True)

        # ---->
        with open(os.path.join(output_dir, output_path), "wb") as f:
            for chunk in file.chunks():
                f.write(chunk)
        # ----> NOTE: atomic move
        # input_path = getattr(file, 'temporary_file_path', None) and file.temporary_file_path()
        # if input_path and os.path.exists(input_path):
        #    shutil.move(input_path, str(output_path))
        # else:
        #    with open(output_path, "wb") as f:
        #        for chunk in file.chunks():
        #            f.write(chunk)

        return {"status": "ok", "path": Path(output_path), "origin": file.name, "ext": ext}
    except Exception:
        logger.exception("Failed to download file")
        return {"status": "error", "type": "downloading_error"}


def download_url(url, output_dir, output_name=None, max_size=None, extensions=None):
    try:
        response = requests.get(url, stream=True, timeout=(10, 300))
        if response.status_code != 200:
            return {"status": "error", "type": "downloading_error"}

        params = cgi.parse_header(response.headers.get("Content-Disposition", ""))[-1]
        if "filename" in params:
            filename = os.path.basename(params["filename"])
            ext = file_extension(filename, extensions)
            if extensions is not None:
                if ext is None:

                    return {
                        "status": "error",
                        "type": "wrong_file_extension",
                    }

        elif response.headers.get("Content-Type") != None:
            ext = mimetypes.guess_extension(response.headers.get("Content-Type"))
            if ext is None:
                return {"status": "error", "type": "downloading_error"}

            if extensions is not None:
                if ext.lower() not in extensions:
                    return {
                        "status": "error",
                        "type": "wrong_file_extension",
                    }
            filename = url
        else:
            return {"status": "error", "type": "file_not_found"}

        if output_name is not None:
            output_path = os.path.join(output_dir, f"{output_name}{ext}")
        else:
            output_path = os.path.join(output_dir, f"{filename}")

        size = 0
        with open(output_path, "wb") as f:
            for chunk in response.iter_content(1024):
                size += 1024
                if size > max_size:
                    return {"status": "error", "type": "file_too_large"}
                f.write(chunk)

        return {"status": "ok", "path": Path(output_path), "origin": filename}
    except:
        return {"status": "error", "type": "downloading_error"}
