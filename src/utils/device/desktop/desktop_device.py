import pyautogui

from src.core.area import Size
from src.core.run_control import run_control
from src.core.script_transform import ScriptTransform
from src.utils.device.desktop.window_manager import WindowManager
from src.utils.device.interfaces import DeviceController

pyautogui.FAILSAFE = True


class DesktopDevice(DeviceController):
    def __init__(self, window_name="Blue Archive"):
        self.wm = WindowManager(window_name)
        self._transform: ScriptTransform | None = None

    @property
    def transform(self) -> ScriptTransform:
        if self._transform is None:
            raise RuntimeError("DesktopDevice is not connected: call connect() first")
        return self._transform

    def connect(self, _retries=0):
        """Desktop doesn't need this so we return True"""
        client = self.wm.get_client_region()
        self._transform = ScriptTransform.for_screen(
            Size(client.width, client.height),
        )
        return True

    def capture_screenshot(self):
        run_control.check()
        return self.wm.get_screenshot()

    def tap(self, x, y, _duration_ms=100):
        run_control.check()
        dx, dy = self.transform.to_device(x, y)

        # Add window position on monitor
        client = self.wm.get_client_region()
        monitor_x = client.x + dx
        monitor_y = client.y + dy

        pyautogui.click(monitor_x, monitor_y)
        return True

    def swipe(self, x1, y1, x2, y2, duration_ms=500):
        run_control.check()
        dx1, dy1 = self.transform.to_device(x1, y1)
        dx2, dy2 = self.transform.to_device(x2, y2)

        # Add window position on monitor
        client = self.wm.get_client_region()
        mon_x1, mon_y1 = client.x + dx1, client.y + dy1
        mon_x2, mon_y2 = client.x + dx2, client.y + dy2

        pyautogui.moveTo(mon_x1, mon_y1)
        pyautogui.dragTo(mon_x2, mon_y2, duration=duration_ms / 1000, button="left")
        return True
