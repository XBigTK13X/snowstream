import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
from threading import Lock
from time import time

from settings import config


URL = re.compile(r"(?i)[a-z][a-z0-9+.-]*://[^\s\"'<>]+")
MAX_TAIL_BYTES = 128 * 1024
LIVE_LOG_RETENTION = 7 * 86400


class LiveTranscodeLog:
    def __init__(self, name):
        self.handler = None
        self.lock = Lock()
        try:
            path = Path(config.transcode_log_dir, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            self.handler = RotatingFileHandler(
                path, maxBytes=512 * 1024, backupCount=1, encoding="utf-8",
            )
            self.handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        except OSError as error:
            logging.getLogger(__name__).warning("Cannot open live log %s: %s", name, error)

    def write(self, message):
        with self.lock:
            if self.handler:
                clean = URL.sub("[redacted URL]", str(message)).replace("\r", "").strip()
                record = logging.LogRecord(__name__, logging.INFO, "", 0, clean, (), None)
                self.handler.handle(record)

    def close(self):
        with self.lock:
            if self.handler:
                self.handler.close()
                self.handler = None


def prune_live_logs():
    deadline = time() - LIVE_LOG_RETENTION
    for path in Path(config.transcode_log_dir).glob("live-*.log*"):
        try:
            if path.stat().st_mtime < deadline:
                path.unlink()
        except OSError:
            continue


def server_log_paths():
    return list(dict.fromkeys([*config.tail_log_paths, config.log_file_path]))


def transcode_log_paths():
    directory = Path(config.transcode_log_dir)
    files = []
    for path in directory.rglob("*"):
        try:
            if path.is_file() and path.resolve().is_relative_to(directory.resolve()):
                files.append((path.stat().st_mtime, str(path)))
        except OSError:
            continue
    return [path for _, path in sorted(files, reverse=True)]


def read_log_tail(path):
    with Path(path).open("rb") as handle:
        size = handle.seek(0, 2)
        handle.seek(max(0, size - MAX_TAIL_BYTES))
        data = handle.read(MAX_TAIL_BYTES)
    lines = data.decode("utf-8", errors="replace").splitlines()
    if size > MAX_TAIL_BYTES and lines:
        lines = lines[1:]
    return "\n".join(lines[-150:])
