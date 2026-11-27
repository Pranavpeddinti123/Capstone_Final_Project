from dataclasses import dataclass, field

import simpy

from app.domain.schemas import ScenarioInput
from app.scheduling.solver import ScheduleResult


@dataclass(frozen=True, slots=True)
class SimulationEvent:
    kind: str
    resource_id: str
    at_minute: int
    duration_minutes: int = 0

    @classmethod
    def machine_failure(
        cls, machine_id: str, at_minute: int, duration_minutes: int
    ) -> "SimulationEvent":
        return cls("machine_failed", machine_id, at_minute, duration_minutes)


@dataclass(frozen=True, slots=True)
class SimulationResult:
    seed: int
    events: list[SimulationEvent]
    makespan_minutes: int
    rescheduling_count: int
    completed_jobs: int
    machine_busy_minutes: dict[str, int] = field(default_factory=dict)
    total_tardiness_minutes: int = 0


class FactorySimulator:
    def __init__(self, scenario: ScenarioInput, schedule: ScheduleResult, seed: int):
        self.scenario = scenario
        self.schedule = schedule
        self.seed = seed
        self.env = simpy.Environment()
        self.pending: list[SimulationEvent] = []
        self.recorded: list[SimulationEvent] = []

    def inject(self, event: SimulationEvent) -> None:
        if event.at_minute < self.env.now:
            raise ValueError("event_in_past")
        self.pending.append(event)

    def _emit(self, event: SimulationEvent):
        yield self.env.timeout(event.at_minute - self.env.now)
        self.recorded.append(event)

    def run(self) -> SimulationResult:
        for event in sorted(self.pending, key=lambda item: item.at_minute):
            self.env.process(self._emit(event))
        horizon = max(
            [self.schedule.makespan_minutes, *(event.at_minute for event in self.pending)],
            default=0,
        )
        self.env.run(until=horizon + 1)
        busy = {machine.id: 0 for machine in self.scenario.machines}
        for operation in self.schedule.operations:
            busy[operation.machine_id] += int(
                (operation.end - operation.start).total_seconds() // 60
            )
        return SimulationResult(
            seed=self.seed,
            events=list(self.recorded),
            makespan_minutes=self.schedule.makespan_minutes,
            rescheduling_count=sum(
                event.kind in {"machine_failed", "worker_absent", "rush_order"}
                for event in self.recorded
            ),
            completed_jobs=len(self.scenario.jobs),
            machine_busy_minutes=busy,
            total_tardiness_minutes=getattr(self.schedule, "total_tardiness_minutes", 0),
        )
