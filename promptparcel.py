"""Pack explicitly selected files into one Markdown document, offline."""

import argparse
import json
import re
import sys
from pathlib import Path

CREDENTIAL_PATTERN = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?:gh[pousr]_|github_pat_|sk-)[\w-]{16,}|"
    r"""(?i:\b(?:password|passwd|api[_-]?key|secret|token|access_token)["']?\s*[:=]\s*\S)"""
)
BLOCKED = {".git", ".aws", ".ssh", ".npmrc", ".pypirc", ".netrc",
           "id_rsa", "id_ed25519", "credentials", "credentials.json"}


def interval(value):
    if not re.fullmatch(r"[1-9][0-9]*:[1-9][0-9]*", value):
        raise argparse.ArgumentTypeError("use START:END, e.g. 3:12")
    start, end = map(int, value.split(":"))
    if end < start:
        raise argparse.ArgumentTypeError("end precedes start")
    return start, end


def section(name, limit, span=None, number=False):
    path = Path(name)
    if path.anchor or ".." in path.parts or ":" in name:
        raise ValueError("use a relative file inside the current directory")
    for part in path.parts:
        lower = part.lower().rstrip(" .")
        if lower in BLOCKED or lower.startswith(".env") or lower.endswith(
                (".pem", ".key", ".pfx", ".p12", ".jks")):
            raise ValueError("sensitive path")
    label = path.as_posix()
    if not label.isprintable() or chr(96) in label:
        raise ValueError("unsupported file name")
    current = Path.cwd()
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("symbolic link")
    if not current.resolve().is_relative_to(Path.cwd().resolve()) or not path.is_file():
        raise ValueError("expected a regular file under the current directory")
    with path.open("rb") as source:
        cap = 8 * 1024 * 1024 if span else limit
        raw = source.read(cap + 1)
    if len(raw) > cap:
        raise ValueError("excerpt source exceeds 8 MiB" if span else "over budget")
    if b"\0" in raw:
        raise ValueError("binary file")
    body = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    if CREDENTIAL_PATTERN.search(body):
        raise ValueError("possible secret")
    start = 1
    suffix = ""
    if span or number:
        lines = body.removesuffix("\n").split("\n") if body else []
        if span:
            start, end = span
            if end > len(lines):
                raise ValueError(f"only {len(lines)} lines available")
            lines = lines[start - 1:end]
            suffix = f" (lines {start}-{end})"
        if number:
            lines = [f"{i} | {line}" for i, line in enumerate(lines, start)]
        body = "".join(line + "\n" for line in lines)
    tick = chr(96)
    longest = max((len(m[0]) for m in re.finditer(tick + "+", body)), default=0)
    fence = tick * max(3, longest + 1)
    lang = re.sub("[^a-z0-9]", "", path.suffix.lower())[:16]
    lang = {"py": "python", "js": "javascript", "ts": "typescript"}.get(lang, lang)
    if body and not body.endswith("\n"):
        body += "\n"
    return f"## {tick}{label}{tick}{suffix}\n\n{fence}{lang}\n{body}{fence}\n\n".encode()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", help="relative paths, in review order")
    parser.add_argument("--budget", type=int, default=64000, help="maximum UTF-8 bytes")
    parser.add_argument("--version", action="version", version="PromptParcel 0.2.0")
    parser.add_argument("--lines", type=interval, metavar="START:END",
                        help="select inclusive lines from one file")
    parser.add_argument("--number", action="store_true", help="show source line numbers")
    preview = parser.add_mutually_exclusive_group()
    preview.add_argument("--preview", action="store_true", help="show only the manifest")
    preview.add_argument("--json", action="store_true", help="preview sizes as JSON")
    parser.add_argument("-o", "--output", type=Path, help="create a new Markdown file")
    args = parser.parse_args(argv)
    if args.budget < 1:
        parser.error("budget must be positive")
    if args.lines and len(args.files) != 1:
        parser.error("--lines requires exactly one file")
    manifest = []
    bundle = bytearray()
    for name in dict.fromkeys(args.files):
        try:
            block = section(name, args.budget - len(bundle), args.lines, args.number)
            if len(bundle) + len(block) > args.budget:
                raise ValueError("over budget including Markdown")
        except (ValueError, OSError, OverflowError, RuntimeError) as exc:
            parser.error(f"{name!r} failed validation ({exc})")
        bundle.extend(block)
        manifest.append({"path": name, "bytes": len(block)})
    if args.json:
        print(json.dumps({"files": manifest, "bytes": len(bundle), "budget": args.budget}))
        return
    for item in manifest:
        print(f"{item['bytes']:>8} B  {item['path']}", file=sys.stderr)
    print(f"{len(bundle)} / {args.budget} bytes", file=sys.stderr)
    if args.preview:
        return
    if args.output:
        try:
            with args.output.open("xb") as target:
                target.write(bundle)
        except OSError as exc:
            parser.error(str(exc))
    else:
        sys.stdout.buffer.write(bundle)


if __name__ == "__main__":
    main()
