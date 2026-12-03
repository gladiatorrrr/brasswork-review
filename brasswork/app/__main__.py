"""Start the review app: python -m brasswork.app --input data --output output"""

import argparse
from pathlib import Path

import uvicorn

from brasswork.app.server import create_app


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m brasswork.app", description="Brasswork review web app.")
    parser.add_argument("--input", required=True, help="folder with applications.jsonl and areas.json (read-only)")
    parser.add_argument("--output", required=True, help="folder with the pipeline's output files")
    parser.add_argument("--db", default=None, help="SQLite file for staff decisions (default: <output>/decisions.db)")
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default 127.0.0.1: this computer only)")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    db_path = Path(args.db) if args.db else Path(args.output) / "decisions.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    app = create_app(args.input, args.output, db_path)
    print(f"Brasswork review app: http://{args.host}:{args.port}/  (decisions saved in {db_path}; Ctrl+C to stop)", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
