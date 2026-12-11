"""Entry point used by the console script and PyInstaller."""
import multiprocessing
import os
import sys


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
    if "--demo" in sys.argv:                   # run with pretend devices: no audio hardware needed
        os.environ["SPUDMIX_FACTORY"] = "spudmix.fakes:demo_factory"
    from .ui.window import main as run

    run()


__all__ = ["main"]
