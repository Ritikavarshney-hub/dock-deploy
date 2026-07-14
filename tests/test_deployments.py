def test_deploy_requires_auth(client, deploy_payload):
    r = client.post("/deployments", json=deploy_payload)
    assert r.status_code == 401


def test_deploy_creates_running_deployment(client, register, auth_headers, deploy_payload):
    tokens = register()
    r = client.post("/deployments", json=deploy_payload, headers=auth_headers(tokens["access_token"]))
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "running"
    assert body["container_id"] is not None
    assert body["image_tag"] == deploy_payload["image_tag"]
    assert body["started_at"] is not None


def test_deploy_failure_marks_deployment_failed(client, register, auth_headers, deploy_payload, fake_docker):
    tokens = register()

    def failing_run(*args, **kwargs):
        import docker.errors

        raise docker.errors.APIError("simulated docker failure")

    fake_docker.containers.run = failing_run

    r = client.post("/deployments", json=deploy_payload, headers=auth_headers(tokens["access_token"]))
    assert r.status_code == 502


def test_list_deployments_scoped_to_user(client, register, auth_headers, deploy_payload):
    alice = register(email="alice@x.com")
    bob = register(email="bob@x.com")

    client.post("/deployments", json=deploy_payload, headers=auth_headers(alice["access_token"]))

    r = client.get("/deployments", headers=auth_headers(alice["access_token"]))
    assert len(r.json()) == 1

    r = client.get("/deployments", headers=auth_headers(bob["access_token"]))
    assert len(r.json()) == 0


def test_cross_user_access_is_404_not_403(client, register, auth_headers, deploy_payload):
    alice = register(email="alice2@x.com")
    bob = register(email="bob2@x.com")

    r = client.post("/deployments", json=deploy_payload, headers=auth_headers(alice["access_token"]))
    deployment_id = r.json()["id"]

    bob_headers = auth_headers(bob["access_token"])
    assert client.get(f"/deployments/{deployment_id}/logs", headers=bob_headers).status_code == 404
    assert client.get(f"/deployments/{deployment_id}/stats", headers=bob_headers).status_code == 404
    assert client.post(f"/deployments/{deployment_id}/stop", headers=bob_headers).status_code == 404
    assert client.post(f"/deployments/{deployment_id}/restart", headers=bob_headers).status_code == 404
    assert client.delete(f"/deployments/{deployment_id}", headers=bob_headers).status_code == 404


def test_random_uuid_is_404(client, register, auth_headers):
    tokens = register(email="ghost@x.com")
    r = client.get(
        "/deployments/00000000-0000-0000-0000-000000000000/logs",
        headers=auth_headers(tokens["access_token"]),
    )
    assert r.status_code == 404


def test_full_lifecycle(client, register, auth_headers, deploy_payload):
    tokens = register()
    headers = auth_headers(tokens["access_token"])

    r = client.post("/deployments", json=deploy_payload, headers=headers)
    deployment_id = r.json()["id"]

    r = client.get(f"/deployments/{deployment_id}/logs", headers=headers)
    assert r.status_code == 200
    assert "logs" in r.json()

    r = client.get(f"/deployments/{deployment_id}/stats", headers=headers)
    assert r.status_code == 200
    stats = r.json()
    assert set(stats) == {"cpu_percent", "ram_usage_mb", "ram_limit_mb", "ram_percent"}

    r = client.post(f"/deployments/{deployment_id}/stop", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "stopped"
    assert r.json()["stopped_at"] is not None

    r = client.post(f"/deployments/{deployment_id}/restart", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "running"

    r = client.delete(f"/deployments/{deployment_id}", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "removed"

    r = client.get("/deployments", headers=headers)
    assert r.json() == []

    r = client.get(f"/deployments/{deployment_id}/logs", headers=headers)
    assert r.status_code == 404


def test_stop_failure_reverts_status(client, register, auth_headers, deploy_payload, fake_docker):
    tokens = register()
    headers = auth_headers(tokens["access_token"])

    r = client.post("/deployments", json=deploy_payload, headers=headers)
    deployment_id = r.json()["id"]

    container = fake_docker.containers.get(r.json()["container_id"])

    def failing_stop():
        import docker.errors

        raise docker.errors.APIError("simulated stop failure")

    container.stop = failing_stop

    r = client.post(f"/deployments/{deployment_id}/stop", headers=headers)
    assert r.status_code == 502

    # status should have reverted to running, not be stuck at "stopping"
    r = client.get("/deployments", headers=headers)
    assert r.json()[0]["status"] == "running"


def test_remove_is_idempotent_when_container_already_gone(
    client, register, auth_headers, deploy_payload, fake_docker
):
    tokens = register()
    headers = auth_headers(tokens["access_token"])

    r = client.post("/deployments", json=deploy_payload, headers=headers)
    deployment_id = r.json()["id"]
    container_id = r.json()["container_id"]

    # simulate the container having vanished outside DockDeploy's knowledge
    fake_docker.containers._containers.pop(container_id, None)

    r = client.delete(f"/deployments/{deployment_id}", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "removed"
