import threading
from typing import Callable, List, Optional
import serial
import serial.tools.list_ports


def list_available_ports() -> List[str]:
    """Возвращает список доступных COM-портов, приоритет COM1..COM3 в начале."""
    ports = [p.device for p in serial.tools.list_ports.comports()]
    def _sort_key(dev: str):
        upper = dev.upper()
        if upper.startswith("COM") and upper[3:].isdigit():
            return (0, int(upper[3:]), dev)
        return (1, 0, dev)
    return sorted(ports, key=_sort_key)


class ComScanner:
    """Фоновый читатель штрихкодов с COM-порта."""

    def __init__(
        self,
        on_scan: Callable[[str], None],
        on_error: Callable[[str], None],
        baudrate: int = 9600,
    ) -> None:
        self._on_scan = on_scan
        self._on_error = on_error
        self._baudrate = baudrate
        self._serial: Optional[serial.Serial] = None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.port_name: Optional[str] = None

    @property
    def is_connected(self) -> bool:
        return self._serial is not None and self._serial.is_open

    def connect(self, port: str) -> None:
        self.disconnect()
        self._serial = serial.Serial(port=port, baudrate=self._baudrate, timeout=0.2)
        self.port_name = port
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def disconnect(self) -> None:
        self._stop_event.set()
        if self._serial is not None:
            try:
                if self._serial.is_open:
                    self._serial.close()
            except Exception:
                pass
            self._serial = None
        self.port_name = None

    def _read_loop(self) -> None:
        buf = bytearray()
        while not self._stop_event.is_set() and self._serial is not None:
            try:
                chunk = self._serial.read(128)
                if not chunk:
                    continue
                for b in chunk:
                    if b in (10, 13):  # \n или \r
                        if buf:
                            code = buf.decode("utf-8", errors="replace").strip()
                            buf.clear()
                            if code:
                                self._on_scan(code)
                    else:
                        buf.append(b)
            except Exception as exc:
                if not self._stop_event.is_set():
                    self._on_error(str(exc))
                break
