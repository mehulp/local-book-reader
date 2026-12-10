"""The launcher's Windows layer: processes, windows, message boxes and finding Edge.

Kept thin, with no decisions of its own: those are in reader.launcher, tested with a fake
of this. Only imported on Windows.
"""

import ctypes
import os
import subprocess
import winreg
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path

from reader.identity import APP_NAME

EDGE_CLASS = "Chrome_WidgetWin_1"  # the window class of every Chromium (and Electron) app's windows
EDGE_EXE = "msedge.exe"  # so the process behind the window must be Edge's
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SW_RESTORE = 9
MB_OK_ICONERROR = 0x10
APP_PATHS = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"

user32 = ctypes.WinDLL("user32", use_last_error=True)
EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class WindowsPlatform:
    def start_backend(self, command: list[str], log_file: Path) -> subprocess.Popen:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with log_file.open("wb") as log:  # the server keeps its own handle to it
            return subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
            )

    def find_edge(self) -> Path | None:
        candidates = [
            Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            for base in (os.environ.get(name) for name in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"))
            if base
        ]
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(root, APP_PATHS) as key:
                    candidates.append(Path(winreg.QueryValue(key, None)))
            except OSError:
                pass
        return next((path for path in candidates if path.is_file()), None)

    def start_edge(self, command: list[str]) -> None:
        subprocess.Popen(command)

    def window_exists(self, is_ours: Callable[[str], bool]) -> bool:
        return self._window(is_ours) is not None

    def bring_forward(self, is_ours: Callable[[str], bool]) -> bool:
        window = self._window(is_ours)
        if window is None:
            return False
        if user32.IsIconic(window):
            user32.ShowWindow(window, SW_RESTORE)
        user32.SetForegroundWindow(window)
        return True

    def show_error(self, message: str) -> None:
        user32.MessageBoxW(None, message, APP_NAME, MB_OK_ICONERROR)

    def _window(self, is_ours: Callable[[str], bool]) -> int | None:
        """A visible window of Edge's whose title `is_ours`, if there is one."""
        found: list[int] = []

        def visit(window: int, _: int) -> bool:
            if (
                user32.IsWindowVisible(window)
                and _text(user32.GetClassNameW, window) == EDGE_CLASS
                and is_ours(_text(user32.GetWindowTextW, window))
                and _process_name(window) == EDGE_EXE
            ):
                found.append(window)
                return False  # stop looking
            return True

        user32.EnumWindows(EnumWindowsProc(visit), 0)
        return found[0] if found else None


def _process_name(window: int) -> str:
    """The file name of the program that owns the window, in lower case ("" if unknown)."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if not kernel32.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
            return ""
        return Path(buffer.value).name.lower()
    finally:
        kernel32.CloseHandle(process)


def _text(getter, window: int) -> str:
    buffer = ctypes.create_unicode_buffer(512)
    getter(window, buffer, len(buffer))
    return buffer.value
