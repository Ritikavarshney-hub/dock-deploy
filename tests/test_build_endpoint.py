import io


def _upload_files():
    return {
        "model_file": ("model.pt", io.BytesIO(b"fake-weights"), "application/octet-stream"),
        "app_file": ("app.py", io.BytesIO(b"from fastapi import FastAPI\napp = FastAPI()\n"), "text/x-python"),
        "requirements_file": ("requirements.txt", io.BytesIO(b"fastapi\nuvicorn\ntorch\n"), "text/plain"),
    }


def test_build_requires_auth(client):
    r = client.post(
        "/deployments/build",
        data={"name": "x", "framework": "torch", "port": "8000"},
        files=_upload_files(),
    )
    assert r.status_code == 401


def test_build_and_deploy_torch(client, register, auth_headers, fake_docker):
    tokens = register()
    r = client.post(
        "/deployments/build",
        data={"name": "my-torch-model", "framework": "torch", "port": "8000"},
        files=_upload_files(),
        headers=auth_headers(tokens["access_token"]),
    )
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "running"
    assert body["framework"] == "torch"
    assert body["container_id"] is not None
    assert len(fake_docker.images.built_contexts) == 1


def test_build_rejects_bad_entrypoint_filename(client, register, auth_headers):
    tokens = register()
    files = _upload_files()
    files["app_file"] = ("main.py", io.BytesIO(b"x"), "text/x-python")
    r = client.post(
        "/deployments/build",
        data={"name": "x", "framework": "torch", "port": "8000"},
        files=files,
        headers=auth_headers(tokens["access_token"]),
    )
    assert r.status_code == 422


def test_build_custom_framework_without_dockerfile_rejected(client, register, auth_headers):
    tokens = register()
    r = client.post(
        "/deployments/build",
        data={"name": "custom-svc", "framework": "custom", "port": "8000"},
        files=_upload_files(),
        headers=auth_headers(tokens["access_token"]),
    )
    assert r.status_code == 422


def test_build_custom_framework_with_dockerfile_succeeds(client, register, auth_headers):
    tokens = register()
    files = _upload_files()
    files["dockerfile"] = ("Dockerfile", io.BytesIO(b"FROM python:3.11-slim\nCMD [\"python\", \"app.py\"]\n"), "text/plain")
    r = client.post(
        "/deployments/build",
        data={"name": "custom-svc", "framework": "custom", "port": "8000"},
        files=files,
        headers=auth_headers(tokens["access_token"]),
    )
    assert r.status_code == 201
    assert r.json()["status"] == "running"


def test_build_failure_marks_deployment_failed(client, register, auth_headers, fake_docker):
    tokens = register()
    fake_docker.images.fail = True
    r = client.post(
        "/deployments/build",
        data={"name": "will-fail", "framework": "torch", "port": "8000"},
        files=_upload_files(),
        headers=auth_headers(tokens["access_token"]),
    )
    assert r.status_code == 502

    r = client.get("/deployments", headers=auth_headers(tokens["access_token"]))
    assert r.json()[0]["status"] == "failed"
