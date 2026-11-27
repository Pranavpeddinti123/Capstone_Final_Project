from datetime import datetime, time
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.enums import BlockKind


def to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(word.title() for word in rest)


class DomainModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class MachineInput(DomainModel):
    id: str
    name: str
    busy_kw: float = Field(default=8, gt=0)
    idle_kw: float = Field(default=1, ge=0)


class WorkerInput(DomainModel):
    id: str
    name: str
    skills: list[str] = Field(default_factory=list)


class ShiftInput(DomainModel):
    weekday: int = Field(ge=0, le=6)
    start: time
    end: time


class BlockedWindowInput(DomainModel):
    resource_id: str | None = None
    start: datetime
    end: datetime
    kind: BlockKind

    @model_validator(mode="after")
    def valid_interval(self) -> Self:
        if self.end <= self.start:
            raise ValueError("invalid_interval")
        return self


class OperationInput(DomainModel):
    id: str
    sequence: int = Field(ge=0)
    machine_id: str
    duration_minutes: int = Field(gt=0)
    required_skill: str | None = None


class JobInput(DomainModel):
    id: str
    name: str
    priority: int = Field(default=1, ge=1, le=10)
    release_time: datetime
    deadline: datetime
    operations: list[OperationInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_job(self) -> Self:
        sequences = sorted(operation.sequence for operation in self.operations)
        if sequences != list(range(len(sequences))):
            raise ValueError("invalid_operation_sequence")
        if self.deadline <= self.release_time:
            raise ValueError("deadline_before_release")
        return self


class ScenarioInput(DomainModel):
    name: str
    timezone: str = "UTC"
    horizon_start: datetime
    horizon_end: datetime
    machines: list[MachineInput] = Field(min_length=1)
    workers: list[WorkerInput] = Field(default_factory=list)
    shifts: list[ShiftInput] = Field(min_length=1)
    blocked_windows: list[BlockedWindowInput] = Field(default_factory=list)
    jobs: list[JobInput] = Field(min_length=1)

    @model_validator(mode="after")
    def references_exist(self) -> Self:
        machine_ids = {machine.id for machine in self.machines}
        for job in self.jobs:
            for operation in job.operations:
                if operation.machine_id not in machine_ids:
                    raise ValueError(f"unknown_machine:{operation.machine_id}")
        if self.horizon_end <= self.horizon_start:
            raise ValueError("invalid_horizon")
        return self


class ScenarioView(ScenarioInput):
    id: str
    revision: int = 1
