import ctypes
import os
import shutil
import subprocess
import sys
import threading
import uuid
from typing import List, Optional

from core.paths import get_app_dir, resource_path


def get_sounds_dirs() -> List[str]:
    """Возвращает пути к папке sounds (рядом с приложением и внутри ресурсов .exe)."""
    dirs = []
    app_sounds = os.path.join(get_app_dir(), "sounds")
    res_sounds = resource_path("sounds")
    for d in (app_sounds, res_sounds):
        if os.path.isdir(d) and d not in dirs:
            dirs.append(d)
    return dirs


def list_sound_files(category: Optional[str] = None) -> List[str]:
    """Возвращает аудиофайлы из sounds/.

    category:
      - 'error': файлы с префиксом 'error-' или 'error_'
      - 'good': файлы с префиксом 'good-' или 'good_'
      - None: все аудиофайлы
    """
    names = set()
    for d in get_sounds_dirs():
        try:
            for fn in os.listdir(d):
                low = fn.lower()
                if not low.endswith((".mp3", ".wav", ".ogg")):
                    continue
                if category == "error" and not (low.startswith("error-") or low.startswith("error_")):
                    continue
                if category == "good" and not (low.startswith("good-") or low.startswith("good_")):
                    continue
                names.add(fn)
        except Exception:
            continue
    return sorted(names)


def resolve_sound_path(file_name: str) -> Optional[str]:
    if not file_name:
        return None
    if os.path.isabs(file_name) and os.path.exists(file_name):
        return file_name
    for d in get_sounds_dirs():
        candidate = os.path.join(d, file_name)
        if os.path.exists(candidate):
            return candidate
    return None


def _play_windows(path: str) -> None:
    if path.lower().endswith(".wav"):
        try:
            import winsound  # type: ignore
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return
        except Exception:
            pass

    # Поддержка MP3 и WAV через встроенный Windows MCI
    alias = f"tksnd_{uuid.uuid4().hex[:8]}"
    try:
        winmm = ctypes.windll.winmm
        winmm.mciSendStringW(f'open "{path}" type mpegvideo alias {alias}', None, 0, None)
        winmm.mciSendStringW(f"play {alias} wait", None, 0, None)
        winmm.mciSendStringW(f"close {alias}", None, 0, None)
    except Exception:
        pass


def _play_unix(path: str) -> None:
    for cmd in (
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path],
        ["paplay", path],
        ["aplay", "-q", path],
        ["mpg123", "-q", path],
    ):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
                return
            except Exception:
                continue


def play_sound_async(file_name: str) -> None:
    """Воспроизводит звуковой файл в фоновом потоке без блокировки интерфейса."""
    path = resolve_sound_path(file_name)
    if not path:
        return

    def _worker() -> None:
        if sys.platform.startswith("win"):
            _play_windows(path)
        else:
            _play_unix(path)

    threading.Thread(target=_worker, daemon=True).start()
