"""Keep the computer awake while a request runs, with the system's own helper program."""
import os, subprocess, sys

_helper = None


def awake(on):
    global _helper
    if not on:
        if _helper: _helper.terminate(); _helper.wait()
        _helper = None
    elif _helper is None or _helper.poll() is not None:
        # Both end by themselves when this process is gone.
        cmd = (["/usr/bin/caffeinate", "-di", "-w", str(os.getpid())] if sys.platform == "darwin" else
               ["systemd-inhibit", "--what=idle:sleep", "--who=Forkdive", "--why=Working on a request", "tail", f"--pid={os.getpid()}", "-f", "/dev/null"])
        try: _helper = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError: _helper = None                  # not on this system: the request runs all the same
