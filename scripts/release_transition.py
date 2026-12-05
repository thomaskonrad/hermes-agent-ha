"""Validate the old and new manifest versions and emit the builder's changed output."""

import re
import sys


def version(text: str) -> tuple[int, ...]:
    component = r"(?:0|[1-9][0-9]*)"
    if not re.fullmatch(rf"{component}\.{component}\.{component}(?:\.[1-9][0-9]*)?", text):
        raise SystemExit(f"Invalid app version: {text!r}")
    return tuple(map(int, text.split(".")))


def changed(old: tuple[int, ...], new: tuple[int, ...]) -> bool:
    if new == old:
        return False
    if new[:3] == old[:3]:
        revision = old[3] if len(old) == 4 else 0
        if new != (*old[:3], revision + 1):
            raise SystemExit(f"Expected hotfix revision {revision + 1} on the same upstream release")
    elif new < old or len(new) != 3:
        raise SystemExit("A new upstream release must have a higher, unsuffixed X.Y.Z version")
    return True


if __name__ == "__main__":
    old, new = map(version, sys.argv[1:])
    print("changed=true" if changed(old, new) else "changed=false")
