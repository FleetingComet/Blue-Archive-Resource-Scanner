from enum import Enum
from typing import Any

from pydantic import BaseModel, field_validator, model_validator
from rich.console import Console

from src.constants.game_language import (
    CN_LANGUAGE_LABEL,
    GLOBAL_LANGUAGE_LABELS,
    MENU_TAB_KEYWORDS,
    SERVER_LANGUAGE_LABELS,
    SERVER_MENU_TAB_KEYWORDS,
)
from src.core.paths import Path_Config, PathConfig
from src.utils.data.io import CorruptJSONError, read_json_or, write_json

console = Console()


class TargetPlatform(str, Enum):
    EMULATOR = "emulator"
    DEVICE = "device"
    DESKTOP = "desktop"


class OCREngine(str, Enum):
    RAPIDOCR = "rapidocr"


class GameServer(str, Enum):
    GLOBAL = "global"
    JP = "jp"
    CN = "cn"

    @classmethod
    def parse(cls, value: Any) -> "GameServer":
        """The server for a raw setting value, GLOBAL when it is not one."""
        try:
            return cls(value)
        except (TypeError, ValueError):
            return cls.GLOBAL

    @property
    def name_field(self) -> str:
        """Database field holding this server's name."""
        return {
            GameServer.GLOBAL: "name",
            GameServer.JP: "name_jp",
            GameServer.CN: "name_cn",
        }[self]

    @property
    def window_title(self) -> str:
        """Title of this server's desktop (PC client) window."""
        return {
            GameServer.GLOBAL: "Blue Archive",
            GameServer.JP: "ブルーアーカイブ",
            GameServer.CN: "蔚蓝档案",
        }[self]

    def name_of(self, source: Any) -> str:
        """This server's name for a database row/object, English as fallback."""

        def get(key: str) -> Any:
            if isinstance(source, dict):
                return source.get(key)
            return getattr(source, key, None)

        return get(self.name_field) or get("name") or ""


class AppSettings(BaseModel):
    """User-adjustable settings saved in config/settings.json"""

    # ADB Settings. adb_serial is None when unused (desktop mode) or unset;
    # the ADB device factory reports a missing serial in ADB mode.
    adb_serial: str | None = (
        "127.0.0.1:16384"  # e.g. "123456789A123456" or "localhost:16384" or "127.0.0.1:16384", 16384 is default MuMu Player 12 port
    )
    adb_retries: int = 3  # Retries the connection up to retries times (default 3).

    wait_multiplier: float = 1.0
    wait_screen_nav_multiplier: float = 2.0

    # Download the community data before a run ("Update data" in the GUI).
    update_data_on_start: bool = False
    target_platform: TargetPlatform = TargetPlatform.EMULATOR

    # Global has a language choice. JP and CN use their server language.
    language: str = "en"
    # Which game server the connected client belongs to. Only JP has
    # Deep Consultation EX levels above 5 so far; default stays global.
    server: GameServer = GameServer.GLOBAL
    debug: bool = False

    # GUI artwork is always loaded locally.
    # Empty means Path_Config.local_images.
    local_image_dir: str = ""
    data_update_retries: int = 3

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_keys(cls, data):
        if isinstance(data, dict):
            # Old configs stored adb_host/adb_port - synthesise adb_serial once.
            if not data.get("adb_serial") and data.get("adb_host"):
                data["adb_serial"] = f"{data['adb_host']}:{data['adb_port']}"
            data.pop("adb_host", None)
            data.pop("adb_port", None)
            # The data update used to be called "sync".
            if "enable_sync" in data:
                data.setdefault("update_data_on_start", data.pop("enable_sync"))
            if "data_sync_retries" in data:
                data.setdefault("data_update_retries", data.pop("data_sync_retries"))
        return data

    @field_validator("adb_serial")
    @classmethod
    def _clean_serial(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("language", mode="before")
    @classmethod
    def _migrate_language(cls, value: str) -> str:
        aliases = {"kr": "ko", "zh": "zh-TW", "jp": "ja"}
        value = aliases.get(value, value)
        if value not in GLOBAL_LANGUAGE_LABELS and value not in {"ja", "zh-CN"}:
            raise ValueError("Unsupported game language")
        return value

    @model_validator(mode="after")
    def _select_server_language(self) -> "AppSettings":
        if self.server is GameServer.JP:
            self.language = "ja"
        elif self.server is GameServer.CN:
            self.language = "zh-CN"
        elif (
            self.server is GameServer.GLOBAL
            and self.language not in GLOBAL_LANGUAGE_LABELS
        ):
            self.language = "en"
        return self

    @property
    def language_label(self) -> str:
        if self.server is GameServer.JP:
            return SERVER_LANGUAGE_LABELS[self.language]
        if self.server is GameServer.CN:
            return CN_LANGUAGE_LABEL
        return GLOBAL_LANGUAGE_LABELS[self.language]

    @property
    def menu_tab_keywords(self) -> tuple[str, ...]:
        if self.server is GameServer.JP:
            return SERVER_MENU_TAB_KEYWORDS[self.server.value]
        return MENU_TAB_KEYWORDS[self.language]


def apply_updates(settings: AppSettings, updates: dict[str, Any]) -> AppSettings:
    """A validated copy of ``settings`` with only ``updates`` changed.

    Applying a wizard's change set this way keeps every option the wizard
    does not ask about, and unlike ``model_copy(update=...)`` the merged
    values are validated (unknown keys are rejected, not silently dropped).
    """
    unknown = set(updates) - set(AppSettings.model_fields)
    if unknown:
        raise ValueError(f"Unknown setting(s): {', '.join(sorted(unknown))}")

    return AppSettings(**{**settings.model_dump(), **updates})


class ConfigManager:
    """The project's source of truth for settings."""

    _instance = None

    @classmethod
    def get(cls) -> "ConfigManager":
        if cls._instance is None:
            cls._instance = cls(path_config=Path_Config)
        return cls._instance

    def __init__(self, path_config: PathConfig):
        self._path_config = path_config
        self.settings: AppSettings = self.load()
        self.OCR_ENGINE = OCREngine.RAPIDOCR.value  # for future

    def load(self) -> AppSettings:
        try:
            data = read_json_or(self._path_config.SETTINGS_FILE, {})
        except (CorruptJSONError, OSError) as e:
            console.print(f"[yellow]{e} - using defaults[/yellow]")
            return AppSettings()

        if not data:
            return AppSettings()

        try:
            return AppSettings(**data)
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]Invalid settings ({e}) - using defaults[/yellow]")
            return AppSettings()

    def save(self, settings: AppSettings):
        self.settings = settings
        write_json(self._path_config.SETTINGS_FILE, self.settings.model_dump())


# Global instance
Config = ConfigManager.get()


def current_server() -> GameServer:
    """The configured server (parsed, so a raw string setting still works)."""
    return GameServer.parse(Config.settings.server)
