"""Copy everything a script prints to a log file as well as the console.

    import vamrt_log
    vamrt_log.start("stream")     # -> C:\\VaMRT\\logs\\stream_YYYYMMDD_HHMMSS.log, one file per launch

The console output is not changed in any way: text is passed through to the original stream first, and
fileno()/isatty() still answer for the console, so input("> ") keeps using the console's own prompt and
line editing. The file gets the same text with a wall-clock time in front of every line (so the stream,
prompter, Voxta and VaM logs can be lined up), flushed after every line.

Folder: C:\\VaMRT\\logs, or the environment variable VAMRT_LOG_DIR. If the file cannot be opened the
script carries on with the console only and says so in one line: logging must never stop the stream.
"""

import os
import sys
import threading
import time
from pathlib import Path

DEFAULT_LOG_DIR = r"C:\VaMRT\logs"

_lock = threading.Lock()
_file = None
_at_line_start = True
_path = None


def _stamp():
    t = time.time()
    return time.strftime("%H:%M:%S", time.localtime(t)) + ".%03d " % int((t % 1) * 1000)


def _to_file(text):
    """Write text to the log file, a time in front of every line. Never raises."""
    global _at_line_start
    if _file is None or not text:
        return
    try:
        with _lock:
            for part in text.splitlines(keepends=True):
                if _at_line_start:
                    _file.write(_stamp())
                _file.write(part)
                _at_line_start = part.endswith("\n")
            if _at_line_start:
                _file.flush()
    except Exception:  # a full disk or a closed file must not take the script down with it
        pass


class _Tee:
    """Pass writes through to the console stream unchanged, and copy them to the log file."""

    def __init__(self, stream):
        self._s = stream

    def write(self, text):
        n = self._s.write(text)
        _to_file(text)
        return n

    def flush(self):
        self._s.flush()

    def __getattr__(self, name):          # fileno, isatty, encoding, ...: the console's own answers
        return getattr(self._s, name)


def note(text):
    """Write a line to the log file only (for what was typed at the '> ' prompt, which the console echoes itself)."""
    if _file is None:
        return
    if not _at_line_start:
        # the "> " prompt went through the tee (output is piped, not a console): finish that line
        _to_file((text[2:] if text.startswith("> ") else "\n" + text).rstrip("\n") + "\n")
        return
    _to_file(text.rstrip("\n") + "\n")


def path():
    """The log file of this launch, or None."""
    return _path


def start(name, log_dir=None):
    """Start copying stdout and stderr to <log_dir>/<name>_YYYYMMDD_HHMMSS.log. Returns the path, or None."""
    global _file, _path
    if _file is not None:
        return _path
    folder = Path(log_dir or os.environ.get("VAMRT_LOG_DIR") or DEFAULT_LOG_DIR)
    target = folder / (name + "_" + time.strftime("%Y%m%d_%H%M%S") + ".log")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        _file = open(target, "a", encoding="utf-8", errors="replace", buffering=1)
    except OSError as e:
        print(f"LOG FILE: off, could not open {target} ({e}); console only")
        return None
    _path = str(target)
    sys.stdout = _Tee(sys.stdout)
    sys.stderr = _Tee(sys.stderr)
    _to_file("log of " + name + ", started " + time.strftime("%Y-%m-%d %H:%M:%S") + "\n")   # file only
    _to_file("command line: " + " ".join(_without_key(sys.argv)) + "\n")
    return _path


def _without_key(argv):
    """The command line with the value of --key removed: a key must never be written to a file."""
    out, skip = [], False
    for a in argv:
        if skip:
            out.append("***")
            skip = False
        elif a == "--key":
            out.append(a)
            skip = True
        elif a.startswith("--key="):
            out.append("--key=***")
        else:
            out.append(a)
    return out
