import argparse

from app.config import APP_NAME


def main():
    parser = argparse.ArgumentParser(prog=APP_NAME)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--api", action="store_true", help="Start the local REST server")
    modes.add_argument("--check-desktop", action="store_true", help="Start, render and verify the desktop")
    parser.add_argument("project", nargs="?", help="Project to open")
    args = parser.parse_args()
    if args.api:
        import uvicorn
        from api.main import app

        uvicorn.run(app, host="127.0.0.1", port=8765)
    else:
        from app.application import run

        raise SystemExit(run(check=args.check_desktop, project=args.project))


if __name__ == "__main__":
    main()

