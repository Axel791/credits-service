import os
import secrets
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from scripts import init_env
from scripts.docker_compose import legacy_runtime_url
from scripts.migrate import parse_roles
from sqlalchemy import URL, make_url

ROOT = Path(__file__).resolve().parents[2]


def test_legacy_owner_credential_produces_a_stable_separate_login() -> None:
    owner = URL.create(
        "postgresql+asyncpg",
        username="owner",
        password=secrets.token_hex(16) + "@",
        host="db",
        port=5544,
        database="example",
        query={"ssl": "disable"},
    )
    url = owner.render_as_string(hide_password=False)
    runtime = legacy_runtime_url(url, "owner")
    assert legacy_runtime_url(url, "owner") == runtime
    assert make_url(runtime).password != owner.password
    assert urlsplit(runtime).hostname == "db"
    assert urlsplit(runtime).port == 5544
    assert urlsplit(runtime).query == "ssl=disable"
    name, _ = parse_roles(owner, make_url(runtime))
    assert name == "credits_runtime"


def test_invalid_legacy_address_hides_credentials() -> None:
    password = secrets.token_hex(16)
    owner = URL.create(
        "postgresql+asyncpg",
        username="owner",
        password=password,
        host="invalid" + chr(0xFF0F) + "hostname",
        database="example",
    )
    with pytest.raises(ValueError, match="Invalid legacy database URL") as caught:
        legacy_runtime_url(owner.render_as_string(hide_password=False), "owner")
    assert password not in str(caught.value)


@pytest.mark.parametrize(
    ("username", "host", "reuse_password", "query"),
    [
        ("owner", "db", False, {}),
        ("app", "other", False, {}),
        ("app", "db", False, {"user": "owner"}),
        ("app", "db", True, {}),
    ],
)
def test_provisioning_requires_distinct_logins_on_the_same_database(
    username: str, host: str, reuse_password: bool, query: dict[str, str]
) -> None:
    owner = URL.create(
        "postgresql+asyncpg",
        username="owner",
        password=secrets.token_hex(16),
        host="db",
        database="example",
    )
    runtime = owner.set(
        username=username,
        host=host,
        query=query,
        password=owner.password if reuse_password else secrets.token_hex(16),
    )
    with pytest.raises(ValueError, match="distinct logins"):
        parse_roles(owner, runtime)


def test_init_preserves_existing_private_files_and_rejects_unprotected_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(init_env, "ROOT", tmp_path)
    template = tmp_path / ".env.example"
    template.write_text("POSTGRES_PASSWORD=\nRUNTIME_PASSWORD=\n")
    target = tmp_path / ".env.prod"
    init_env.initialize(template, target)
    assert target.stat().st_mode & 0o777 == 0o600
    original = target.read_bytes()
    passwords = [line.split(b"=", 1)[1] for line in original.splitlines()]
    assert all(passwords)
    assert passwords[0] != passwords[1]
    init_env.initialize(template, target)
    assert target.read_bytes() == original
    unsafe = tmp_path / "production.env"
    with pytest.raises(ValueError, match="Inside the repository"):
        init_env.initialize(template, unsafe)
    assert not unsafe.exists()


@pytest.mark.parametrize(
    ("mode", "environment", "level", "success"),
    [
        ("prod", "prod", "INFO", True),
        ("prod", "prod", "WARNING", True),
        ("prod", "prod", "ERROR", True),
        ("prod", "local", "INFO", False),
        ("prod", "prod", "DEBUG", False),
        ("local", "local", "DEBUG", True),
    ],
)
def test_entrypoint_checks_deployment_before_starting_the_command(
    mode: str, environment: str, level: str, success: bool
) -> None:
    result = subprocess.run(  # noqa: S603 -- fixed project entrypoint and harmless test command.
        [str(ROOT / "scripts/container_entrypoint.sh"), "echo", "started"],
        env={**os.environ, "DEPLOYMENT_ENV": mode, "APP_ENV": environment, "LOG_LEVEL": level},
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) is success
    assert ("started" in result.stdout) is success


def test_gunicorn_cannot_enable_debug_before_workers_start() -> None:
    result = subprocess.run(  # noqa: S603 -- fixed project entrypoint, invalid config exits first.
        [str(ROOT / "scripts/container_entrypoint.sh"), "gunicorn"],
        env={
            **os.environ,
            "DEPLOYMENT_ENV": "prod",
            "APP_ENV": "prod",
            "LOG_LEVEL": "INFO",
            "GUNICORN_CMD_ARGS": "--log-level=debug",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert result.stdout == ""
    assert "Configure Gunicorn" in result.stderr
