import sys

from src.core.config import AppSettings, GameServer, TargetPlatform
from src.utils.device.adb.adb_device import ADBDevice
from src.utils.device.interfaces import DeviceController
from src.utils.log import get_logger

logger = get_logger("device")


def create_device(settings: AppSettings) -> DeviceController:
    platform_ = settings.target_platform
    if isinstance(platform_, TargetPlatform):
        platform_ = platform_.value

    if platform_ == TargetPlatform.DESKTOP.value:
        # Imported lazily on purpose: the desktop backend depends on Windows-only
        # modules (pywin32 / windows-capture), so a module-level import here would
        # make even ADB mode fail to start on Linux/macOS.
        if sys.platform != "win32":
            raise ValueError(
                "Desktop mode captures the Blue Archive PC client window and is "
                "only supported on Windows. On this OS, use an emulator or "
                "device over ADB instead."
            )
        from src.utils.device.desktop.desktop_device import DesktopDevice

        # The window title is per-server (GameServer.window_title).
        server = GameServer.parse(settings.server)
        window_name = server.window_title
        logger.info(
            f"Desktop mode selected (server={server.value}, window={window_name!r})."
        )
        return DesktopDevice(window_name=window_name)
    if platform_ in (TargetPlatform.EMULATOR.value, TargetPlatform.DEVICE.value):
        if not settings.adb_serial:
            raise ValueError(
                "adb_serial is empty - re-run the wizard with -e / --edit."
            )
        logger.info(f"ADB target: {settings.adb_serial}")
        return ADBDevice(serial=settings.adb_serial)
    raise ValueError(f"Unknown target_platform: {settings.target_platform!r}")
