"""Language choices for Global and menu labels used by OCR."""

GLOBAL_LANGUAGE_LABELS: dict[str, str] = {
    "en": "English",
    "ko": "Korean (한국어)",
    "th": "Thai (ภาษาไทย)",
    "zh-TW": "Traditional Chinese (繁體中文)",
}

MENU_TAB_KEYWORDS: dict[str, tuple[str, ...]] = {
    "en": ("menu",),
    "ko": ("메뉴",),
    "th": ("เมนู",),
    "zh-TW": ("選單",),
}

SERVER_LANGUAGE_LABELS: dict[str, str] = {
    "jp": "Japanese (automatic)",
    "cn": "Chinese (automatic)",
}

SERVER_MENU_TAB_KEYWORDS: dict[str, tuple[str, ...]] = {
    "jp": ("メニュー",),
    "cn": ("菜单",),
}
