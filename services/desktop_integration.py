"""Start menu entry, file types and the check for a newer version. The program itself stays one portable folder."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.request

from app.config import APP_NAME, VERSION
from services.storage import atomic_write

RELEASES = "https://api.github.com/repos/cs121/tapemouth/releases/latest"
TYPES = {".afproj": f"{APP_NAME} Project", ".afpack": f"{APP_NAME} Project with Audio"}
CLASSES = r"Software\Classes"


def launch_command():
    """The program and its arguments, from the package or from the source folder."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    runner = Path(sys.executable).with_name("pythonw.exe") if os.name == "nt" else Path(sys.executable)
    return [str(runner), str(Path(__file__).resolve().parents[1] / "main.py")]


def program_id(suffix):
    return f"{APP_NAME}{suffix}"


# -------------------------------------------------------------------- Windows
def shortcut_path():
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk"


def write_shortcut(path, command):
    """Windows writes the file itself. The values travel as environment variables, so no path can act as code."""
    script = ("$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:TM_LINK); $link.TargetPath = $env:TM_TARGET; "
              "$link.Arguments = $env:TM_ARGUMENTS; $link.WorkingDirectory = $env:TM_FOLDER; $link.Save()")
    values = {"TM_LINK": str(path), "TM_TARGET": command[0], "TM_ARGUMENTS": subprocess.list2cmdline(command[1:]),
              "TM_FOLDER": str(Path(command[-1]).parent)}
    path.parent.mkdir(parents=True, exist_ok=True)
    shell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    done = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", script], env=os.environ | values,
                          creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, timeout=60)
    if done.returncode or not path.is_file():
        raise OSError("Windows could not create the Start menu entry.")


def write_types(command, root=CLASSES):
    import winreg

    line = subprocess.list2cmdline([*command, "%1"]).replace(" %1", ' "%1"')
    for suffix, name in TYPES.items():
        key = rf"{root}\{program_id(suffix)}"
        for path, field, value in ((key, "", name), (rf"{key}\DefaultIcon", "", f'"{command[0]}",0'),
                                   (rf"{key}\shell\open\command", "", line), (rf"{root}\{suffix}", "", program_id(suffix)),
                                   (rf"{root}\{suffix}\OpenWithProgids", program_id(suffix), "")):
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as handle:
                winreg.SetValueEx(handle, field, 0, winreg.REG_SZ, value)


def remove_types(root=CLASSES):
    """Remove only what belongs to this program. Another program may own the file type by now."""
    import winreg

    for suffix in TYPES:
        own = program_id(suffix)
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{root}\{suffix}", 0, winreg.KEY_ALL_ACCESS) as handle:
                if winreg.QueryValueEx(handle, "")[0] == own:
                    winreg.DeleteValue(handle, "")
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{root}\{suffix}\OpenWithProgids", 0, winreg.KEY_ALL_ACCESS) as handle:
                winreg.DeleteValue(handle, own)
        except OSError:
            pass
        for part in (r"\shell\open\command", r"\shell\open", r"\shell", r"\DefaultIcon", ""):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{root}\{own}{part}")
            except OSError:
                pass


def tell_explorer():
    import ctypes

    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # file types have changed


# ---------------------------------------------------------------------- Linux
def share():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def linux_files(command):
    globs = "".join(f'<mime-type type="application/x-tapemouth-{suffix[1:]}"><comment>{name}</comment><glob pattern="*{suffix}"/></mime-type>'
                    for suffix, name in TYPES.items())
    mime = "".join(f"application/x-tapemouth-{suffix[1:]};" for suffix in TYPES)
    line = " ".join('"' + re.sub(r'(["`$\\])', r"\\\1", part) + '"' for part in command)
    entry = (f"[Desktop Entry]\nType=Application\nName={APP_NAME}\nExec={line} %f\nIcon=tapemouth\n"
             f"Categories=AudioVideo;Audio;\nMimeType={mime}\n")
    return {share() / "applications" / "tapemouth.desktop": entry,
            share() / "mime" / "packages" / "tapemouth.xml":
                f'<?xml version="1.0"?><mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">{globs}</mime-info>'}


def refresh_linux():
    for tool, folder in (("update-desktop-database", "applications"), ("update-mime-database", "mime")):
        if shutil.which(tool):
            subprocess.run([tool, str(share() / folder)], capture_output=True, timeout=60)


# ----------------------------------------------------------------------- both
def installed():
    return (shortcut_path() if os.name == "nt" else share() / "applications" / "tapemouth.desktop").is_file()


def install():
    """Add the program to the menu of the desktop and open projects by double-click, for this user only."""
    command = launch_command()
    if os.name == "nt":
        write_shortcut(shortcut_path(), command)
        write_types(command)
        tell_explorer()
        return
    for path, text in linux_files(command).items():
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, text.encode())
    refresh_linux()


def uninstall():
    if os.name == "nt":
        shortcut_path().unlink(missing_ok=True)
        remove_types()
        tell_explorer()
        return
    for path in linux_files(launch_command()):
        path.unlink(missing_ok=True)
    refresh_linux()


def numbers(version):
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def newer_version():
    """(version, page) of a newer release, or None. Asked only when the user wants to know."""
    request = urllib.request.Request(RELEASES, headers={"User-Agent": APP_NAME, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=15) as answer:
        latest = json.loads(answer.read(1_000_000))
    return (latest["tag_name"].lstrip("v"), latest["html_url"]) if numbers(latest["tag_name"]) > numbers(VERSION) else None
