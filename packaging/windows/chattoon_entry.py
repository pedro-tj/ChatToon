"""Entry point of the Windows .exe (PyInstaller). Same CLI as everywhere else:
no arguments opens the app, `ChatToon.exe doctor` checks Ollama and the voice."""

import multiprocessing
import sys


def _attach_console() -> None:
    """The .exe is windowed (no console of its own). When started from a terminal
    with arguments (doctor, --version…), borrow that terminal so print() works."""
    if sys.platform != "win32" or len(sys.argv) < 2:
        return
    try:
        import ctypes

        if ctypes.windll.kernel32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
    except OSError:
        pass
    if sys.stdout is None:  # never let a stray print() crash the windowed app
        import os

        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    _attach_console()
    from chattoon.cli import main

    sys.exit(main())
