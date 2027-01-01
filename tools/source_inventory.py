"""Offline, read-only inventory for a source tree, independent of the player DB."""
import argparse
import json
import os
import stat
import sys
import unicodedata
from collections import Counter
from pathlib import Path

AUDIO = set("mp3 flac wav wave ape m4a aac alac wma ogg opus dsf dff aiff aif tak tta wv mka".split())
VIDEO = set("mp4 m4v mkv webm mov avi mpeg mpg flv ts vob wmv 3gp m2ts rmvb dat mts f4v".split())
MEDIA = {"音频": ("audio", AUDIO), "视频": ("video", VIDEO)}
SKIP = {"@eaDir", "#recycle", "#snapshot", ".snapshot", "@tmp"}
TEMP = {"tmp", "part", "partial", "downloading", "crdownload"}


def inventory(root):
    """Stream entries. IDs are local to this scan and cannot identify a recording."""
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Please select a real source folder")
    seen = {}
    for folder, (kind, allowed) in MEDIA.items():
        base = root / folder
        if base.is_symlink():
            raise ValueError(f"Symlink root: {folder}")
        if not base.is_dir():
            if folder == "音频":
                raise ValueError("Missing audio directory")
            continue
        stack = [base]
        while stack:
            path = stack.pop()
            with os.scandir(path) as scan:
                entries = sorted(scan, key=lambda e: e.name)
            folded = set()
            for entry in entries:
                if entry.name.startswith(".") or entry.name in SKIP:
                    continue
                rel = Path(entry.path).relative_to(root).as_posix()
                key = unicodedata.normalize("NFC", entry.name).casefold()
                row = dict(path=rel, category=rel.split("/")[1] if rel.count("/") > 1 else "")
                if key in folded:
                    yield dict(row, state="name_conflict")
                    continue
                folded.add(key)
                if entry.is_symlink():
                    yield dict(row, state="symlink")
                    continue
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                    continue
                # Windows DirEntry.stat may return zero device and file numbers.
                data = os.stat(entry.path, follow_symlinks=False)
                if not stat.S_ISREG(data.st_mode):
                    yield dict(row, state="special")
                    continue
                ext = Path(entry.name).suffix[1:].lower()
                if ext in TEMP:
                    yield dict(row, state="incomplete")
                    continue
                if not data.st_size:
                    yield dict(row, state="empty")
                    continue
                if ext not in allowed:
                    yield dict(row, state="misplaced" if ext in AUDIO | VIDEO else "attachment")
                    continue
                fp = (data.st_dev, data.st_ino)
                if data.st_ino and fp in seen:
                    yield dict(row, state="alias", other_path=seen[fp])
                    continue
                if data.st_ino:
                    seen[fp] = rel
                yield dict(row, state="indexed", kind=kind, size=data.st_size, mtime_ns=data.st_mtime_ns)


def main():
    parser = argparse.ArgumentParser(description="Inspect 音频 and 视频. Does not write or start the player.")
    parser.add_argument("source", type=Path)
    parser.add_argument("--rows", action="store_true", help="Emit relative paths in JSONL. Keep the result private.")
    args = parser.parse_args()
    counts = Counter()
    try:
        for row in inventory(args.source):
            counts[row.get("kind", row["state"])] += 1
            if args.rows:
                print(json.dumps(row, ensure_ascii=True))
    except (ValueError, OSError) as exc:
        print(json.dumps(dict(complete=False, reason=str(exc))), file=sys.stderr)
        return 2
    print(json.dumps(dict(complete=True, counts=counts)))
    return int(not counts["audio"] or any(counts[k] for k in ("name_conflict", "empty", "misplaced", "symlink", "special", "incomplete")))


if __name__ == "__main__":
    sys.exit(main())
