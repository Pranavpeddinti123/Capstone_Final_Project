from dataclasses import dataclass

from app.domain.schemas import ScenarioInput
from app.simulation.engine import SimulationResult


@dataclass(frozen=True, slots=True)
class Metrics:
    makespan_minutes: int
    total_tardiness_minutes: int
    machine_utilization: dict[str, float]
    throughput_jobs: int
    energy_kwh: float
    rescheduling_count: int


def calculate_metrics(scenario: ScenarioInput, result: SimulationResult) -> Metrics:
    span = max(result.makespan_minutes, 1)
    utilization = {
        key: min(value / span, 1.0) for key, value in result.machine_busy_minutes.items()
    }
    energy = sum(
        (
            result.machine_busy_minutes.get(machine.id, 0) * machine.busy_kw
            + max(span - result.machine_busy_minutes.get(machine.id, 0), 0) * machine.idle_kw
        )
        / 60
        for machine in scenario.machines
    )
    return Metrics(
        span,
        result.total_tardiness_minutes,
        utilization,
        result.completed_jobs,
        energy,
        result.rescheduling_count,
    )
