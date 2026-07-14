def test_reconcile_no_drift_when_healthy(client, register, auth_headers, deploy_payload):
    tokens = register()
    headers = auth_headers(tokens["access_token"])

    client.post("/deployments", json=deploy_payload, headers=headers)

    r = client.post("/deployments/reconcile", headers=headers)
    assert r.status_code == 200
    assert r.json()["drift_events"] == []


def test_reconcile_detects_missing_container(client, register, auth_headers, deploy_payload, fake_docker):
    tokens = register()
    headers = auth_headers(tokens["access_token"])

    r = client.post("/deployments", json=deploy_payload, headers=headers)
    deployment_id = r.json()["id"]
    container_id = r.json()["container_id"]

    # container disappears without DockDeploy being told (e.g. manual docker rm)
    fake_docker.containers._containers.pop(container_id, None)

    r = client.post("/deployments/reconcile", headers=headers)
    assert r.status_code == 200
    events = r.json()["drift_events"]
    assert len(events) == 1
    assert events[0]["deployment_id"] == deployment_id
    assert events[0]["previous_status"] == "running"
    assert events[0]["new_status"] == "failed"

    r = client.get("/deployments", headers=headers)
    assert r.json()[0]["status"] == "failed"


def test_reconcile_is_scoped_to_current_user(client, register, auth_headers, deploy_payload, fake_docker):
    alice = register(email="alice@x.com")
    bob = register(email="bob@x.com")

    r = client.post("/deployments", json=deploy_payload, headers=auth_headers(alice["access_token"]))
    container_id = r.json()["container_id"]
    fake_docker.containers._containers.pop(container_id, None)

    # bob has no deployments, so his reconcile should be a no-op even though
    # alice's deployment is drifted
    r = client.post("/deployments/reconcile", headers=auth_headers(bob["access_token"]))
    assert r.json()["drift_events"] == []


def test_reconcile_idempotent_after_fixing_drift(client, register, auth_headers, deploy_payload, fake_docker):
    tokens = register()
    headers = auth_headers(tokens["access_token"])

    r = client.post("/deployments", json=deploy_payload, headers=headers)
    container_id = r.json()["container_id"]
    fake_docker.containers._containers.pop(container_id, None)

    first = client.post("/deployments/reconcile", headers=headers).json()
    assert len(first["drift_events"]) == 1

    second = client.post("/deployments/reconcile", headers=headers).json()
    assert second["drift_events"] == []
