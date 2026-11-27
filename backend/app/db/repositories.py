from uuid import uuid4

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db.models import ScenarioRecord
from app.domain.schemas import ScenarioInput, ScenarioView


class ScenarioRepository:
    def __init__(self, engine: Engine):
        self.engine = engine

    def create(self, scenario: ScenarioInput) -> ScenarioView:
        scenario_id = str(uuid4())
        payload = scenario.model_dump(mode="json", by_alias=True)
        with Session(self.engine) as session:
            session.add(ScenarioRecord(id=scenario_id, name=scenario.name, payload=payload))
            session.commit()
        return ScenarioView(id=scenario_id, revision=1, **payload)

    def get(self, scenario_id: str) -> ScenarioView | None:
        with Session(self.engine) as session:
            record = session.get(ScenarioRecord, scenario_id)
            if record is None:
                return None
            return ScenarioView(id=record.id, revision=record.revision, **record.payload)

    def update(self, scenario_id: str, scenario: ScenarioInput) -> ScenarioView | None:
        payload = scenario.model_dump(mode="json", by_alias=True)
        payload.pop("id", None)
        payload.pop("revision", None)
        with Session(self.engine) as session:
            record = session.get(ScenarioRecord, scenario_id)
            if record is None:
                return None
            record.payload = payload
            record.name = scenario.name
            record.revision += 1
            session.commit()
            return ScenarioView(id=record.id, revision=record.revision, **record.payload)

    def list(self) -> list[ScenarioView]:
        with Session(self.engine) as session:
            records = session.scalars(
                select(ScenarioRecord).order_by(ScenarioRecord.created_at)
            ).all()
            return [
                ScenarioView(id=row.id, revision=row.revision, **row.payload) for row in records
            ]
