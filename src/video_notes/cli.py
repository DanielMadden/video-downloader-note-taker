from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core import VideoNotesError, Workspace, download_video, extraction_url, process_item, validate_url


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
    download = commands.add_parser("download", help="download queued videos without processing")
    download.add_argument(
        "--id",
        action="append",
        help="download one queue item; repeat to select multiple items",
    )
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
        elif args.command == "download":
            candidates = workspace.load()
            if args.id:
                selected = set(args.id)
                candidates = [x for x in candidates if x.id in selected]
            if not candidates:
                print("No matching queue items")
            succeeded = 0
            reused = 0
            failed = 0
            downloaded_by_url: dict[str, tuple[str, Path]] = {}
            for item in candidates:
                try:
                    key = extraction_url(validate_url(item.url))
                    existing = downloaded_by_url.get(key)
                    if existing:
                        source_id, path = existing
                        print(f"Reused [{item.id}] from [{source_id}]: {path}")
                        reused += 1
                        continue
                    path = download_video(item, workspace.videos)
                    downloaded_by_url[key] = (item.id, path)
                    print(f"Downloaded [{item.id}]: {path}")
                    succeeded += 1
                except Exception as exc:
                    print(f"error [{item.id}]: {exc}", file=sys.stderr)
                    failed += 1
            if candidates:
                print(f"Downloaded {succeeded}; reused {reused}; failed {failed}")
            if failed:
                return 2
        return 0
    except VideoNotesError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
