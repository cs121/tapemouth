import argparse
import os

from app.config import APP_NAME


def main():
    parser = argparse.ArgumentParser(prog=APP_NAME)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--api", action="store_true", help="Start the local REST server")
    modes.add_argument("--check-desktop", action="store_true", help="Start, render and verify the desktop")
    args = parser.parse_args()
    if args.api:
        import uvicorn
        from api.main import app

        uvicorn.run(app, host="127.0.0.1", port=8765)
    else:
        if os.name == "nt":
            # Use sounddevice's bundled ASIO-capable PortAudio build on Windows.
            os.environ.setdefault("SD_ENABLE_ASIO", "1")
        from app.application import run

        raise SystemExit(run(check=args.check_desktop))


if __name__ == "__main__":
    main()

