from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core import VideoNotesError, Workspace, process_item


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="video-notes", description="Local-first video note pipeline")
    root.add_argument("--workspace", type=Path, default=Path.cwd(), help="workspace directory")
    commands = root.add_subparsers(dest="command", required=True)

    commands.add_parser("init", help="initialize a workspace")
    add = commands.add_parser("add", help="add a YouTube or Vimeo URL")
    add.add_argument("url")
    commands.add_parser("list", help="show the queue")
    process = commands.add_parser("process", help="process queued videos")
    process.add_argument("--model", type=Path, help="whisper.cpp model; omit for metadata-only notes")
    process.add_argument("--id", help="process one queue item")
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    workspace = Workspace(args.workspace)
    try:
        if args.command == "init":
            workspace.init()
            print(f"Initialized {workspace.root}")
        elif args.command == "add":
            item = workspace.add(args.url)
            print(f"{item.id}\t{item.status}\t{item.url}")
        elif args.command == "list":
            for item in workspace.load():
                print(f"{item.id}\t{item.status}\t{item.title or '-'}\t{item.url}")
        elif args.command == "process":
            candidates = [x for x in workspace.load() if x.status in {"queued", "failed"}]
            if args.id:
                candidates = [x for x in workspace.load() if x.id == args.id]
            if not candidates:
                print("No matching queue items")
            succeeded = 0
            failed = 0
            for item in candidates:
                try:
                    note = process_item(workspace, item, args.model)
                    print(f"Created {note}")
                    succeeded += 1
                except Exception as exc:
                    print(f"error [{item.id}]: {exc}", file=sys.stderr)
                    failed += 1
            if candidates:
                print(f"Processed {succeeded}; failed {failed}")
            if failed:
                return 2
        return 0
    except VideoNotesError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
