"""Ending a child process together with everything it started."""
import os
import signal
import subprocess


def kill_tree(proc) -> None:
    """The process and everything it started (proc.kill() would leave the children running)."""
    if proc.returncode is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:  # macOS: EPERM, not ESRCH, once the group has exited but its leader is not yet reaped
            try:
                proc.kill()
            except ProcessLookupError:
                pass
