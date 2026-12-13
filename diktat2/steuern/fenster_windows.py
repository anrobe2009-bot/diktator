"""Fensterabfrage unter Windows: Prozessname des Vordergrundfensters (GetForegroundWindow).

`ist_terminal` entscheidet, ob Strg+Umschalt+V statt Strg+V gilt. Windows Terminal, cmd und
PowerShell nehmen Strg+V an und zählen deshalb NICHT als Terminal im Sinne der Steuerung;
Terminals mit Strg+Umschalt+V als Einfügetaste stehen in TERMINALS.
"""

import logging
import os

logger = logging.getLogger("diktat2.steuern.fenster_windows")
TERMINALS = frozenset({"mintty.exe", "alacritty.exe", "wezterm-gui.exe", "kitty.exe",
                       "tabby.exe", "warp.exe"})
BEKANNT_STRG_V = frozenset({"windowsterminal.exe", "wt.exe", "cmd.exe", "powershell.exe",
                            "pwsh.exe", "conhost.exe", "openconsole.exe"})


def vordergrund_prozessname(api=None):
    """Kleingeschriebener Dateiname des Vordergrundprozesses oder leerer Text."""
    if api is not None:
        return api()
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    fenster = user32.GetForegroundWindow()
    if not fenster:
        return ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(fenster, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)    # QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        puffer = ctypes.create_unicode_buffer(1024)
        groesse = wintypes.DWORD(len(puffer))
        if not kernel32.QueryFullProcessImageNameW(handle, 0, puffer, ctypes.byref(groesse)):
            return ""
        return os.path.basename(puffer.value).lower()
    finally:
        kernel32.CloseHandle(handle)


def ist_terminal(api=None):
    try:
        name = vordergrund_prozessname(api)
    except OSError:
        logger.warning("Vordergrundfenster nicht abfragbar")
        return False
    logger.info("Einfügeziel Prozess=%s", name or "unbekannt")
    return name in TERMINALS
