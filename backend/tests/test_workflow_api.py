def test_baseline_hybrid_simulation_and_comparison(client, demo_scenario) -> None:
    scenario = client.post("/api/v1/scenarios", json=demo_scenario).json()
    baseline = client.post("/api/v1/schedules/baseline", json={"scenarioId": scenario["id"]})
    assert baseline.status_code == 200
    assert baseline.json()["strategy"] == "baseline"
    hybrid = client.post(
        "/api/v1/schedules/hybrid", json={"scenarioId": scenario["id"], "action": [3, 1]}
    )
    assert hybrid.status_code == 200
    assert hybrid.json()["strategy"] == "hybrid_fallback"
    assert hybrid.json()["decision"]["source"] == "deterministic_fallback"
    comparison = client.post(
        "/api/v1/experiments/compare", json={"scenarioId": scenario["id"], "seed": 11}
    )
    assert comparison.status_code == 200
    assert set(comparison.json()["metrics"]) == {"baseline", "hybrid"}


def test_trained_ppo_model_drives_hybrid_decision(client, demo_scenario) -> None:
    scenario = client.post("/api/v1/scenarios", json=demo_scenario).json()
    trained = client.post(
        "/api/v1/rl/train",
        json={"scenarioId": scenario["id"], "totalTimesteps": 64, "seed": 7},
    )
    assert trained.status_code == 200
    hybrid = client.post("/api/v1/schedules/hybrid", json={"scenarioId": scenario["id"]})
    assert hybrid.status_code == 200
    assert hybrid.json()["strategy"] == "hybrid_ppo_guided"
    assert hybrid.json()["decision"]["source"] == "ppo_model"


def test_digital_twin_disruption_and_reset(client, demo_scenario) -> None:
    scenario = client.post("/api/v1/scenarios", json=demo_scenario).json()

    # 1. Test machine failure disruption
    fail_res = client.post(
        "/api/v1/simulation/disrupt",
        json={
            "scenarioId": scenario["id"],
            "disruptionType": "machine_failure",
            "machineId": "M1",
            "atMinute": 30,
            "durationMinutes": 45,
        },
    )
    assert fail_res.status_code == 200
    data = fail_res.json()
    assert data["status"] == "rescheduled"
    assert data["disruptionType"] == "machine_failure"
    assert len(data["events"]) > 0
    assert "schedule" in data

    # 2. Test rush order disruption
    rush_res = client.post(
        "/api/v1/simulation/disrupt",
        json={
            "scenarioId": scenario["id"],
            "disruptionType": "rush_order",
            "atMinute": 60,
            "rushName": "Emergency High Priority Flange",
        },
    )
    assert rush_res.status_code == 200
    rush_data = rush_res.json()
    assert rush_data["status"] == "rescheduled"
    assert rush_data["disruptionType"] == "rush_order"
    assert "rushJob" in rush_data

    # 3. Test reset simulation
    reset_res = client.post(
        "/api/v1/simulation/reset",
        json={"scenarioId": scenario["id"]},
    )
    assert reset_res.status_code == 200
    reset_data = reset_res.json()
    assert reset_data["status"] == "reset"
    assert reset_data["schedule"]["strategy"] == "baseline"
