"""Entry point used by the console script and PyInstaller."""
import multiprocessing
import os
import sys
import time
from pathlib import Path


def _console_output(log_name: str) -> str:
    """The packaged exe has no console. Show output in the terminal that started it and also save it to a file."""
    import tempfile

    path = os.path.join(tempfile.gettempdir(), log_name)
    console = None
    if sys.platform == "win32":
        try:
            import ctypes

            if ctypes.windll.kernel32.AttachConsole(-1):
                console = open("CONOUT$", "w", encoding="utf-8", errors="replace")
        except Exception:
            console = None
    log = open(path, "w", encoding="utf-8", errors="replace")

    class Tee:
        def write(self, text):
            for f in (console, log):
                if f:
                    f.write(text)
                    f.flush()
            return len(text)

        def flush(self):
            pass

    sys.stdout = sys.stderr = Tee()
    return path


def _crash_log() -> None:
    """Leave a trace when something goes wrong: hard crashes and uncaught errors are written to crash.log."""
    import faulthandler
    import tempfile
    import threading
    import traceback

    folder = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "SpudMix"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "crash.log"
        if path.exists() and path.stat().st_size > 200_000:
            path.unlink()
        log = open(path, "a", buffering=1, encoding="utf-8")
        log.write(f"\n--- SpudMix started {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        faulthandler.enable(file=log, all_threads=True)

        def note(kind, exc_type, exc, tb):
            log.write(f"\n[{kind}] {time.strftime('%H:%M:%S')}\n" + "".join(traceback.format_exception(exc_type, exc, tb)))

        sys.excepthook = lambda t, e, tb: note("error", t, e, tb)
        threading.excepthook = lambda a: note(f"thread {a.thread.name if a.thread else '?'}",
                                              a.exc_type, a.exc_value, a.exc_traceback)
    except Exception:
        pass


def main() -> None:
    multiprocessing.freeze_support()          # the audio engine process starts from this same program when frozen
    if "--diagnose" in sys.argv:
        from .cli import diagnose

        path = _console_output("spudmix-diagnose.txt")
        code = diagnose()
        print(f"\n(saved to {path})")
        sys.exit(code)
    if "--selftest" in sys.argv:
        from .cli import selftest

        path = _console_output("spudmix-selftest.txt")
        rest = [a for a in sys.argv[sys.argv.index("--selftest") + 1:] if not a.startswith("--")]
        code = selftest(rest[0] if rest else "")
        print(f"\n(saved to {path})")
        sys.exit(code)
    _crash_log()
    if "--demo" in sys.argv:                   # run with pretend devices: no audio hardware needed
        os.environ["SPUDMIX_FACTORY"] = "spudmix.fakes:demo_factory"
    from .ui.window import main as run

    run()


__all__ = ["main"]
