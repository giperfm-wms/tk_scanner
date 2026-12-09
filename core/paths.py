import os
from pathlib import Path
import subprocess
import sys
import webbrowser


def get_app_dir() -> str:
    """Возвращает рабочую директорию приложения (рядом с .exe или корень проекта)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_path(rel_path: str) -> str:
    """Возвращает путь к ресурсу из папки assets (поддерживает PyInstaller --onefile)."""
    base = getattr(sys, "_MEIPASS", get_app_dir())
    return os.path.join(base, rel_path)


def open_file_in_os(path: str) -> None:
    """Открывает файл стандартной программой ОС (например, Excel)."""
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def open_file_in_browser(path: str) -> None:
    """Открывает файл (например, PDF) в браузере по умолчанию."""
    webbrowser.open(Path(path).resolve().as_uri())
