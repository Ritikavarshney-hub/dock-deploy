import sys
from pathlib import Path

import docker.errors
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.reconciliation as reconciliation_module
import app.routers.deployments as deployments_module
from app.database import Base, get_db
from app.routers.auth import router as auth_router

# ---- fake docker client -----------------------------------------------
# No Docker daemon / Postgres available in this environment, so the test
# suite runs against SQLite + a fake docker-py client that mimics just
# enough of the SDK surface (containers.run/get/stop/restart/remove/logs/
# stats, images.build) for the app code to exercise its real logic.


class FakeImage:
    def __init__(self, id_):
        self.id = id_


class FakeContainer:
    def __init__(self, id_, labels, registry, status="running"):
        self.id = id_
        self.labels = labels
        self.image = FakeImage("sha256:fakeimagedigest")
        self.status = status
        self._registry = registry

    def stop(self):
        self.status = "exited"

    def restart(self):
        self.status = "running"

    def remove(self, force=False):
        self._registry.pop(self.id, None)

    def logs(self, tail=50):
        return b"fake log line\n"

    def stats(self, stream=False):
        return {
            "cpu_stats": {"cpu_usage": {"total_usage": 200}, "system_cpu_usage": 2000},
            "precpu_stats": {"cpu_usage": {"total_usage": 100}, "system_cpu_usage": 1000},
            "memory_stats": {"usage": 50 * 1024 * 1024, "limit": 200 * 1024 * 1024},
        }


class FakeContainersApi:
    def __init__(self):
        self._containers = {}
        self._counter = 0

    def run(self, image, detach, name, ports, labels):
        self._counter += 1
        cid = f"fakecontainerid{self._counter}"
        container = FakeContainer(cid, labels, self._containers)
        self._containers[cid] = container
        return container

    def get(self, container_id):
        if container_id not in self._containers:
            raise docker.errors.NotFound("no such container")
        return self._containers[container_id]


class FakeImagesApi:
    def __init__(self):
        self.built_contexts = []
        self.fail = False

    def build(self, path, tag, rm):
        if self.fail:
            raise docker.errors.BuildError("simulated build failure", build_log=[])
        self.built_contexts.append(path)
        return FakeImage(f"sha256:builtimage-{tag}"), iter([{"stream": "Step 1/1\n"}])


class FakeDockerClient:
    def __init__(self):
        self.containers = FakeContainersApi()
        self.images = FakeImagesApi()


# ---- fixtures ------------------------------------------------------------


@pytest.fixture
def fake_docker():
    docker_client = FakeDockerClient()
    deployments_module.get_docker_client = lambda: docker_client
    reconciliation_module.get_docker_client = lambda: docker_client
    return docker_client


@pytest.fixture
def app(fake_docker):
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    testing_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    fastapi_app = FastAPI()
    fastapi_app.include_router(auth_router)
    fastapi_app.include_router(deployments_module.router)

    def override_get_db():
        db = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = override_get_db
    return fastapi_app


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def register(client):
    def _register(email="user@example.com", password="password123", name=None):
        r = client.post("/auth/register", json={"email": email, "password": password, "name": name})
        assert r.status_code == 201, r.text
        return r.json()

    return _register


@pytest.fixture
def auth_headers():
    def _headers(token):
        return {"Authorization": f"Bearer {token}"}

    return _headers


@pytest.fixture
def deploy_payload():
    return {"name": "my-model", "image_tag": "myimg:latest", "port": 8000}
