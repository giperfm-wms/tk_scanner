import tkinter as tk

from ui.main_window import TkScannerWindow
from ui.theme import enable_windows_dpi_awareness, register_bundled_fonts


def main() -> None:
    enable_windows_dpi_awareness()
    register_bundled_fonts()

    root = tk.Tk()
    TkScannerWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
