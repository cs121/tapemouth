"""Build the engine and Sound Designer VST3s. Use --instruments for just the plug-ins, --tests for test fixtures."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VISUAL_STUDIO = "Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe"


def cmake():
    if found := shutil.which("cmake"):
        return found
    finder = Path("C:/Program Files (x86)/Microsoft Visual Studio/Installer/vswhere.exe")
    if finder.is_file():
        folder = subprocess.run([finder, "-latest", "-products", "*", "-property", "installationPath"],
                                capture_output=True, text=True, check=True).stdout.strip()
        if (path := Path(folder) / VISUAL_STUDIO).is_file():
            return path
    raise SystemExit("CMake is missing. Install it, or Visual Studio with the C++ workload.")


def main():
    if not (ROOT / "external" / "JUCE" / "CMakeLists.txt").is_file():
        raise SystemExit("JUCE is missing. Run: git submodule update --init --depth 1")
    program, target = cmake(), ROOT / "build" / "engine"
    subprocess.run([program, "-S", ROOT / "native", "-B", target, "-DCMAKE_BUILD_TYPE=Release"], check=True)
    wanted = ["instruments"]
    if "--instruments" not in sys.argv:
        wanted.append("aether-engine")
    if "--tests" in sys.argv:
        wanted.extend(("test-gain_VST3", "test-tone_VST3"))
    jobs = str(os.cpu_count() or 2)  # without a number, make starts every compiler at once and runs out of memory
    subprocess.run([program, "--build", target, "--config", "Release", "--target", *wanted, "--parallel", jobs], check=True)


if __name__ == "__main__":
    sys.exit(main())
