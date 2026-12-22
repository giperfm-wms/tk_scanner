import json
import os
from dataclasses import asdict, dataclass
from typing import Any, Dict


@dataclass
class AppSettings:
    sound_enabled: bool = True
    error_sound_file: str = "error-alert_sound.mp3"
    success_sound_enabled: bool = True
    success_sound_file: str = "good-ok_sound.wav"
    default_search_mode: str = "partial"   # "partial" | "exact"
    search_archive: bool = False
    auto_connect_com: bool = True
    com_baudrate: int = 9600
    auto_focus_input: bool = True
    show_closed_on_start: bool = False
    yandex_multiplace_by_repeat: bool = False
    sessions_sort_by: str = "date"         # "date" | "tk" | "status"
    sessions_sort_desc: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AppSettings":
        defaults = cls()
        return cls(
            sound_enabled=bool(data.get("sound_enabled", defaults.sound_enabled)),
            error_sound_file=str(data.get("error_sound_file", defaults.error_sound_file)),
            success_sound_enabled=bool(data.get("success_sound_enabled", defaults.success_sound_enabled)),
            success_sound_file=str(data.get("success_sound_file", defaults.success_sound_file)),
            default_search_mode=str(data.get("default_search_mode", defaults.default_search_mode))
            if data.get("default_search_mode") in ("partial", "exact")
            else defaults.default_search_mode,
            search_archive=bool(data.get("search_archive", defaults.search_archive)),
            auto_connect_com=bool(data.get("auto_connect_com", defaults.auto_connect_com)),
            com_baudrate=int(data.get("com_baudrate", defaults.com_baudrate) or defaults.com_baudrate),
            auto_focus_input=bool(data.get("auto_focus_input", defaults.auto_focus_input)),
            show_closed_on_start=bool(data.get("show_closed_on_start", defaults.show_closed_on_start)),
            yandex_multiplace_by_repeat=bool(data.get("yandex_multiplace_by_repeat", defaults.yandex_multiplace_by_repeat)),
            sessions_sort_by=str(data.get("sessions_sort_by", defaults.sessions_sort_by))
            if data.get("sessions_sort_by") in ("date", "tk", "status")
            else defaults.sessions_sort_by,
            sessions_sort_desc=bool(data.get("sessions_sort_desc", defaults.sessions_sort_desc)),
        )


class SettingsManager:
    """Сохраняет и загружает пользовательские настройки приложения."""

    def __init__(self, settings_path: str) -> None:
        self.settings_path = settings_path
        self.settings = AppSettings()

    def load(self) -> AppSettings:
        if os.path.exists(self.settings_path):
            try:
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self.settings = AppSettings.from_dict(data)
            except Exception:
                self.settings = AppSettings()
        else:
            self.settings = AppSettings()

        from core.sound import list_sound_files, resolve_sound_path
        if not resolve_sound_path(self.settings.error_sound_file):
            err_list = list_sound_files("error")
            if err_list:
                self.settings.error_sound_file = err_list[0]
        if not resolve_sound_path(self.settings.success_sound_file):
            good_list = list_sound_files("good")
            if good_list:
                self.settings.success_sound_file = good_list[0]
        return self.settings

    def save(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.settings_path)), exist_ok=True)
        tmp = f"{self.settings_path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.settings.to_dict(), f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.settings_path)

    def reset(self) -> AppSettings:
        self.settings = AppSettings()
        if os.path.exists(self.settings_path):
            try:
                os.remove(self.settings_path)
            except Exception:
                pass
        return self.settings
