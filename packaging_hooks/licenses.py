"""Collects the licence texts of everything the package contains: python packaging_hooks/licenses.py <folder>."""

from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
import re
import shutil
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[1]
LICENCE = re.compile(r"(licen[cs]e|copying|notice|authors)[^/]*$", re.IGNORECASE)


def bundled():
    """The runtime requirements with everything they need, and what PyInstaller itself adds."""
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").split()
    waiting, found = [*lines, "pyinstaller", "setuptools"], {}
    while waiting:
        name = re.match(r"[\w.-]+", waiting.pop()).group().lower().replace("_", "-")
        if name in found or name == "pytest":
            continue
        try:
            found[name] = distribution(name)
        except PackageNotFoundError:
            continue
        waiting += [entry for entry in found[name].requires or () if "extra ==" not in entry]
    return found


def main():
    target = Path(sys.argv[1])
    shutil.rmtree(target, ignore_errors=True)
    for name, package in bundled().items():
        if name.startswith(("pyside6", "shiboken6")):
            continue  # Their wheels hold only the commercial text. Qt is used under the LGPL, added below.
        for file in package.files or ():
            if LICENCE.search(file.as_posix()) and file.suffix not in (".py", ".pyc"):
                copy = target / name / "_".join(file.parts[1:] or file.parts)
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file.locate(), copy)
        if not (target / name).is_dir():
            print("No licence text in", name)
    (target / "qt").mkdir()
    for file in (target / "verovio").glob("*COPYING*"):
        shutil.copyfile(file, target / "qt" / file.name.removeprefix("licenses_"))
    places = Path(sys.base_prefix), Path(sysconfig.get_path("stdlib"))
    shutil.copyfile(next(place / "LICENSE.txt" for place in places if (place / "LICENSE.txt").is_file()), target / "python.txt")
    juce = ROOT / "external" / "JUCE"
    for file in (juce / "LICENSE.md", *(juce / "modules").rglob("*")):
        if file.is_file() and re.match(r"(licen[cs]e|copying)", file.name, re.IGNORECASE):
            copy = target / "juce" / "_".join(file.relative_to(juce).parts)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, copy)


if __name__ == "__main__":
    main()
