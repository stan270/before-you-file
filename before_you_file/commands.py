"""Bounded, non-interactive subprocesses for opt-in plugins only."""
import os
import re
import signal
import subprocess
import threading
import time

OUTPUT_LIMIT = 4096
ENV_KEYS = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "SYSTEMROOT", "WINDIR",
            "USERPROFILE", "PATHEXT")
SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH(?!OR)|KEY", re.I)


def redact(text):
    """Keep parent credentials out of receipts even if echoed by another source."""
    for key, value in os.environ.items():
        if value and SECRET_NAME.search(key):
            text = text.replace(value, "[redacted]")
    text = re.sub(r"(?i)\b(?:gh[pousr]_|github_pat_)[\w-]+", "[redacted]", text)
    text = re.sub(r"(?i)\b(bearer|basic)\s+\S+", r"\1 [redacted]", text)
    text = re.sub(r"(?i)(https?://)[^/\s@]+@", r"\1[redacted]@", text)
    text = re.sub(r"""(?i)((?:token|secret|password|passwd|api[_-]?key|authorization)["']?\s*[:=]).*""",
                  r"\1 [redacted]", text)
    return text[:OUTPUT_LIMIT]


def run_command(argv, timeout, *, cwd=None, expected=None, extra_env=None):
    """Drain combined output while retaining only a prefix and a match window."""
    env = {key: os.environ[key] for key in ENV_KEYS if key in os.environ}
    env.update(extra_env or {})
    result = dict(exit_code=None, timed_out=False, output="", truncated=False, error=None)
    needle = expected.encode("utf-8") if expected else None
    if needle:
        result["expected_found"] = False
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env=env, shell=False, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
                                start_new_session=os.name == "posix")
    except (OSError, ValueError) as exc:
        result["error"] = f"Could not launch command ({type(exc).__name__})"
        return result

    captured = bytearray()

    def drain():
        tail = b""
        try:
            while chunk := proc.stdout.read(65536):
                remaining = OUTPUT_LIMIT - len(captured)
                captured.extend(chunk[:remaining])
                if len(chunk) > remaining:
                    result["truncated"] = True
                if needle and not result["expected_found"]:
                    window = tail + chunk
                    result["expected_found"] = needle in window
                    tail = window[-(len(needle) - 1):] if len(needle) > 1 else b""
        except (OSError, ValueError):
            result["error"] = "Could not read command output"

    # Waiting for both EOF and exit covers a child that closes stdout early or
    # leaves a descendant holding the pipe. Never buffer an unbounded communicate().
    with proc:
        deadline = time.monotonic() + timeout
        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            reader.join(timeout)
            proc.wait(timeout=max(0, deadline - time.monotonic()))
            if reader.is_alive():
                raise subprocess.TimeoutExpired(argv, timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            try:
                if os.name == "posix":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except ProcessLookupError:
                pass
            reader.join(1)
            if isinstance(exc, KeyboardInterrupt):
                raise
            result["timed_out"] = True
            result["error"] = "Command timed out"
    result.update(exit_code=proc.returncode, output=captured.decode("utf-8", "replace"))
    if proc.returncode < 0 and not result["error"]:
        result["error"] = "Command terminated by signal"
    return result
