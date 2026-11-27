def test_create_and_read_scenario(client, demo_scenario) -> None:
    created = client.post("/api/v1/scenarios", json=demo_scenario)
    assert created.status_code == 201
    scenario_id = created.json()["id"]
    loaded = client.get(f"/api/v1/scenarios/{scenario_id}")
    assert loaded.status_code == 200
    assert loaded.json()["jobs"][0]["operations"][0]["machineId"] == "M1"


def test_rejects_duplicate_operation_sequence(client, demo_scenario) -> None:
    demo_scenario["jobs"][0]["operations"][1]["sequence"] = 0
    response = client.post("/api/v1/scenarios", json=demo_scenario)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_operation_sequence"
    assert response.json()["error"]["field"] == "jobs.0.operations"
