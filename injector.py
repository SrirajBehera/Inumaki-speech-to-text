import logging
import subprocess
import threading
import time

import pyperclip

logger = logging.getLogger(__name__)


# ----------------------------------------
# APP DETECTION
# ----------------------------------------
def get_active_app_bundle():

    try:

        result = subprocess.run(
            [
                "osascript",
                "-e",
                """
                tell application "System Events"
                    get bundle identifier of first process whose frontmost is true
                end tell
                """
            ],
            capture_output=True,
            text=True
        )

        bundle = result.stdout.strip()

        logger.info(
            f"Active app bundle: {bundle}"
        )

        return bundle

    except Exception as e:

        logger.exception(e)

        return None


# ----------------------------------------
# TERMINAL DETECTION
# ----------------------------------------
def is_terminal_app(bundle_id: str) -> bool:

    terminal_apps = {

        "com.apple.Terminal",
        "com.googlecode.iterm2",
        "dev.warp.Warp-Stable",

        # VSCode terminal
        "com.microsoft.VSCode",

        # Cursor
        "com.todesktop.230313mzl4w4u92",

        # JetBrains
        "com.jetbrains.pycharm",
        "com.jetbrains.intellij",
    }

    return bundle_id in terminal_apps


# ----------------------------------------
# CLIPBOARD PASTE
# ----------------------------------------
def inject_via_clipboard(text: str) -> bool:

    logger.info(
        "Using clipboard injection"
    )

    try:

        old_clipboard = pyperclip.paste()

        pyperclip.copy(text)

        time.sleep(0.05)

        subprocess.run([
            "osascript",
            "-e",
            """
            tell application "System Events"
                keystroke "v" using command down
            end tell
            """
        ])

        # Restore old clipboard later
        def restore_clipboard():

            time.sleep(1)

            pyperclip.copy(old_clipboard)

            logger.info(
                "Clipboard restored"
            )

        threading.Thread(
            target=restore_clipboard,
            daemon=True
        ).start()

        return True

    except Exception as e:

        logger.exception(e)

        return False


# ----------------------------------------
# DIRECT KEYSTROKE TYPING
# ----------------------------------------
def inject_via_typing(text: str) -> bool:

    logger.info(
        "Using direct typing injection"
    )

    try:

        safe_text = (
            text
            .replace("\\", "\\\\")
            .replace('"', '\\"')
        )

        subprocess.run([
            "osascript",
            "-e",
            f'''
            tell application "System Events"
                keystroke "{safe_text}"
            end tell
            '''
        ])

        return True

    except Exception as e:

        logger.exception(e)

        return False


# ----------------------------------------
# SMART INJECTION
# ----------------------------------------
def inject_text(text: str):

    bundle = get_active_app_bundle()

    if bundle and is_terminal_app(bundle):

        logger.info(
            "Terminal-like app detected"
        )

        success = inject_via_typing(text)

    else:

        logger.info(
            "Standard app detected"
        )

        success = inject_via_clipboard(text)

    if success:

        logger.info(
            "Text injection successful"
        )

    else:

        logger.error(
            "All injection strategies failed"
        )