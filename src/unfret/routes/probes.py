import structlog
from fastapi import APIRouter, Request

from unfret import __version__
from unfret.config import settings
from unfret.schemas.errors import ServiceUnavailableError
from unfret.schemas.responses import Healthy
from unfret.scoring import running_versions

logger = structlog.get_logger("unfret")

router = APIRouter(prefix="/v1/health", tags=["Health"])


def build_commit() -> str | None:
    """
    The commit the running image was built from (``UNFRET_GIT_SHA``, set from the Dockerfile's ``GIT_SHA``).

    :return: The SHA, or ``None`` outside a built image.
    """
    return settings.git_sha.strip() or None


@router.get("", response_model=Healthy)
def health() -> Healthy:
    """
    Liveness probe. Always returns 200 while the process is serving requests.

    :return: Healthy response with the running version, the commit it was built from and the scorers' versions.
    """
    return Healthy(status="healthy", version=__version__, commit=build_commit(), **running_versions())


@router.get("/ready", response_model=Healthy)
async def ready(request: Request) -> Healthy:
    """
    Readiness probe. Returns 200 only while the database answers, so a deploy can wait for it.

    Also reports the scorers it runs and whether the internal API for the B2B service is on. Payments (x402, card
    top-ups, the hot wallets) are the B2B service's: its own readiness reports them.

    :param request: The FastAPI request (used to access the DB pool).
    :return: Healthy response with the running version and commit.
    :raises ServiceUnavailableError: If the database pool is missing or the query fails.
    """
    pool = request.app.db_pool
    try:
        if pool is None or await pool.fetchval("SELECT 1") != 1:
            raise ServiceUnavailableError("Database not ready.")
    except ServiceUnavailableError:
        raise
    except Exception as exc:
        logger.warning("readiness_db_failed", error=type(exc).__name__)
        raise ServiceUnavailableError("Database not ready.") from exc
    report = Healthy(
        status="ready",
        version=__version__,
        commit=build_commit(),
        **running_versions(),
        internal_api="on" if settings.internal_token.get_secret_value() else "off",
    )
    return report
