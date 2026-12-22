import threading
from ctypes import windll

import mss
import numpy as np
import win32con
import win32gui
from windows_capture import Frame, InternalCaptureControl, WindowsCapture

from src.core.area import Region, Size
from src.core.script_transform import ScriptTransform

# How long the first frame of a new capture session may take (it is a one-off
# per run; the window capture can take a couple of seconds to warm up).
FIRST_FRAME_TIMEOUT_S = 3.0


class WindowManager:
    PROCESS_PER_MONITOR_DPI_AWARE = 2

    def __init__(self, window_name: str):
        self.window_name = window_name
        # https://learn.microsoft.com/en-us/windows/win32/api/shellscalingapi/ne-shellscalingapi-process_dpi_awareness
        try:
            windll.shcore.SetProcessDpiAwareness(self.PROCESS_PER_MONITOR_DPI_AWARE)
        except Exception:  # noqa: BLE001
            try:
                windll.user32.SetProcessDPIAware(self.PROCESS_PER_MONITOR_DPI_AWARE)
            except Exception:  # noqa: BLE001, S110
                pass

        self.hwnd = self._find_window()
        self._last_known_region: Region | None = None
        self._bring_to_front()
        self._transform: ScriptTransform | None = None
        self._transform_size: tuple[int, int] | None = None

        # One capture thread for the whole run: starting a session per
        # screenshot costs 60-300ms each. Frames are copied into a reused
        # buffer as they arrive, and a screenshot just returns the latest one.
        self._capture: WindowsCapture | None = None
        self._capture_control = None
        self._frame_lock = threading.Lock()
        self._latest_frame: np.ndarray | None = None
        self._frame_ready = threading.Event()
        self._capture_closed = False

    def _find_window(self):
        hwnd = win32gui.FindWindow(None, self.window_name)
        if not hwnd:
            raise RuntimeError(f"Window '{self.window_name}' not found.")
        return hwnd

    def _bring_to_front(self):
        if win32gui.IsIconic(self.hwnd):  # Check if minimized
            win32gui.ShowWindow(self.hwnd, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(self.hwnd)

    def get_client_region(self) -> Region:
        """Returns the inner region of the window (minus borders)."""
        # left, top, right, bottom = win32gui.GetWindowRect(self.hwnd)
        _, _, w, h = win32gui.GetClientRect(self.hwnd)

        if w <= 0 or h <= 0:
            if self._last_known_region is not None:
                return self._last_known_region

            self._bring_to_front()
            _, _, w, h = win32gui.GetClientRect(self.hwnd)
            if w <= 0 or h <= 0:
                raise RuntimeError(
                    f"'{self.window_name}' has no visible client area "
                    "(minimized?) and no prior region to fall back on."
                )

        # Find where the (0,0) of the game area is on the monitor
        point = win32gui.ClientToScreen(self.hwnd, (0, 0))
        region = Region(x=point[0], y=point[1], width=w, height=h)
        self._last_known_region = region

        return region

    def get_transform(self) -> ScriptTransform:
        """Script mapping for the current client area.

        Rebuilt when the client size changes, so taps and swipes stay correct
        after the window is resized.
        """
        region = self.get_client_region()
        size = (region.width, region.height)
        if self._transform is None or self._transform_size != size:
            self._transform = ScriptTransform.for_screen(Size(*size))
            self._transform_size = size
        return self._transform

    def _start_capture(self) -> bool:
        """Start the capture thread once. False when it cannot be started."""
        if self._capture is not None:
            return not self._capture_closed
        try:
            capture = WindowsCapture(
                window_hwnd=self.hwnd, cursor_capture=False, draw_border=False
            )

            @capture.event
            def on_frame_arrived(frame: Frame, control: InternalCaptureControl):
                # The native buffer is only valid inside this callback, so the
                # frame is copied out. A fresh copy per frame (never written to
                # again) keeps readers safe without holding the lock.
                image = frame.convert_to_bgr().frame_buffer.copy()
                with self._frame_lock:
                    self._latest_frame = image
                self._frame_ready.set()

            @capture.event
            def on_closed():
                self._capture_closed = True
                self._frame_ready.set()

            self._capture_control = capture.start_free_threaded()
            self._capture = capture
            return True
        except Exception:  # noqa: BLE001 - fall back to mss below
            self._capture = None
            self._capture_closed = True
            return False

    def get_screenshot(self) -> np.ndarray:
        """The latest frame of the window, captured continuously in the background."""
        if self._start_capture() and self._frame_ready.wait(FIRST_FRAME_TIMEOUT_S):
            with self._frame_lock:
                image = self._latest_frame
            if image is not None:
                return self._crop_to_client(image)
        return self._capture_mss()

    def _crop_to_client(self, image: np.ndarray) -> np.ndarray:
        client = self.get_client_region()
        img_h, img_w = image.shape[:2]

        diff_w = max(img_w - client.width, 0)
        diff_h = max(img_h - client.height, 0)

        offset_x = max(diff_w // 2, 0)
        offset_y = max(diff_h - 1, 0)

        return image[
            offset_y : offset_y + client.height,
            offset_x : offset_x + client.width,
        ].copy()

    def _capture_mss(self):
        reg = self.get_client_region()
        with mss.mss() as sct:
            monitor = {
                "top": reg.y,
                "left": reg.x,
                "width": reg.width,
                "height": reg.height,
            }
            return np.array(sct.grab(monitor))[:, :, :3]
