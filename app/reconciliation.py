import logging

import docker.errors
from sqlalchemy.orm import Session

from app.docker_client import get_docker_client
from app.models import Deployment, DeploymentStatus, User

logger = logging.getLogger("dockdeploy.drift")


def reconcile_user_deployments(db: Session, user: User) -> list[dict]:
    """Compare DB rows claiming status=running against the actual Docker
    state (matched via the dockdeploy.deployment / dockdeploy.user labels,
    not just container_id) and correct any drift found.

    Scoped to one user's deployments so a member can self-heal their own
    state; a fleet-wide sweep (all users, `docker ps --filter
    label=dockdeploy.deployment`) is the post-MVP job the spec calls out.
    """
    docker_client = get_docker_client()
    running_deployments = (
        db.query(Deployment)
        .filter(
            Deployment.user_id == user.id,
            Deployment.is_deleted.is_(False),
            Deployment.status == DeploymentStatus.running,
        )
        .all()
    )

    drift_events = []
    for deployment in running_deployments:
        container = None
        if deployment.container_id is not None:
            try:
                container = docker_client.containers.get(deployment.container_id)
            except docker.errors.NotFound:
                container = None

        is_healthy = (
            container is not None
            and container.status == "running"
            and container.labels.get("dockdeploy.user") == str(user.id)
            and container.labels.get("dockdeploy.deployment") == str(deployment.id)
        )
        if is_healthy:
            continue

        previous_status = deployment.status
        deployment.status = DeploymentStatus.failed
        drift_events.append(
            {
                "deployment_id": str(deployment.id),
                "previous_status": previous_status.value,
                "new_status": deployment.status.value,
                "reason": "container missing, not running, or label mismatch",
            }
        )
        logger.warning(
            "drift: deployment %s marked running in DB but not confirmed running in Docker; reconciled to failed",
            deployment.id,
        )

    if drift_events:
        db.commit()

    return drift_events
