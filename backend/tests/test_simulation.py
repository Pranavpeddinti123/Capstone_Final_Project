from app.scheduling.solver import solve_schedule
from app.simulation.engine import FactorySimulator, SimulationEvent


def test_machine_failure_emits_event_and_reschedule_request(demo_scenario_model) -> None:
    schedule = solve_schedule(demo_scenario_model)
    simulator = FactorySimulator(demo_scenario_model, schedule, seed=17)
    simulator.inject(SimulationEvent.machine_failure("M1", at_minute=30, duration_minutes=60))
    result = simulator.run()
    assert result.events[0].kind == "machine_failed"
    assert result.rescheduling_count == 1
    assert result.seed == 17
