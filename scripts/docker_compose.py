"""Run the requested Compose stack, including configurations created before role separation."""

import hashlib
import hmac
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
PROBE = """
services:
  settings:
    image: scratch
    environment:
      APP_ENV: ${APP_ENV:-}
      LOG_LEVEL: ${LOG_LEVEL:-}
      DATABASE_URL: ${DATABASE_URL:-}
      MIGRATION_DATABASE_URL: ${MIGRATION_DATABASE_URL:-}
      POSTGRES_USER: ${POSTGRES_USER:-}
"""


def legacy_runtime_url(owner_url: str, owner: str) -> str:
    try:
        url = urlsplit(owner_url)
    except ValueError:
        # urllib can include the entire authority and password in its error message.
        raise ValueError("Invalid legacy database URL.") from None
    if not (
        url.scheme == "postgresql+asyncpg"
        and url.hostname
        and url.username
        and unquote(url.username) == owner
        and url.password
        and owner != "credits_runtime"
    ):
        raise ValueError("Set separate DATABASE_URL and MIGRATION_DATABASE_URL credentials.")
    # Existing volumes keep their owner and their original private env file.
    password = hmac.new(
        unquote(url.password).encode(),
        b"credits-service/runtime-role/v1",
        hashlib.sha256,
    ).hexdigest()
    address = url.netloc.rsplit("@", 1)[1]
    return urlunsplit(url._replace(netloc=f"credits_runtime:{password}@{address}"))


def main(mode: str, env_file: str, arguments: list[str]) -> int:
    if mode not in {"local", "prod"}:
        raise ValueError("Choose local or prod.")
    prefix = ["docker", "compose", "-p", f"credits-service-{mode}", "--env-file", env_file]
    # Let Compose interpret quoting, interpolation and source precedence in the selected env file.
    result = subprocess.run(  # noqa: S603 -- fixed Compose command, no shell.
        [*prefix, "-f", "-", "config", "--format", "json"],
        input=PROBE,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise ValueError("Cannot read the chosen Compose env file. Check its path and syntax.")
    settings = json.loads(result.stdout)["services"]["settings"]["environment"]
    if settings["APP_ENV"] != mode:
        raise ValueError(f"The selected configuration must set APP_ENV={mode}.")
    env = os.environ.copy()
    level = settings["LOG_LEVEL"]
    if not level and mode == "prod" and not settings["MIGRATION_DATABASE_URL"]:
        # The first production template did not contain a LOG_LEVEL setting.
        level = env["LOG_LEVEL"] = "INFO"
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR"} or (mode == "prod" and level == "DEBUG"):
        raise ValueError("LOG_LEVEL must be INFO, WARNING or ERROR in prod; DEBUG is local only.")
    if not settings["MIGRATION_DATABASE_URL"]:
        owner_url = settings["DATABASE_URL"]
        env["DATABASE_URL"] = legacy_runtime_url(owner_url, settings["POSTGRES_USER"])
        env["MIGRATION_DATABASE_URL"] = owner_url
    command = [
        *prefix,
        "-f",
        str(ROOT / "docker-compose.yml"),
        "-f",
        str(ROOT / f"docker-compose.{mode}.yml"),
        *arguments,
    ]
    os.execvpe(command[0], command, env)  # noqa: S606 -- replace this wrapper with Compose.


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3:]))
    except (IndexError, ValueError) as exc:
        sys.exit(str(exc))
