"""Process supervisor for the Beta window and unattended command-line comparisons."""
from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path


def notify(**values):
    print(json.dumps(values, ensure_ascii=False), flush=True)


def machine(key):
    try:
        return subprocess.check_output(["/usr/sbin/sysctl", "-n", key], text=True).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def rss(group):
    try:
        values = subprocess.check_output(["/bin/ps", "-axo", "pgid=,rss="], text=True, timeout=3)
        return sum(int(row[1]) for line in values.splitlines()
                   if len(row := line.split()) == 2 and row[0] == str(group)) // 1024
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0


def terminate(proc):
    # Workers start new sessions. Bound teardown even if a Core ML call is wedged.
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            pass
    proc.wait(timeout=4)


class Supervisor:
    def __init__(self, gui):
        self.stop = threading.Event()
        self.child = None
        signal.signal(signal.SIGTERM, lambda *_: self.stop.set())
        signal.signal(signal.SIGINT, lambda *_: self.stop.set())
        if gui:
            threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        # Avoid holding Python's buffered stdin lock at GUI process shutdown.
        pending = b""
        try:
            while data := os.read(0, 256):
                pending += data
                while b"\n" in pending:
                    line, pending = pending.split(b"\n", 1)
                    proc = self.child
                    if line == b"stop":
                        return
                    if proc and proc.stdin and line in (b"pause", b"resume", b"retry"):
                        proc.stdin.write(line.decode("ascii") + "\n")
                        proc.stdin.flush()
        except (ValueError, OSError):
            pass
        finally:
            self.stop.set()

    def trial(self, key, mode, path, custom, prefix, interviews=""):
        from .engines import METHODS
        live = mode.startswith("live:")
        if METHODS[key]["engine"] == "apple" and int(platform.mac_ver()[0].split(".")[0] or 0) < 26:
            return dict(status="unavailable", message="Apple Speech needs macOS 26.")
        start = time.monotonic()
        last = start
        failure = None
        peak = 0
        notify(type="progress", message=prefix+"Preparing")
        proc = subprocess.Popen([sys.executable, "-u", "-B", "-m", "Beta.worker", key, mode, str(path), custom, interviews],
                                stdin=-1, stdout=-1, stderr=subprocess.DEVNULL, text=True,
                                encoding="utf8", start_new_session=True)
        self.child = proc

        def read():
            nonlocal last, failure
            for line in proc.stdout:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                last = time.monotonic()
                if item["type"] == "failure":
                    failure = item["message"]
                elif item["type"] == "progress":
                    notify(type="progress", message=prefix+item["message"])
                elif live:
                    notify(**item)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            while proc.poll() is None:
                if self.stop.wait(.4):
                    return dict(status="cancelled", message="Stopped before this method finished.")
                if not live:
                    if time.monotonic()-last > 900 or time.monotonic()-start > 5400:
                        return dict(status="timeout", message="No response. Check model downloads and retry.")
                    peak = max(peak, rss(proc.pid))
        finally:
            self.child = None
            terminate(proc)
            reader.join(timeout=3)
            proc.stdin.close()
            proc.stdout.close()
        if failure or proc.returncode or live or not path.exists():
            return dict(status="failed", message=failure or f"Worker exited ({proc.returncode}). Retry this method.")
        result = json.loads(path.read_text(encoding="utf8"))
        path.unlink()
        return dict(result, peak_mib=peak)


def main():
    from .engines import METHODS, VERSION
    parser = argparse.ArgumentParser(description="Sunno Beta English caption comparison")
    parser.add_argument("--gui", action="store_true")
    parser.add_argument("--live", choices=["loopback", "microphone", "combined"])
    parser.add_argument("--methods", nargs="+", default=list(METHODS), choices=METHODS.keys())
    parser.add_argument("--suite", default="full", choices=["quick","full","endurance","smoke"])
    parser.add_argument("--repeat", type=int, choices=range(1, 6), default=1)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--custom", type=Path)
    sources.add_argument("--interviews", type=Path, help="Use only the private interview pack and quiet checks")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    supervisor = Supervisor(args.gui)
    root = Path.home()/"Library"/"Application Support"/"Sunno Beta"
    root.mkdir(parents=True, exist_ok=True)
    os.environ["Sunno_DATA_DIR"] = str(root)
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    os.environ["HF_HOME"] = str(root / "models")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    import fcntl
    ownership = (root/"run.lock").open("a")
    try:
        fcntl.flock(ownership, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise RuntimeError("Stop the other Sunno Beta session first.")
    if args.live:
        result = supervisor.trial(args.methods[0], "live:"+args.live, None, "", "")
        if not supervisor.stop.is_set():
            raise RuntimeError(result["message"])
        return 0
    from .report import write
    if args.custom and (args.suite == "smoke" or not list(args.custom.glob("*.wav"))):
        raise ValueError("Choose a folder of WAV files with matching .txt references and a non-smoke suite.")
    reviewed = True
    baseline = None
    if args.interviews:
        from .interviews import read_set
        if args.suite == "smoke":
            raise ValueError("Choose quick, full or endurance for interviews.")
        reviewed = read_set(args.interviews, args.suite)[1]
        from .kit import prepare
        baseline = prepare(args.interviews, root, lambda message: notify(type="progress", message=message),
                           supervisor.stop.is_set)
        if supervisor.stop.is_set():
            return 0
    now = datetime.datetime.now().astimezone()
    folder = (args.output or root/"Reports") / now.strftime("%Y-%m-%d %H.%M.%S.%f")
    folder.mkdir(parents=True)
    keys = list(dict.fromkeys(args.methods))
    meta = dict(date=now.isoformat(timespec="seconds"), hardware=machine("machdep.cpu.brand_string") or platform.machine(),
                ram=round(int(machine("hw.memsize") or 0)/2**30), os=platform.mac_ver()[0], version=VERSION,
                methods=keys, suite=args.suite, repeat=args.repeat,
                interviews=bool(args.interviews), reviewed=reviewed)
    if baseline and args.suite == "full":
        meta["pc"] = baseline
    runs = []
    for trial in range(1, args.repeat+1):
        for key in (keys if trial%2 else keys[::-1]):
            if supervisor.stop.is_set():
                break
            prefix = f"{len(runs)+1}/{len(keys)*args.repeat} · {METHODS[key]['name']} · "
            try:
                result = supervisor.trial(key, args.suite, folder/"trial.tmp",
                                          str(args.custom.resolve()) if args.custom else "", prefix,
                                          str(args.interviews.resolve()) if args.interviews else "")
            except Exception as exc:
                result = dict(status="failed", message=str(exc))
            if result["status"] != "ok" and not args.gui:
                notify(type="method", method=key, message=result["message"])
            runs.append(dict(result, id=key, trial=trial))
            write(folder, meta, runs)
    if runs:
        failed = sum(r["status"] not in ("ok", "unavailable") for r in runs)
        notify(type="report", path=str(folder/"Report.html"),
               complete=not supervisor.stop.is_set() and not failed and any(r["status"] == "ok" for r in runs),
               message="Comparison stopped" if supervisor.stop.is_set() else
                       f"Comparison finished · {failed} incomplete" if failed else "Comparison finished")
        return 0 if any(r["status"] == "ok" for r in runs) else 1
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        notify(type="failure", message=str(exc))
        sys.exit(1)
