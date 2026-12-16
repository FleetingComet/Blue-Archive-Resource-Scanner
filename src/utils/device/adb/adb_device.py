from src.core.area import Size
from src.core.run_control import run_control
from src.core.script_transform import ScriptTransform
from src.utils.device.adb.adb_controller import ADBController
from src.utils.device.interfaces import DeviceController


class ADBDevice(DeviceController):
    def __init__(self, serial: str):
        self.adb = ADBController(serial=serial)
        self._transform: ScriptTransform | None = None

    @property
    def transform(self) -> ScriptTransform:
        if self._transform is None:
            raise RuntimeError("ADBDevice is not connected: call connect() first")
        return self._transform

    def connect(self, retries=3):
        if not self.adb.connect(retries=retries):
            return False

        # Determine screen size by capturing one dummy screenshot
        img = self.adb.capture_screenshot()
        if img is None:
            return False

        h, w = img.shape[:2]
        self._transform = ScriptTransform.for_screen(Size(w, h))
        return True

    def capture_screenshot(self):
        run_control.check()
        return self.adb.capture_screenshot()

    def tap(self, x: int, y: int, duration_ms: int = 100):
        run_control.check()
        dx, dy = self.transform.to_device(x, y)
        return self.adb.execute_command(f"shell input tap {int(dx)} {int(dy)}")

    def swipe(self, x1, y1, x2, y2, duration_ms=500):
        run_control.check()
        dx1, dy1 = self.transform.to_device(x1, y1)
        dx2, dy2 = self.transform.to_device(x2, y2)

        return self.adb.execute_command(
            f"shell input swipe {dx1} {dy1} {dx2} {dy2} {duration_ms}"
        )
