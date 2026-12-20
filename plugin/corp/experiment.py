"""Identify the reviewed inputs of a private experiment without executing them."""

import argparse
import hashlib
import json
from pathlib import Path


def fingerprint(files: list[Path]) -> str:
    inputs = []
    for path in files:
        if not path.is_file():
            raise ValueError(f"Expected a regular file: {path}")
        contents = path.read_bytes()
        if not contents.strip():
            raise ValueError(f"Empty review input: {path}")
        inputs.append((str(path.absolute()), hashlib.sha256(contents).hexdigest()))
    return hashlib.sha256(json.dumps(inputs).encode()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", metavar="REVIEW_LINE")
    parser.add_argument("scope", type=Path)
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        digest = fingerprint([args.scope, *args.files])
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.check is not None and args.check != f"EXPERIMENT READY {digest}":
        parser.error("Missing or stale experiment review")
    print(digest)


if __name__ == "__main__":
    main()
