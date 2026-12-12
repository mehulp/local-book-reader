"""The Windows layer: for the launcher, processes, windows, message boxes and finding
Edge; for the server, the folder picker.

Kept thin, with no decisions of its own: those are in reader.launcher and reader.settings,
tested with fakes of this. Only imported on Windows.
"""

import ctypes
import os
import subprocess
import threading
import uuid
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
MB_OK_ICONINFORMATION = 0x40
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
ole32 = ctypes.WinDLL("ole32", use_last_error=True)
ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
ole32.CoInitializeEx.restype = ctypes.c_long
ole32.CoUninitialize.argtypes = []
ole32.CoCreateInstance.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
]
ole32.CoCreateInstance.restype = ctypes.c_long
ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

# The folder picker is the Common Item Dialog (IFileOpenDialog) in its folder-picking mode,
# called through its COM vtable. Methods by their place in it:
RELEASE = 2  # IUnknown
SHOW = 3  # IModalWindow
SET_OPTIONS, GET_OPTIONS, SET_TITLE, GET_RESULT = 9, 10, 17, 20  # IFileDialog
GET_DISPLAY_NAME = 5  # IShellItem
COINIT_APARTMENTTHREADED = 0x2
CLSCTX_INPROC_SERVER = 0x1
FOS_PICKFOLDERS = 0x20
FOS_FORCEFILESYSTEM = 0x40  # only real folders, which have a path
SIGDN_FILESYSPATH = 0x80058000
CANCELLED = 0x800704C7  # HRESULT_FROM_WIN32(ERROR_CANCELLED)
FILE_OPEN_DIALOG = uuid.UUID("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")  # its CLSID
I_FILE_OPEN_DIALOG = uuid.UUID("D57C7288-D4AD-4768-BE02-9D969532D960")
PICKER_TITLE = "Choose the Library Root"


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
        return _edge_window(is_ours) is not None

    def bring_forward(self, is_ours: Callable[[str], bool]) -> bool:
        window = _edge_window(is_ours)
        if window is None:
            return False
        if user32.IsIconic(window):
            user32.ShowWindow(window, SW_RESTORE)
        user32.SetForegroundWindow(window)
        return True

    def show_error(self, message: str) -> None:
        user32.MessageBoxW(None, message, APP_NAME, MB_OK_ICONERROR)

    def show_info(self, message: str) -> None:
        user32.MessageBoxW(None, message, APP_NAME, MB_OK_ICONINFORMATION)


class WindowsFolderPicker:
    """Windows' own folder picker, owned by the reader's window (`is_ours` knows its
    title), so it opens in front of it and the reader waits while it's open."""

    def __init__(self, is_ours: Callable[[str], bool]) -> None:
        self._is_ours = is_ours

    def choose_folder(self) -> Path | None:
        # On a thread of its own: the picker needs COM set up for windows on its thread,
        # which a server's worker thread may already have set up otherwise.
        answer: dict = {}

        def pick() -> None:
            try:
                answer["folder"] = self._pick()
            except BaseException as error:
                answer["error"] = error

        thread = threading.Thread(target=pick, name="folder picker")
        thread.start()
        thread.join()
        if "error" in answer:
            raise answer["error"]
        return answer["folder"]

    def _pick(self) -> Path | None:
        _check(ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED))
        try:
            dialog = ctypes.c_void_p()
            _check(ole32.CoCreateInstance(
                _guid(FILE_OPEN_DIALOG), None, CLSCTX_INPROC_SERVER, _guid(I_FILE_OPEN_DIALOG), ctypes.byref(dialog)
            ))
            try:
                options = wintypes.DWORD()
                _check(_method(dialog, GET_OPTIONS, ctypes.POINTER(wintypes.DWORD))(ctypes.byref(options)))
                _check(_method(dialog, SET_OPTIONS, wintypes.DWORD)(options.value | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM))
                _check(_method(dialog, SET_TITLE, wintypes.LPCWSTR)(PICKER_TITLE))
                shown = _method(dialog, SHOW, wintypes.HWND)(_edge_window(self._is_ours))
                if shown & 0xFFFFFFFF == CANCELLED:
                    return None
                _check(shown)
                item = ctypes.c_void_p()
                _check(_method(dialog, GET_RESULT, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(item)))
                try:
                    name = ctypes.c_void_p()
                    _check(_method(item, GET_DISPLAY_NAME, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p))(
                        SIGDN_FILESYSPATH, ctypes.byref(name)
                    ))
                    try:
                        return Path(ctypes.wstring_at(name.value))
                    finally:
                        ole32.CoTaskMemFree(name)
                finally:
                    _method(item, RELEASE)()
            finally:
                _method(dialog, RELEASE)()
        finally:
            ole32.CoUninitialize()


def _method(interface: ctypes.c_void_p, index: int, *argument_types) -> Callable:
    """The COM method at `index` in the interface's vtable, ready to call."""
    vtable = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    method = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argument_types)(vtable[index])
    return lambda *arguments: method(interface, *arguments)


def _guid(value: uuid.UUID) -> ctypes.Array:
    return (ctypes.c_ubyte * 16).from_buffer_copy(value.bytes_le)


def _check(result: int) -> None:
    if result < 0:
        raise OSError(f"The folder picker failed (HRESULT {result & 0xFFFFFFFF:#010x})")


def _edge_window(is_ours: Callable[[str], bool]) -> int | None:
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
