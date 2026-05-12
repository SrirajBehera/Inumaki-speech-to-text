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
    NSTextView,
    NSScrollView,
    NSColor,
    NSFont,
    NSScreen,
    NSBackingStoreBuffered,
    NSStatusWindowLevel,
    NSTextAlignmentCenter,
    NSTextAlignmentLeft,
    NSVisualEffectView,
    NSVisualEffectBlendingModeBehindWindow,
    NSVisualEffectStateActive,
    NSViewWidthSizable,
    NSLineBreakByWordWrapping,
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

        pad = 20
        status_h = 20
        
        # Scrollable Text View
        # Increase Y origin and reduce height to accommodate bigger HUD
        sv_frame = ((pad, status_h + 12), (OVERLAY_WIDTH - pad * 2, OVERLAY_HEIGHT - status_h - pad - 12))
        scroll_view = NSScrollView.alloc().initWithFrame_(sv_frame)
        scroll_view.setDrawsBackground_(False)
        scroll_view.setHasVerticalScroller_(True)
        scroll_view.setHasHorizontalScroller_(False)
        scroll_view.setAutohidesScrollers_(True)

        content_size = scroll_view.contentSize()
        text_view = NSTextView.alloc().initWithFrame_(((0, 0), content_size))
        text_view.setMinSize_((0, 0))
        text_view.setMaxSize_((1e7, 1e7))
        text_view.setVerticallyResizable_(True)
        text_view.setHorizontallyResizable_(False)
        text_view.setAutoresizingMask_(NSViewWidthSizable)
        
        # Premium feel: add some padding inside the text area
        text_view.setTextContainerInset_((0, 5)) 
        
        text_view.textContainer().setContainerSize_((content_size.width, 1e7))
        text_view.textContainer().setWidthTracksTextView_(True)
        text_view.textContainer().setLineBreakMode_(NSLineBreakByWordWrapping)
        
        text_view.setEditable_(False)
        text_view.setSelectable_(False)
        text_view.setDrawsBackground_(False)
        text_view.setTextColor_(NSColor.whiteColor())
        # Use a slightly heavier font for readability
        text_view.setFont_(NSFont.systemFontOfSize_weight_(OVERLAY_FONT_SIZE, 0.4))
        text_view.setAlignment_(NSTextAlignmentLeft)
        
        scroll_view.setDocumentView_(text_view)
        content.addSubview_(scroll_view)
        self._text_view = text_view

        # Status Label
        self._status_label = NSTextField.alloc().initWithFrame_(
            ((pad, 8), (OVERLAY_WIDTH - pad * 2, status_h))
        )
        self._status_label.setEditable_(False)
        self._status_label.setBordered_(False)
        self._status_label.setDrawsBackground_(False)
        self._status_label.setTextColor_(NSColor.colorWithWhite_alpha_(1.0, 0.5))
        self._status_label.setFont_(NSFont.systemFontOfSize_(10))
        self._status_label.setAlignment_(NSTextAlignmentCenter)
        self._status_label.setStringValue_("Streaming: ON  |  LLM: ON")
        content.addSubview_(self._status_label)

        logger.info("[Overlay] built")

    # ── Public (thread-safe) ─────────────────────────────

    @objc.python_method
    def update(self, text: str):
        """Call from any thread — dispatches to main thread."""
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "applyText:", text or "", False
        )

    @objc.python_method
    def update_flags(self, streaming: bool, llm: bool):
        s_text = "ON" if streaming else "OFF"
        l_text = "ON" if llm else "OFF"
        text = f"Live Streaming: {s_text}  |  LLM Processing: {l_text}"
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "applyFlags:", text, False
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

    # ── Main thread selectors ────────────────────────────────

    def applyText_(self, text):
        self._text_view.setString_(text)
        self._text_view.scrollToEndOfDocument_(None)

    def applyFlags_(self, text):
        self._status_label.setStringValue_(text)

    def doShow_(self, _):
        self._panel.orderFront_(None)

    def doHide_(self, _):
        self._panel.orderOut_(None)
