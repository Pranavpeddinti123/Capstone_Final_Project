from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.domain.schemas import ScenarioInput
from app.main import create_app


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        model_dir=tmp_path / "models",
        artifact_dir=tmp_path / "artifacts",
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def demo_scenario() -> dict:
    start = datetime(2026, 1, 5, 8, tzinfo=UTC).isoformat()
    end = datetime(2026, 1, 5, 18, tzinfo=UTC).isoformat()
    return {
        "name": "Demo Factory",
        "timezone": "UTC",
        "horizonStart": start,
        "horizonEnd": end,
        "machines": [
            {"id": "M1", "name": "Cutter", "busyKw": 8, "idleKw": 1},
            {"id": "M2", "name": "Mill", "busyKw": 10, "idleKw": 2},
        ],
        "workers": [{"id": "W1", "name": "Asha", "skills": ["operator"]}],
        "shifts": [{"weekday": 0, "start": "08:00", "end": "18:00"}],
        "blockedWindows": [
            {
                "resourceId": "M1",
                "start": "2026-01-05T12:00:00Z",
                "end": "2026-01-05T13:00:00Z",
                "kind": "break",
            }
        ],
        "jobs": [
            {
                "id": "J1",
                "name": "Housing",
                "priority": 5,
                "releaseTime": start,
                "deadline": end,
                "operations": [
                    {
                        "id": "J1-O1",
                        "sequence": 0,
                        "machineId": "M1",
                        "durationMinutes": 60,
                        "requiredSkill": "operator",
                    },
                    {
                        "id": "J1-O2",
                        "sequence": 1,
                        "machineId": "M2",
                        "durationMinutes": 90,
                        "requiredSkill": "operator",
                    },
                ],
            }
        ],
    }


@pytest.fixture
def demo_scenario_model(demo_scenario: dict) -> ScenarioInput:
    return ScenarioInput.model_validate(demo_scenario)
