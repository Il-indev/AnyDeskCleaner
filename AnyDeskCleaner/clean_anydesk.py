import ctypes
import os
import queue
import shutil
import subprocess
import threading
import time
import tkinter as tk
from tkinter import ttk
from pathlib import Path

KEEP_NAME = "user.conf"
ANYDESK_APPDATA = Path(os.environ.get("APPDATA", "")) / "AnyDesk"


def show_error(message: str, title: str = "AnyDesk Cleaner") -> None:
    ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)


def acquire_single_instance() -> object | None:
    """Защита от одновременного запуска второй копии."""
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\AnyDeskCleanerMutex")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return mutex


def get_anydesk_pids() -> list[int]:
    """Возвращает список PID всех активных процессов, связанных с AnyDesk."""
    ps_cmd = (
        "Get-CimInstance Win32_Process | "
        "Where-Object { "
        "  $_.Name -and ($_.Name -like '*anydesk*') -and ($_.Name -notlike '*cleaner*') "
        "} | Select-Object -ExpandProperty ProcessId"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
        capture_output=True,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    pids: list[int] = []
    for line in res.stdout.splitlines():
        line = line.strip()
        if line.isdigit():
            pids.append(int(line))
    return pids


def kill_anydesk(timeout_sec: float = 6.0) -> None:
    """Надёжно завершает процессы AnyDesk по PID и ждёт их полной выгрузки."""
    deadline = time.monotonic() + timeout_sec

    while time.monotonic() < deadline:
        pids = get_anydesk_pids()
        if not pids:
            return

        for pid in pids:
            subprocess.run(
                ["taskkill", "/F", "/PID", str(pid), "/T"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

        time.sleep(0.3)

    remaining = get_anydesk_pids()
    if remaining:
        raise RuntimeError(f"Не удалось завершить процессы AnyDesk (PID: {remaining}).")


def clear_appdata(target_dir: Path, keep_file: str) -> None:
    """Удаляет всё внутри target_dir, кроме файла keep_file."""
    if not target_dir.exists() or not target_dir.is_dir():
        return

    for item in target_dir.iterdir():
        if item.name.lower() == keep_file.lower():
            continue

        for _ in range(8):
            try:
                if item.is_dir() and not item.is_symlink():
                    shutil.rmtree(item)
                else:
                    item.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.4)
        else:
            raise PermissionError(f"Файл или папка всё ещё заняты: {item.name}")


def find_anydesk_exe() -> Path | None:
    """Ищет исполняемый файл AnyDesk на Рабочем столе и в Загрузках."""
    home = Path.home()
    search_dirs = [
        home / "Desktop",
        Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop",
        home / "Downloads",
    ]

    for directory in search_dirs:
        if not directory.exists():
            continue
        for file in directory.glob("*.exe"):
            name_low = file.name.lower()
            if "anydesk" in name_low and "cleaner" not in name_low:
                return file
    return None


def start_anydesk(exe_path: Path) -> None:
    """Запускает портативный AnyDesk."""
    subprocess.Popen(
        [str(exe_path)],
        cwd=str(exe_path.parent),
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        close_fds=True,
    )


class ProgressWindow:
    def __init__(self, icon_path: Path | None = None) -> None:
        self.root = tk.Tk()
        self.root.title("AnyDesk Cleaner")
        self.root.geometry("360x120")
        self.root.resizable(False, False)
        self.root.configure(bg="#181a1f")
        self.root.attributes("-topmost", True)

        # Центрируем окно на экране
        self.root.update_idletasks()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() // 2) - (w // 2)
        y = (self.root.winfo_screenheight() // 2) - (h // 2)
        self.root.geometry(f"{w}x{h}+{x}+{y}")

        if icon_path and icon_path.exists():
            try:
                self.root.iconbitmap(default=str(icon_path))
            except Exception:
                pass

        # Запрещаем закрытие крестиком во время работы
        self.root.protocol("WM_DELETE_WINDOW", lambda: None)

        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "Clean.Horizontal.TProgressbar",
            troughcolor="#262a33",
            background="#e5484d",
            bordercolor="#181a1f",
            lightcolor="#e5484d",
            darkcolor="#e5484d",
            thickness=14,
        )

        self.status_var = tk.StringVar(value="Подготовка...")
        self.percent_var = tk.StringVar(value="0%")

        tk.Label(
            self.root,
            textvariable=self.status_var,
            bg="#181a1f",
            fg="#ebf0f8",
            font=("Segoe UI", 10),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(20, 8))

        self.progress = ttk.Progressbar(
            self.root,
            style="Clean.Horizontal.TProgressbar",
            orient="horizontal",
            mode="determinate",
            maximum=100,
            value=0,
        )
        self.progress.pack(fill="x", padx=20)

        tk.Label(
            self.root,
            textvariable=self.percent_var,
            bg="#181a1f",
            fg="#9aa3b2",
            font=("Segoe UI", 9),
            anchor="e",
        ).pack(fill="x", padx=20, pady=(6, 0))

        self.events: queue.Queue[tuple] = queue.Queue()
        self.target_value = 0.0
        self.current_value = 0.0

    def run_worker(self) -> None:
        threading.Thread(target=self._worker, daemon=True).start()
        self._poll()
        self.root.mainloop()

    def _smooth_set(self, value: float, text: str | None = None) -> None:
        self.events.put(("progress", value, text))

    def _worker(self) -> None:
        try:
            self._smooth_set(15, "Поиск AnyDesk...")
            exe_path = find_anydesk_exe()
            if not exe_path:
                self.events.put(("error", "Не найден файл AnyDesk (.exe) на Рабочем столе или в Загрузках."))
                return

            self._smooth_set(45, "Закрытие AnyDesk...")
            kill_anydesk()

            self._smooth_set(75, "Очистка кэша и данных...")
            clear_appdata(ANYDESK_APPDATA, KEEP_NAME)

            self._smooth_set(95, "Запуск AnyDesk с новым ID...")
            start_anydesk(exe_path)
            time.sleep(0.5)

            self._smooth_set(100, "Готово")
            time.sleep(0.25)
            self.events.put(("done", None, None))
        except Exception as exc:
            self.events.put(("error", f"Ошибка:\n{exc}"))

    def _poll(self) -> None:
        while not self.events.empty():
            kind, payload, extra = self.events.get_nowait()
            if kind == "progress":
                self.target_value = float(payload)
                if extra:
                    self.status_var.set(str(extra))
            elif kind == "done":
                self.progress["value"] = 100
                self.percent_var.set("100%")
                self.root.destroy()
                return
            elif kind == "error":
                self.root.destroy()
                show_error(str(payload))
                return

        # Плавная доводка полоски к целевому значению
        if self.current_value < self.target_value:
            step = max(0.8, (self.target_value - self.current_value) * 0.25)
            self.current_value = min(self.target_value, self.current_value + step)
            self.progress["value"] = self.current_value
            self.percent_var.set(f"{int(round(self.current_value))}%")

        self.root.after(20, self._poll)


def main() -> None:
    mutex = acquire_single_instance()
    if mutex is None:
        return

    icon_candidate = Path(__file__).resolve().parent / "icon.ico"
    app = ProgressWindow(icon_path=icon_candidate if icon_candidate.exists() else None)
    app.run_worker()


if __name__ == "__main__":
    main()