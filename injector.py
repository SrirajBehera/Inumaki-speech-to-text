"""
injector.py — Text injection + high-speed cursor control for macOS.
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

def get_active_app_bundle() -> str | None:
    try:
        r = subprocess.run(
            ["osascript", "-e", 'tell application "System Events" to get bundle identifier of first process whose frontmost is true'],
            capture_output=True, text=True, timeout=1.0
        )
        return r.stdout.strip()
    except:
        return None

def is_terminal_app(bundle_id: str) -> bool:
    return bundle_id in _TERMINAL_BUNDLES

def inject_via_clipboard(text: str) -> bool:
    try:
        old = pyperclip.paste()
        pyperclip.copy(text)
        time.sleep(0.01)
        subprocess.run(["osascript", "-e", 'tell application "System Events" to keystroke "v" using command down'])
        
        def _restore():
            time.sleep(1)
            try: pyperclip.copy(old)
            except: pass
        threading.Thread(target=_restore, daemon=True).start()
        return True
    except:
        return False

def inject_via_typing(text: str) -> bool:
    try:
        safe = text.replace("\\", "\\\\").replace('"', '\\"')
        subprocess.run(["osascript", "-e", f'tell application "System Events" to keystroke "{safe}"'])
        return True
    except:
        return False

def backspace(n: int):
    """
    High-speed backspace using list-based key codes in AppleScript.
    Nearly instantaneous for n < 200.
    """
    if n <= 0: return
    logger.info(f"Backspace ×{n}")
    
    # AppleScript lists have limits, so we chunk into 100s
    remaining = n
    while remaining > 0:
        chunk = min(remaining, 100)
        codes = ",".join(["51"] * chunk)
        script = f'tell application "System Events" to key code {{{codes}}}'
        subprocess.run(["osascript", "-e", script])
        remaining -= chunk

def inject_text(text: str):
    bundle = get_active_app_bundle()
    if bundle and is_terminal_app(bundle):
        inject_via_typing(text)
    else:
        inject_via_clipboard(text)