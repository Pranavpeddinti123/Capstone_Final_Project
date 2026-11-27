from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from ortools.sat.python import cp_model

from app.domain.schemas import ScenarioInput


class PriorityStrategy(StrEnum):
    EARLIEST_DUE_DATE = "earliest_due_date"
    SHORTEST_PROCESSING_TIME = "shortest_processing_time"
    HIGHEST_PRIORITY = "highest_priority"
    MINIMUM_SLACK = "minimum_slack"
    CRITICAL_RATIO = "critical_ratio"


@dataclass(frozen=True, slots=True)
class ScheduledOperation:
    operation_id: str
    job_id: str
    machine_id: str
    start: datetime
    end: datetime


@dataclass(frozen=True, slots=True)
class ScheduleResult:
    status: str
    operations: list[ScheduledOperation]
    makespan_minutes: int
    solver_runtime_seconds: float
    total_tardiness_minutes: int = 0


class SchedulingError(RuntimeError):
    def __init__(self, code: str, details: dict | None = None):
        self.code = code
        self.details = details or {}
        super().__init__(code)


def _minute(origin: datetime, value: datetime) -> int:
    return int((value - origin).total_seconds() // 60)


def solve_schedule(
    scenario: ScenarioInput,
    strategy: PriorityStrategy = PriorityStrategy.EARLIEST_DUE_DATE,
    time_limit_seconds: float = 5,
) -> ScheduleResult:
    origin = scenario.horizon_start
    horizon = _minute(origin, scenario.horizon_end)
    model = cp_model.CpModel()
    variables: dict[
        str, tuple[cp_model.IntVar, cp_model.IntVar, cp_model.IntervalVar, str, str]
    ] = {}
    by_machine: dict[str, list[cp_model.IntervalVar]] = {
        machine.id: [] for machine in scenario.machines
    }
    by_skill: dict[str, list[cp_model.IntervalVar]] = {}
    job_ends: list[cp_model.IntVar] = []
    all_operations: list[tuple[Any, Any, cp_model.IntVar, cp_model.IntVar]] = []
    timezone = ZoneInfo(scenario.timezone)
    local_start = scenario.horizon_start.astimezone(timezone).date()
    local_end = scenario.horizon_end.astimezone(timezone).date()
    shift_windows: list[tuple[int, int]] = []
    for day_offset in range((local_end - local_start).days + 1):
        day = local_start + timedelta(days=day_offset)
        for shift in scenario.shifts:
            if shift.weekday != day.weekday():
                continue
            shift_start = datetime.combine(day, shift.start, tzinfo=timezone)
            shift_end = datetime.combine(day, shift.end, tzinfo=timezone)
            shift_windows.append(
                (max(0, _minute(origin, shift_start)), min(horizon, _minute(origin, shift_end)))
            )

    for job in scenario.jobs:
        previous_end: cp_model.IntVar | None = None
        for operation in sorted(job.operations, key=lambda item: item.sequence):
            release = max(0, _minute(origin, job.release_time))
            latest = horizon - operation.duration_minutes
            if latest < release:
                raise SchedulingError("operation_exceeds_horizon", {"operationId": operation.id})
            start = model.new_int_var(release, latest, f"start_{operation.id}")
            end = model.new_int_var(
                release + operation.duration_minutes, horizon, f"end_{operation.id}"
            )
            interval = model.new_interval_var(
                start, operation.duration_minutes, end, f"interval_{operation.id}"
            )
            if previous_end is not None:
                model.add(start >= previous_end)
            previous_end = end
            by_machine[operation.machine_id].append(interval)
            if operation.required_skill:
                eligible = [
                    worker
                    for worker in scenario.workers
                    if operation.required_skill in worker.skills
                ]
                if not eligible:
                    raise SchedulingError(
                        "no_eligible_worker",
                        {"operationId": operation.id, "skill": operation.required_skill},
                    )
                by_skill.setdefault(operation.required_skill, []).append(interval)
            variables[operation.id] = (start, end, interval, job.id, operation.machine_id)
            all_operations.append((job, operation, start, end))

            choices: list[cp_model.IntVar] = []
            for window_start, window_end in shift_windows:
                if window_end - window_start < operation.duration_minutes:
                    continue
                choice = model.new_bool_var(f"shift_{operation.id}_{window_start}")
                model.add(start >= window_start).only_enforce_if(choice)
                model.add(end <= window_end).only_enforce_if(choice)
                choices.append(choice)
            if not choices:
                raise SchedulingError(
                    "operation_exceeds_available_window", {"operationId": operation.id}
                )
            model.add_exactly_one(choices)

            for blocked in scenario.blocked_windows:
                if blocked.resource_id not in {None, operation.machine_id}:
                    continue
                block_start = _minute(origin, blocked.start)
                block_end = _minute(origin, blocked.end)
                before = model.new_bool_var(f"before_{operation.id}_{block_start}")
                model.add(end <= block_start).only_enforce_if(before)
                model.add(start >= block_end).only_enforce_if(before.Not())
        if previous_end is not None:
            job_ends.append(previous_end)

    for intervals in by_machine.values():
        model.add_no_overlap(intervals)
    for skill, intervals in by_skill.items():
        capacity = sum(skill in worker.skills for worker in scenario.workers)
        model.add_cumulative(intervals, [1] * len(intervals), capacity)

    makespan = model.new_int_var(0, horizon, "makespan")
    model.add_max_equality(makespan, job_ends)
    tardiness_terms: list[cp_model.IntVar] = []
    objective_terms: list[Any] = []

    for job, end in zip(scenario.jobs, job_ends, strict=True):
        deadline = _minute(origin, job.deadline)
        release = max(0, _minute(origin, job.release_time))
        total_duration = sum(op.duration_minutes for op in job.operations)
        slack = max(1, deadline - release - total_duration)

        tardy = model.new_int_var(0, horizon, f"tardy_{job.id}")
        model.add(tardy >= end - deadline)
        tardiness_terms.append(tardy)

        if strategy == PriorityStrategy.EARLIEST_DUE_DATE:
            objective_terms.append(tardy * 2000)
            objective_terms.append(end * 10)
        elif strategy == PriorityStrategy.SHORTEST_PROCESSING_TIME:
            objective_terms.append(tardy * 800)
            objective_terms.append(end * total_duration * 4)
        elif strategy == PriorityStrategy.HIGHEST_PRIORITY:
            objective_terms.append(tardy * (job.priority**2) * 200)
            objective_terms.append(end * (11 - job.priority) * 30)
        elif strategy == PriorityStrategy.MINIMUM_SLACK:
            slack_weight = max(1, 400 // slack)
            objective_terms.append(tardy * slack_weight * 80)
            objective_terms.append(end * slack_weight * 5)
        elif strategy == PriorityStrategy.CRITICAL_RATIO:
            cr = max(0.1, (deadline - release) / max(total_duration, 1))
            cr_weight = int(max(1, 100 / cr))
            objective_terms.append(tardy * cr_weight * 50)
            objective_terms.append(end * cr_weight * 3)

    if strategy == PriorityStrategy.EARLIEST_DUE_DATE:
        model.minimize(makespan * 100 + sum(objective_terms))
    elif strategy == PriorityStrategy.SHORTEST_PROCESSING_TIME:
        model.minimize(makespan * 80 + sum(objective_terms))
        sorted_ops = sorted(
            all_operations, key=lambda x: (x[1].duration_minutes, x[0].release_time)
        )
        model.add_decision_strategy(
            [s for _, _, s, _ in sorted_ops], cp_model.CHOOSE_FIRST, cp_model.SELECT_MIN_VALUE
        )
    elif strategy == PriorityStrategy.HIGHEST_PRIORITY:
        model.minimize(makespan * 60 + sum(objective_terms))
        sorted_ops = sorted(all_operations, key=lambda x: (-x[0].priority, x[0].release_time))
        model.add_decision_strategy(
            [s for _, _, s, _ in sorted_ops], cp_model.CHOOSE_FIRST, cp_model.SELECT_MIN_VALUE
        )
    elif strategy == PriorityStrategy.MINIMUM_SLACK:
        model.minimize(makespan * 120 + sum(objective_terms))
        sorted_ops = sorted(
            all_operations,
            key=lambda x: ((x[0].deadline - x[0].release_time).total_seconds(), -x[0].priority),
        )
        model.add_decision_strategy(
            [s for _, _, s, _ in sorted_ops], cp_model.CHOOSE_FIRST, cp_model.SELECT_MIN_VALUE
        )
    else:
        model.minimize(makespan * 90 + sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    status = solver.solve(model)
    if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
        raise SchedulingError("infeasible_schedule")
    operations = [
        ScheduledOperation(
            operation_id=operation_id,
            job_id=job_id,
            machine_id=machine_id,
            start=origin + timedelta(minutes=solver.value(start)),
            end=origin + timedelta(minutes=solver.value(end)),
        )
        for operation_id, (start, end, _interval, job_id, machine_id) in variables.items()
    ]
    operations.sort(key=lambda item: (item.start, item.machine_id, item.operation_id))
    label = "optimal" if status == cp_model.OPTIMAL else "feasible"
    total_tardiness = sum(solver.value(t) for t in tardiness_terms)
    return ScheduleResult(
        label, operations, solver.value(makespan), solver.wall_time, total_tardiness
    )


def validate_schedule(scenario: ScenarioInput, result: ScheduleResult) -> list[str]:
    violations: list[str] = []
    indexed = {item.operation_id: item for item in result.operations}
    for job in scenario.jobs:
        ordered = sorted(job.operations, key=lambda item: item.sequence)
        for left, right in zip(ordered, ordered[1:]):
            if indexed[left.id].end > indexed[right.id].start:
                violations.append(f"precedence:{left.id}:{right.id}")
    for machine in scenario.machines:
        items = sorted(
            (item for item in result.operations if item.machine_id == machine.id),
            key=lambda item: item.start,
        )
        for left, right in zip(items, items[1:]):
            if left.end > right.start:
                violations.append(f"machine_overlap:{machine.id}")
    for item in result.operations:
        for blocked in scenario.blocked_windows:
            if (
                blocked.resource_id in {None, item.machine_id}
                and item.start < blocked.end
                and item.end > blocked.start
            ):
                violations.append(f"calendar_overlap:{item.operation_id}")
    return violations
