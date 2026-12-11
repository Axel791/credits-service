"""Initialize a private Compose environment without replacing existing credentials."""

import argparse
import os
import secrets
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile


def initialize(template: Path, target: Path) -> None:
    if target.exists():
        return
    with NamedTemporaryFile(mode="w", dir=target.parent, prefix=".env.") as private:
        temporary = Path(private.name)
        for line in template.read_text().splitlines():
            suffix = (
                secrets.token_hex(32)
                if line in {"POSTGRES_PASSWORD=", "TEST_POSTGRES_PASSWORD="}
                else ""
            )
            private.write(line + suffix + "\n")
        private.flush()
        # Publish only complete files and preserve credentials if two initializations overlap.
        with suppress(FileExistsError):
            os.link(temporary, target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    initialize(args.template, args.target)
