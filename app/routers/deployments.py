import shutil
import uuid
from datetime import datetime, timezone

import docker.errors
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.docker_client import get_docker_client
from app.drift import commit_or_drift
from app.models import Deployment, DeploymentStatus, DeploymentVersion, Framework, SourceType, User
from app.ownership import get_owned_deployment, verify_container_label
from app.packaging import prepare_build_context, render_dockerfile
from app.reconciliation import reconcile_user_deployments
from app.schemas import DeploymentCreate, DeploymentOut, LogsOut, StatsOut

router = APIRouter(prefix="/deployments", tags=["deployments"])

FIRST_VERSION = "1.0.0"


def _get_owned_container(deployment: Deployment, current_user: User):
    if deployment.container_id is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Deployment has no running container")
    try:
        container = get_docker_client().containers.get(deployment.container_id)
    except docker.errors.NotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deployment not found")
    verify_container_label(container, current_user)
    return container


def _run_and_activate(
    db: Session,
    deployment: Deployment,
    current_user: User,
    image_ref: str,
    image_tag: str,
    port: int,
) -> Deployment:
    """Shared tail end of both deploy paths (pre-built image, or freshly
    built from a packaging template): run the container with ownership
    labels, then flip the deployment to running and record the version."""
    labels = {
        "dockdeploy.user": str(current_user.id),
        "dockdeploy.deployment": str(deployment.id),
        "dockdeploy.version": FIRST_VERSION,
        "dockdeploy.project": deployment.name,
    }

    try:
        container = get_docker_client().containers.run(
            image_ref,
            detach=True,
            name=f"dockdeploy-{deployment.id}",
            ports={f"{port}/tcp": port},
            labels=labels,
        )
    except docker.errors.APIError as exc:
        deployment.status = DeploymentStatus.failed
        db.commit()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    deployment.container_id = container.id
    deployment.image_digest = container.image.id
    deployment.status = DeploymentStatus.running
    deployment.started_at = datetime.now(timezone.utc)
    db.add(
        DeploymentVersion(
            deployment_id=deployment.id,
            version=FIRST_VERSION,
            image_tag=image_tag,
            image_digest=container.image.id,
            status=DeploymentStatus.running,
        )
    )
    commit_or_drift(db, deployment, "deploy")
    db.refresh(deployment)
    return deployment


@router.get("", response_model=list[DeploymentOut])
def list_deployments(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return (
        db.query(Deployment)
        .filter(Deployment.user_id == current_user.id, Deployment.is_deleted.is_(False))
        .order_by(Deployment.created_at.desc())
        .all()
    )


@router.post("", response_model=DeploymentOut, status_code=status.HTTP_201_CREATED)
def deploy(
    payload: DeploymentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    deployment = Deployment(
        user_id=current_user.id,
        name=payload.name,
        repo_url=payload.repo_url,
        source_type=payload.source_type,
        framework=payload.framework,
        image_tag=payload.image_tag,
        port=payload.port,
        status=DeploymentStatus.pending,
    )
    db.add(deployment)
    db.commit()
    db.refresh(deployment)

    return _run_and_activate(db, deployment, current_user, payload.image_tag, payload.image_tag, payload.port)


@router.post("/build", response_model=DeploymentOut, status_code=status.HTTP_201_CREATED)
def build_and_deploy(
    name: str = Form(...),
    framework: Framework = Form(...),
    port: int = Form(...),
    model_file: UploadFile = File(...),
    app_file: UploadFile = File(...),
    requirements_file: UploadFile = File(...),
    dockerfile: UploadFile | None = File(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Package model + inference server + requirements into an image using
    the framework's Dockerfile template (spec section 7), build it, then run
    it the same way a pre-built-image deploy does. `framework=custom` (or an
    explicit `dockerfile` upload) skips the template and uses the uploaded
    Dockerfile verbatim.
    """
    if app_file.filename not in ("app.py", "serve.py"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="app entrypoint file must be named app.py or serve.py",
        )

    if dockerfile is not None:
        dockerfile_content = dockerfile.file.read().decode("utf-8")
    else:
        try:
            dockerfile_content = render_dockerfile(framework, app_file.filename, port)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))

    image_tag = f"dockdeploy/{current_user.id.hex}-{uuid.uuid4().hex[:8]}:latest"

    deployment = Deployment(
        user_id=current_user.id,
        name=name,
        source_type=SourceType.dockerfile,
        framework=framework,
        image_tag=image_tag,
        port=port,
        status=DeploymentStatus.pending,
    )
    db.add(deployment)
    db.commit()
    db.refresh(deployment)

    build_dir = prepare_build_context(
        model_bytes=model_file.file.read(),
        model_filename=model_file.filename,
        app_bytes=app_file.file.read(),
        app_filename=app_file.filename,
        requirements_bytes=requirements_file.file.read(),
        dockerfile_content=dockerfile_content,
    )

    deployment.status = DeploymentStatus.building
    db.commit()

    try:
        image, _build_logs = get_docker_client().images.build(path=str(build_dir), tag=image_tag, rm=True)
    except (docker.errors.BuildError, docker.errors.APIError) as exc:
        deployment.status = DeploymentStatus.failed
        db.commit()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"image build failed: {exc}")
    finally:
        shutil.rmtree(build_dir, ignore_errors=True)

    return _run_and_activate(db, deployment, current_user, image.id, image_tag, port)


@router.post("/reconcile")
def reconcile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    drift_events = reconcile_user_deployments(db, current_user)
    return {"drift_events": drift_events}


@router.post("/{deployment_id}/stop", response_model=DeploymentOut)
def stop(
    deployment: Deployment = Depends(get_owned_deployment),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    container = _get_owned_container(deployment, current_user)

    previous_status = deployment.status
    deployment.status = DeploymentStatus.stopping
    db.commit()

    try:
        container.stop()
    except docker.errors.APIError as exc:
        deployment.status = previous_status
        db.commit()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    deployment.status = DeploymentStatus.stopped
    deployment.stopped_at = datetime.now(timezone.utc)
    commit_or_drift(db, deployment, "stop")
    db.refresh(deployment)
    return deployment


@router.post("/{deployment_id}/restart", response_model=DeploymentOut)
def restart(
    deployment: Deployment = Depends(get_owned_deployment),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    container = _get_owned_container(deployment, current_user)

    previous_status = deployment.status
    deployment.status = DeploymentStatus.starting
    db.commit()

    try:
        container.restart()
    except docker.errors.APIError as exc:
        deployment.status = previous_status
        db.commit()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    deployment.status = DeploymentStatus.running
    deployment.started_at = datetime.now(timezone.utc)
    commit_or_drift(db, deployment, "restart")
    db.refresh(deployment)
    return deployment


@router.delete("/{deployment_id}", response_model=DeploymentOut)
def remove(
    deployment: Deployment = Depends(get_owned_deployment),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if deployment.container_id is not None:
        try:
            container = get_docker_client().containers.get(deployment.container_id)
            verify_container_label(container, current_user)
            container.remove(force=True)
        except docker.errors.NotFound:
            pass  # already gone -- proceed to mark removed, idempotent
        except docker.errors.APIError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    deployment.status = DeploymentStatus.removed
    deployment.is_deleted = True
    deployment.deleted_at = datetime.now(timezone.utc)
    commit_or_drift(db, deployment, "remove")
    db.refresh(deployment)
    return deployment


@router.get("/{deployment_id}/logs", response_model=LogsOut)
def get_logs(
    deployment: Deployment = Depends(get_owned_deployment),
    current_user: User = Depends(get_current_user),
):
    container = _get_owned_container(deployment, current_user)
    logs = container.logs(tail=50).decode("utf-8")
    return LogsOut(logs=logs)


@router.get("/{deployment_id}/stats", response_model=StatsOut)
def get_stats(
    deployment: Deployment = Depends(get_owned_deployment),
    current_user: User = Depends(get_current_user),
):
    container = _get_owned_container(deployment, current_user)
    stats = container.stats(stream=False)

    cpu_delta = stats["cpu_stats"]["cpu_usage"]["total_usage"] - stats["precpu_stats"]["cpu_usage"]["total_usage"]
    system_delta = stats["cpu_stats"]["system_cpu_usage"] - stats["precpu_stats"]["system_cpu_usage"]
    cpu_percent = (cpu_delta / system_delta) * 100 if system_delta > 0 else 0.0

    ram_usage = stats["memory_stats"]["usage"]
    ram_limit = stats["memory_stats"]["limit"]
    ram_percent = (ram_usage / ram_limit) * 100 if ram_limit > 0 else 0.0

    return StatsOut(
        cpu_percent=round(cpu_percent, 2),
        ram_usage_mb=round(ram_usage / 1024 / 1024, 2),
        ram_limit_mb=round(ram_limit / 1024 / 1024, 2),
        ram_percent=round(ram_percent, 2),
    )
