import ipaddress
import os
import re
import tempfile
from pathlib import Path

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError


_PRODUCTION_NAME_PATTERN = re.compile(
    r"(prod|production|primary|live)",
    re.IGNORECASE,
)
_TEST_DATABASE_PATTERN = re.compile(r"(^|[-_])test($|[-_])", re.IGNORECASE)
_PRODUCTION_HOST_MARKERS = (
    "neon.tech",
    "render.com",
    "supabase.co",
    "amazonaws.com",
    "azure.com",
    "cloud.google.com",
    "railway.app",
    "heroku",
    "cockroachlabs.cloud",
)


def _is_loopback_host(host: str) -> bool:
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_chroma_test_persist_directory(
    persist_directory: str | Path | None,
    approved_directory: Path,
) -> None:
    try:
        actual_directory = Path(persist_directory).resolve()
    except (OSError, TypeError, ValueError):
        raise RuntimeError("Chroma test persistence directory is invalid") from None

    if actual_directory != approved_directory.resolve():
        raise RuntimeError("Chroma tests must use the approved temporary directory")


def clear_test_chroma_state(model_state) -> None:
    model_state.embeddings = None
    model_state.chroma_client = None
    model_state.loaded = False


def resolve_verified_pytest_temp_root(directory: Path) -> Path:
    root = directory.resolve()
    system_temp = Path(tempfile.gettempdir()).resolve()
    try:
        root.relative_to(system_temp)
    except ValueError:
        raise RuntimeError(
            "Pytest temporary directory must be inside the system temporary directory"
        ) from None

    if root == system_temp:
        raise RuntimeError("The system temporary directory itself is not an approved test root")
    return root


def sqlite_url_for_path(database_path: Path) -> str:
    return URL.create(
        "sqlite",
        database=str(database_path.resolve()),
    ).render_as_string(hide_password=False)


def validate_sqlite_test_database_url(
    database_url: str,
    approved_directory: Path,
) -> None:
    try:
        parsed = make_url(database_url)
        database_path = Path(parsed.database or "")
        database_path.resolve().relative_to(approved_directory.resolve())
    except (ArgumentError, OSError, TypeError, ValueError):
        raise RuntimeError("SQLite test database must be inside its approved test directory")

    if (
        parsed.drivername != "sqlite"
        or parsed.host is not None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or not database_path.is_absolute()
        or parsed.database in {None, "", ":memory:"}
    ):
        raise RuntimeError("Only a file-backed SQLite test database is approved")


def validate_sqlite_test_session_target(
    session,
    expected_database_url: str,
    approved_directory: Path,
) -> None:
    bind = session.get_bind()
    bound_engine = getattr(bind, "engine", bind)
    bound_url = bound_engine.url.render_as_string(hide_password=False)
    if make_url(bound_url) != make_url(expected_database_url):
        raise RuntimeError("SQLite test session is not bound to its approved target")
    validate_sqlite_test_database_url(bound_url, approved_directory)


def validate_postgres_test_database_url(
    database_url: str,
) -> None:
    application_targets = (
        os.environ.get("DATABASE_URL"),
        os.environ.get("MIGRATION_DATABASE_URL"),
    )
    if (
        not database_url
        or not all(application_targets)
        or os.environ.get("KNOWFLOW_ALLOW_POSTGRES_TEST_DATABASE")
        != "I_UNDERSTAND_TEST_WRITES_ARE_PERSISTENT"
    ):
        raise RuntimeError("PostgreSQL tests require explicit isolated-target approval")

    try:
        test_url = make_url(database_url)
        target_urls = [make_url(target) for target in application_targets if target]
        host = (test_url.host or "").lower()
        database = test_url.database or ""
        port = test_url.port
    except (ArgumentError, TypeError, ValueError):
        raise RuntimeError("PostgreSQL test database URL is invalid")

    if test_url.get_backend_name() != "postgresql":
        raise RuntimeError("The explicit PostgreSQL test target must use PostgreSQL")
    if not _TEST_DATABASE_PATTERN.search(database):
        raise RuntimeError("PostgreSQL test database name must include a test marker")
    if _PRODUCTION_NAME_PATTERN.search(host) or _PRODUCTION_NAME_PATTERN.search(database):
        raise RuntimeError("Production-like PostgreSQL test targets are not allowed")
    if any(marker in host for marker in _PRODUCTION_HOST_MARKERS):
        raise RuntimeError("Production-hosted PostgreSQL test targets are not allowed")

    if not _is_loopback_host(host):
        raise RuntimeError("PostgreSQL test databases must be hosted on loopback")

    for target_url in target_urls:
        target_host = (target_url.host or "").lower()
        same_host = target_host == host or (
            _is_loopback_host(target_host) and _is_loopback_host(host)
        )
        if (
            target_url.get_backend_name() == "postgresql"
            and same_host
            and (target_url.port or 5432) == (port or 5432)
            and target_url.database == database
        ):
            raise RuntimeError("PostgreSQL test target matches an application database target")


def validate_postgres_test_database_connection(engine, database_url: str) -> None:
    expected_database = make_url(database_url).database
    try:
        with engine.connect() as connection:
            row = connection.exec_driver_sql(
                "SELECT current_database(), inet_server_addr()::text"
            ).one()
    except SQLAlchemyError:
        raise RuntimeError(
            "Could not verify the PostgreSQL test server identity"
        ) from None

    database_name, server_address = row
    try:
        server_is_loopback = (
            server_address is not None
            and ipaddress.ip_address(server_address).is_loopback
        )
    except ValueError:
        server_is_loopback = False

    if database_name != expected_database or not server_is_loopback:
        raise RuntimeError("PostgreSQL server identity is not an approved local test target")
