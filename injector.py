"""
injector.py — Text injection + cursor control for macOS.

backspace(n) now uses an AppleScript repeat-loop
instead of n separate key-code lines — dramatically faster for
large deletions (50+ chars).
"""

import logging
import subprocess
import threading
import time

import pyperclip

logger = logging.getLogger(__name__)

_TERMINAL_BUNDLES = {
    "com.apple.Terminal",
    "com.googlecode.iterm2",
    "dev.warp.Warp-Stable",
    "com.microsoft.VSCode",
    "com.todesktop.230313mzl4w4u92",  # Cursor
    "com.jetbrains.pycharm",
    "com.jetbrains.intellij",
}


# ── App detection ────────────────────────────────────────

def get_active_app_bundle() -> str | None:
    try:
        r = subprocess.run(
            ["osascript", "-e", """
            tell application "System Events"
                get bundle identifier of first process whose frontmost is true
            end tell
            """],
            capture_output=True, text=True,
        )
        bundle = r.stdout.strip()
        logger.info(f"Active app: {bundle}")
        return bundle
    except Exception as e:
        logger.exception(e)
        return None


def is_terminal_app(bundle_id: str) -> bool:
    return bundle_id in _TERMINAL_BUNDLES


# ── Clipboard paste ──────────────────────────────────────

def inject_via_clipboard(text: str) -> bool:
    logger.info("Clipboard injection")
    try:
        old = pyperclip.paste()
        pyperclip.copy(text)
        time.sleep(0.05)
        subprocess.run(["osascript", "-e", """
            tell application "System Events"
                keystroke "v" using command down
            end tell
        """])

        def _restore():
            time.sleep(1)
            pyperclip.copy(old)

        threading.Thread(target=_restore, daemon=True).start()
        return True
    except Exception as e:
        logger.exception(e)
        return False


# ── Direct keystroke ─────────────────────────────────────

def inject_via_typing(text: str) -> bool:
    logger.info("Typing injection")
    try:
        safe = text.replace("\\", "\\\\").replace('"', '\\"')
        subprocess.run(["osascript", "-e", f"""
            tell application "System Events"
                keystroke "{safe}"
            end tell
        """])
        return True
    except Exception as e:
        logger.exception(e)
        return False


# ── Backspace ────────────────────────────

def backspace(n: int):
    """
    Send n ⌫ keystrokes using an AppleScript repeat loop.

    One subprocess call regardless of n → O(1) latency, not O(n).
    Batched into chunks of BACKSPACE_BATCH_SIZE to keep the
    AppleScript string short even for very large n.
    """
    from config import BACKSPACE_BATCH_SIZE

    if n <= 0:
        return

    logger.info(f"Backspace ×{n}")

    remaining = n
    while remaining > 0:
        batch = min(remaining, BACKSPACE_BATCH_SIZE)
        script = (
            f'tell application "System Events"\n'
            f'    repeat {batch} times\n'
            f'        key code 51\n'
            f'    end repeat\n'
            f'end tell'
        )
        try:
            subprocess.run(["osascript", "-e", script])
        except Exception as e:
            logger.exception(e)
            break
        remaining -= batch


# ── Smart inject ─────────────────────────────────────────

def inject_text(text: str):
    bundle = get_active_app_bundle()
    if bundle and is_terminal_app(bundle):
        success = inject_via_typing(text)
    else:
        success = inject_via_clipboard(text)

    if not success:
        logger.error("All injection strategies failed")