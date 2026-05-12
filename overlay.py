"""
overlay.py — Floating transcript preview (macOS NSPanel).

Shows a frosted-glass HUD at the bottom-centre of the screen with
the live partial transcript. Updates are thread-safe via
performSelectorOnMainThread.

Usage:
    overlay = TranscriptOverlay.create()
    overlay.show()
    overlay.update("hello world...")   # from any thread
    overlay.hide()
"""

import logging
import objc

from AppKit import (
    NSObject,
    NSPanel,
    NSTextField,
    NSColor,
    NSFont,
    NSScreen,
    NSBackingStoreBuffered,
    NSStatusWindowLevel,
    NSTextAlignmentCenter,
    NSVisualEffectView,
    NSVisualEffectBlendingModeBehindWindow,
    NSVisualEffectStateActive,
)

from config import (
    OVERLAY_WIDTH,
    OVERLAY_HEIGHT,
    OVERLAY_BOTTOM_MARGIN,
    OVERLAY_FONT_SIZE,
    OVERLAY_CORNER_RADIUS,
    OVERLAY_ALPHA,
)

logger = logging.getLogger(__name__)

# NSWindow style / material constants (numeric — portable across PyObjC versions)
_STYLE_BORDERLESS     = 0         # NSWindowStyleMaskBorderless
_MATERIAL_HUD         = 15        # NSVisualEffectMaterialHUDWindow
_COLLECTION_ALL_SPACES = 1 << 0   # NSWindowCollectionBehaviorCanJoinAllSpaces
_COLLECTION_STATIONARY = 1 << 4   # NSWindowCollectionBehaviorStationary
_COLLECTION_FULLSCREEN_AUXILIARY = 1 << 8 # NSWindowCollectionBehaviorFullScreenAuxiliary


class TranscriptOverlay(NSObject):
    """
    Floating NSPanel that displays the live transcript.
    Must be created on the main thread (called from app.__init__).
    update() is safe to call from any thread.
    """

    @classmethod
    def create(cls) -> "TranscriptOverlay":
        instance = cls.alloc().init()
        instance._build()
        return instance

    # ── Build ────────────────────────────────────────────

    def _build(self):
        screen_frame = NSScreen.mainScreen().visibleFrame()
        sw = screen_frame.size.width
        ox = screen_frame.origin.x
        oy = screen_frame.origin.y

        x = ox + (sw - OVERLAY_WIDTH) / 2
        y = oy + OVERLAY_BOTTOM_MARGIN

        frame = ((x, y), (OVERLAY_WIDTH, OVERLAY_HEIGHT))

        # Panel
        # NSWindowStyleMaskNonactivatingPanel = 128
        self._panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, _STYLE_BORDERLESS | 128, NSBackingStoreBuffered, False
        )
        self._panel.setLevel_(1000) # NSScreenSaverWindowLevel
        self._panel.setOpaque_(False)
        self._panel.setBackgroundColor_(NSColor.clearColor())
        self._panel.setHasShadow_(True)
        self._panel.setIgnoresMouseEvents_(True)
        self._panel.setCollectionBehavior_(
            _COLLECTION_ALL_SPACES | _COLLECTION_STATIONARY | _COLLECTION_FULLSCREEN_AUXILIARY
        )
        self._panel.setAlphaValue_(OVERLAY_ALPHA)

        content = self._panel.contentView()

        # Frosted glass background
        vfx = NSVisualEffectView.alloc().initWithFrame_(
            ((0, 0), (OVERLAY_WIDTH, OVERLAY_HEIGHT))
        )
        vfx.setMaterial_(_MATERIAL_HUD)
        vfx.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
        vfx.setState_(NSVisualEffectStateActive)
        vfx.setWantsLayer_(True)
        vfx.layer().setCornerRadius_(OVERLAY_CORNER_RADIUS)
        vfx.layer().setMasksToBounds_(True)
        content.addSubview_(vfx)

        # Label
        pad = 16
        lh  = 34
        ly  = (OVERLAY_HEIGHT - lh) / 2
        self._label = NSTextField.alloc().initWithFrame_(
            ((pad, ly), (OVERLAY_WIDTH - pad * 2, lh))
        )
        self._label.setEditable_(False)
        self._label.setBordered_(False)
        self._label.setDrawsBackground_(False)
        self._label.setTextColor_(NSColor.whiteColor())
        self._label.setFont_(
            NSFont.systemFontOfSize_weight_(OVERLAY_FONT_SIZE, 0.3)
        )
        self._label.setAlignment_(NSTextAlignmentCenter)
        self._label.setStringValue_("")
        # Truncate head so the newest words are always visible
        self._label.cell().setLineBreakMode_(4)   # NSLineBreakByTruncatingHead
        self._label.cell().setScrollable_(False)
        content.addSubview_(self._label)

        logger.info("[Overlay] built")

    # ── Public (thread-safe) ─────────────────────────────

    @objc.python_method
    def update(self, text: str):
        """Call from any thread — dispatches to main thread."""
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "applyText:", text or "", False
        )

    @objc.python_method
    def show(self):
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "doShow:", None, False
        )

    @objc.python_method
    def hide(self):
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "doHide:", None, False
        )

    # ── Main-thread selectors ────────────────────────────

    def applyText_(self, text):
        self._label.setStringValue_(text)

    def doShow_(self, _):
        self._panel.orderFront_(None)

    def doHide_(self, _):
        self._panel.orderOut_(None)
