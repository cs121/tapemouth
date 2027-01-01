import argparse
import sys

from app.config import APP_NAME


def main():
    parser = argparse.ArgumentParser(prog=APP_NAME)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--api", action="store_true", help="Start the local REST server")
    modes.add_argument("--check-desktop", action="store_true", help="Start, render and verify the desktop")
    modes.add_argument("--stems", metavar="FOLDER", help=argparse.SUPPRESS)  # the program starts itself for this, see audio/stem_model.py
    parser.add_argument("project", nargs="?", help="Project to open")
    args = parser.parse_args()
    if args.stems:
        from audio.stem_model import work

        try:
            work(args.stems)
        except Exception as error:
            sys.exit(f"{type(error).__name__}: {error}".splitlines()[0])  # the window shows this line
    elif args.api:
        import uvicorn
        from api.main import app

        kwargs = {"host": "127.0.0.1", "port": 8765}
        if sys.stderr is None or sys.stdout is None:
            kwargs["log_config"] = None
        uvicorn.run(app, **kwargs)
    else:
        from app.application import run

        raise SystemExit(run(check=args.check_desktop, project=args.project))


if __name__ == "__main__":
    main()

