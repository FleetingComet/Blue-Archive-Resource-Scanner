"""Game language choices and menu labels used by OCR."""

GLOBAL_LANGUAGE_LABELS: dict[str, str] = {
    "en": "English",
    "ko": "Korean (한국어)",
    "th": "Thai (ภาษาไทย)",
    "zh-TW": "Traditional Chinese (繁體中文)",
}

CN_LANGUAGE_LABEL = "Simplified Chinese (automatic)"

MENU_TAB_KEYWORDS: dict[str, tuple[str, ...]] = {
    "en": ("menu",),
    "ko": ("메뉴",),
    "th": ("เมนู",),
    "zh-TW": ("選單",),
    "zh-CN": ("菜单",),
}

SERVER_LANGUAGE_LABELS: dict[str, str] = {
    "ja": "Japanese (automatic)",
}

SERVER_MENU_TAB_KEYWORDS: dict[str, tuple[str, ...]] = {
    "jp": ("メニュー",),
}
