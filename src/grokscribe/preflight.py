"""Publish check for one file.

``python -m grokscribe.preflight FILE`` is the publish path. It does not
rewrite. Exit 0 means no real hit. Exit 3 means do not publish. Exit 2
means no file was named, or a file could not be read.

A hit prints one line: the cause, ``file:line``, the pattern name, the
words ``value not shown``, and the next command
``python -m grokscribe.preflight --mask FILE``. That command rewrites a
vault note. It is not the publish path. The vault command masks by
default and does not take ``--mask``.

A value that is already ``[REDACTED]`` is not a hit. Card numbers use the
Luhn check. The matched value is never printed.
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path

from grokscribe.redaction import mask_sensitive

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_BLOCKED = 3


def _quote(arg: str) -> str:
    return shlex.quote(arg)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    mask = False
    if args and args[0] == "--mask":
        mask = True
        args = args[1:]
    if not args or args[0] in {"-h", "--help"}:
        print(
            "preflight: usage: pass at least one file. Next: python -m grokscribe.preflight FILE",
            file=sys.stderr,
        )
        return EXIT_USAGE
    for arg in args:
        path = Path(arg)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            shown = _quote(str(path))
            print(
                f"preflight: cannot read {path}. "
                f"Next: fix that file and rerun python -m grokscribe.preflight {shown}",
                file=sys.stderr,
            )
            return EXIT_USAGE
        masked, events = mask_sensitive(text)
        if mask:
            if masked != text:
                path.write_text(masked, encoding="utf-8")
            for name, line_no in events:
                print(f"mask {name} line {line_no}", file=sys.stderr)
            continue
        if events:
            name, line_no = min(enumerate(events), key=lambda item: (item[1][1], item[0]))[1]
            shown = _quote(str(path))
            print(
                f"preflight: blocked: {name} pattern at {path}:{line_no}; value not shown. "
                f"Next: python -m grokscribe.preflight --mask {shown}",
                file=sys.stderr,
            )
            return EXIT_BLOCKED
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
