import argparse
from pathlib import Path

import uvicorn

from src.web.app import PROJECT, create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local Cookbook web app")
    parser.add_argument("--workspace", type=Path, default=PROJECT, help="directory containing data/ and assets/")
    parser.add_argument("--port", type=int, default=8765, help="browser port (default 8765)")
    parser.add_argument("--browser-channel", choices=("chrome", "msedge", "chromium"))
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    app = create_app(args.workspace, browser_channel=args.browser_channel)
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, ws="none")


if __name__ == "__main__":
    main()
