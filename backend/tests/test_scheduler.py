import pytest

from app.scheduling.solver import (
    PriorityStrategy,
    SchedulingError,
    solve_schedule,
    validate_schedule,
)


def test_solver_respects_precedence_machine_capacity_and_break(demo_scenario_model) -> None:
    result = solve_schedule(demo_scenario_model, PriorityStrategy.EARLIEST_DUE_DATE)
    assert result.status in {"optimal", "feasible"}
    assert validate_schedule(demo_scenario_model, result) == []
    first, second = [item for item in result.operations if item.job_id == "J1"]
    assert first.end <= second.start
    assert not (
        first.start < demo_scenario_model.blocked_windows[0].end
        and first.end > demo_scenario_model.blocked_windows[0].start
    )


def test_solver_starts_operations_inside_the_configured_shift(demo_scenario_model) -> None:
    demo_scenario_model.horizon_start = demo_scenario_model.horizon_start.replace(hour=7)
    demo_scenario_model.jobs[0].release_time = demo_scenario_model.horizon_start
    result = solve_schedule(demo_scenario_model)
    assert min(item.start.hour for item in result.operations) >= 8


def test_solver_rejects_operation_without_an_eligible_worker(demo_scenario_model) -> None:
    demo_scenario_model.workers = []
    with pytest.raises(SchedulingError) as error:
        solve_schedule(demo_scenario_model)
    assert error.value.code == "no_eligible_worker"
