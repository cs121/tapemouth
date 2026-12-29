"""Builds the audio engine with CMake: python native/build.py. With --tests also the plug-ins for tests/test_plugins.py."""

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
    wanted = ["aether-engine", *(("test-gain_VST3", "test-tone_VST3") if "--tests" in sys.argv else ())]
    subprocess.run([program, "--build", target, "--config", "Release", "--target", *wanted, "--parallel"], check=True)


if __name__ == "__main__":
    sys.exit(main())
