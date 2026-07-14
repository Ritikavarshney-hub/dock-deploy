import uuid

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Deployment, User


def get_owned_deployment(
    deployment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Deployment:
    deployment = (
        db.query(Deployment)
        .filter(
            Deployment.id == deployment_id,
            Deployment.user_id == current_user.id,
            Deployment.is_deleted.is_(False),
        )
        .first()
    )
    if deployment is None:
        # 404, not 403 -- avoid leaking existence of other users' deployments
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deployment not found")
    return deployment


def verify_container_label(container, current_user: User) -> None:
    """Second-factor ownership check: the label on the container itself must
    agree with the DB row's user_id, independent of the Postgres lookup."""
    if container.labels.get("dockdeploy.user") != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deployment not found")
