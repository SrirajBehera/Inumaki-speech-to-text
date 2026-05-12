"""
hotkeys.py — Global hotkey listener (pynput).

Listens for Ctrl+Shift+T in a daemon thread.
Calls start_cb / stop_cb on the owning app.
Kept separate so app.py stays clean.
"""

import logging
import time
import threading

from pynput import keyboard

from config import HOTKEY_DEBOUNCE_SECONDS

logger = logging.getLogger(__name__)


class HotkeyListener:
    """
    Ctrl + Shift + T  → toggles recording on / off.

    start_cb()  — called when recording should start
    stop_cb()   — called when recording should stop
    is_recording_fn() → bool  — returns current recording state
    """

    def __init__(self, start_cb, stop_cb, is_recording_fn):
        self._start_cb      = start_cb
        self._stop_cb       = stop_cb
        self._is_recording  = is_recording_fn
        self._current_keys  = set()
        self._listener      = None

    def start(self):
        self._listener = keyboard.Listener(
            on_press=self._on_press,
            on_release=self._on_release,
        )
        self._listener.daemon = True
        self._listener.start()
        logger.info("[HotkeyListener] started (Ctrl+Shift+T)")

    # ────────────────────────────────────────
    # HANDLERS
    # ────────────────────────────────────────

    def _on_press(self, key):
        try:
            self._current_keys.add(key)
            if self._is_combo():
                self._toggle()
                time.sleep(HOTKEY_DEBOUNCE_SECONDS)
        except Exception as e:
            logger.exception(e)

    def _on_release(self, key):
        try:
            self._current_keys.discard(key)
        except Exception as e:
            logger.exception(e)

    # ────────────────────────────────────────
    # HELPERS
    # ────────────────────────────────────────

    def _is_combo(self) -> bool:
        keys = self._current_keys
        return (
            keyboard.Key.ctrl_l in keys
            and keyboard.Key.shift in keys
            and any(
                hasattr(k, "char") and k.char and k.char.lower() == "t"
                for k in keys
            )
        )

    def _toggle(self):
        if self._is_recording():
            logger.info("[HotkeyListener] toggle → STOP")
            threading.Thread(
                target=self._stop_cb, daemon=True
            ).start()
        else:
            logger.info("[HotkeyListener] toggle → START")
            threading.Thread(
                target=self._start_cb, daemon=True
            ).start()
