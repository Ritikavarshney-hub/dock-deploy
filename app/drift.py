import logging

from fastapi import HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Deployment

logger = logging.getLogger("dockdeploy.drift")


def commit_or_drift(db: Session, deployment: Deployment, context: str) -> None:
    """Commit a DB write that follows a Docker call which has already taken
    effect. If the commit fails, Docker and Postgres now disagree -- that's a
    drift event: log it loudly and tell the caller to reconcile, rather than
    silently swallowing the mismatch."""
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error(
            "drift: %s succeeded on Docker but failed to persist for deployment %s: %s",
            context,
            deployment.id,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "Action completed on Docker but failed to save to the database. "
                "State may be inconsistent -- POST /deployments/reconcile to resync."
            ),
        )
