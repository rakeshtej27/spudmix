"""Entry point used by the console script and PyInstaller."""
import sys


def main() -> None:
    if "--diagnose" in sys.argv:
        from .cli import diagnose

        sys.exit(diagnose())
    from .ui.window import main as run

    run()


__all__ = ["main"]
