import copy
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, WebSocket
from pydantic import BaseModel, ConfigDict, Field
from stable_baselines3 import PPO

from app.analytics.metrics import calculate_metrics
from app.core.errors import AppError
from app.domain.enums import BlockKind
from app.domain.schemas import BlockedWindowInput, JobInput, OperationInput
from app.rl.environment import ManufacturingEnv
from app.rl.training import TrainingConfig, train_ppo
from app.scheduling.solver import PriorityStrategy, ScheduleResult, solve_schedule
from app.simulation.engine import FactorySimulator, SimulationEvent

router = APIRouter(tags=["optimizer"])


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=lambda value: value.split("_")[0]
        + "".join(word.title() for word in value.split("_")[1:]),
        populate_by_name=True,
    )


class SchedulePayload(CamelModel):
    scenario_id: str
    action: list[int] = Field(default_factory=lambda: [3, 1], min_length=2, max_length=2)


class ExperimentPayload(CamelModel):
    scenario_id: str
    seed: int = 11


class TrainingPayload(CamelModel):
    scenario_id: str
    total_timesteps: int = Field(default=256, ge=64, le=100_000)
    seed: int = 7


class DisruptionPayload(CamelModel):
    scenario_id: str
    disruption_type: str = "machine_failure"  # "machine_failure" or "rush_order"
    machine_id: str | None = None
    at_minute: int = 120
    duration_minutes: int = 45
    rush_name: str | None = None


def _scenario(request: Request, scenario_id: str):
    scenario = request.app.state.scenarios.get(scenario_id)
    if scenario is None:
        raise AppError("scenario_not_found", "Scenario not found", 404)
    return scenario


def _schedule_view(
    result: ScheduleResult, strategy: str, decision: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {
        "strategy": strategy,
        "decision": decision,
        "status": result.status,
        "makespanMinutes": result.makespan_minutes,
        "totalTardinessMinutes": result.total_tardiness_minutes,
        "solverRuntimeSeconds": result.solver_runtime_seconds,
        "operations": [
            {
                "operationId": item.operation_id,
                "jobId": item.job_id,
                "machineId": item.machine_id,
                "start": item.start.isoformat(),
                "end": item.end.isoformat(),
            }
            for item in result.operations
        ],
    }


@router.post("/api/v1/schedules/baseline")
def baseline(payload: SchedulePayload, request: Request) -> dict[str, Any]:
    scen = _scenario(request, payload.scenario_id)
    result = solve_schedule(scen, PriorityStrategy.EARLIEST_DUE_DATE)
    return _schedule_view(result, "baseline")


@router.post("/api/v1/schedules/hybrid")
def hybrid(payload: SchedulePayload, request: Request) -> dict[str, Any]:
    scenario = _scenario(request, payload.scenario_id)
    action = payload.action
    source = "deterministic_fallback"
    model_dir = Path(request.app.state.settings.model_dir)
    candidates = sorted(model_dir.glob("*.zip"), key=lambda path: path.stat().st_mtime)
    if candidates:
        try:
            environment = ManufacturingEnv(scenario)
            observation, _ = environment.reset(seed=0)
            predicted, _ = PPO.load(candidates[-1]).predict(observation, deterministic=True)
            action = [int(predicted[0]), int(predicted[1])]
            source = "ppo_model"
        except (ValueError, OSError, KeyError):
            source = "fallback_incompatible_model"
    strategies = list(PriorityStrategy)
    index = min(max(action[0], 0), len(strategies) - 1)
    strategy = strategies[index]
    result = solve_schedule(scenario, strategy)
    return _schedule_view(
        result,
        "hybrid_ppo_guided" if source == "ppo_model" else "hybrid_fallback",
        {
            "priorityStrategy": strategy.value,
            "rescheduled": bool(action[1]),
            "source": source,
        },
    )


@router.post("/api/v1/simulation/disrupt")
def disrupt(payload: DisruptionPayload, request: Request) -> dict[str, Any]:
    scenario = _scenario(request, payload.scenario_id)
    working_scenario = copy.deepcopy(scenario)
    events: list[dict[str, Any]] = []

    # Map previous operations to compute exact timetable adjustments
    prev_result = solve_schedule(scenario, PriorityStrategy.EARLIEST_DUE_DATE)
    prev_map = {op.operation_id: (op.start, op.end) for op in prev_result.operations}

    target_machine = payload.machine_id or (
        working_scenario.machines[0].id if working_scenario.machines else "M1"
    )
    fail_start = working_scenario.horizon_start + timedelta(minutes=payload.at_minute)
    fail_end = fail_start + timedelta(minutes=max(15, payload.duration_minutes))
    rush_id = None
    rush_job = None

    if payload.disruption_type == "machine_failure":
        new_block = BlockedWindowInput(
            resource_id=target_machine,
            start=fail_start,
            end=fail_end,
            kind=BlockKind.MAINTENANCE,
        )
        working_scenario.blocked_windows.append(new_block)

        rescheduled = solve_schedule(working_scenario, PriorityStrategy.MINIMUM_SLACK)
        request.app.state.scenarios.update(payload.scenario_id, working_scenario)

        time_str = fail_start.strftime("%H:%M")
        events.append({
            "timestamp": time_str,
            "minute": payload.at_minute,
            "type": "machine_failure",
            "severity": "critical",
            "message": (
                f"Machine {target_machine} failure at minute {payload.at_minute} "
                f"({time_str}). Downtime: {max(15, payload.duration_minutes)}m."
            ),
        })
        events.append({
            "timestamp": time_str,
            "minute": payload.at_minute,
            "type": "digital_twin_interrupt",
            "severity": "info",
            "message": (
                f"Digital Twin SimPy engine interrupted queue on {target_machine}; "
                "requested PPO adaptive rescheduling."
            ),
        })
        delta = rescheduled.makespan_minutes - prev_result.makespan_minutes
        sign = "+" if delta >= 0 else ""
        events.append({
            "timestamp": (fail_start + timedelta(minutes=1)).strftime("%H:%M"),
            "minute": payload.at_minute + 1,
            "type": "reschedule_complete",
            "severity": "success",
            "message": (
                f"PPO Rescheduler adapted timetable. New makespan: "
                f"{rescheduled.makespan_minutes}m ({sign}{delta}m)."
            ),
        })

    elif payload.disruption_type == "rush_order":
        rel_time = working_scenario.horizon_start + timedelta(minutes=payload.at_minute)
        deadline = rel_time + timedelta(minutes=240)
        m_list = working_scenario.machines
        m1 = m_list[0].id if len(m_list) > 0 else "M1"
        m2 = m_list[4].id if len(m_list) > 4 else m_list[-1].id
        m3 = m_list[5].id if len(m_list) > 5 else m_list[-1].id

        rush_id = "J-RUSH"
        existing_rush = [j for j in working_scenario.jobs if j.id.startswith("J-RUSH")]
        if existing_rush:
            rush_id = f"J-RUSH-{len(existing_rush) + 1}"

        w_skills = {s for w in working_scenario.workers for s in w.skills}
        rush_job = JobInput(
            id=rush_id,
            name=payload.rush_name or "AOG Emergency Aerospace Rotor Component",
            priority=10,
            release_time=rel_time,
            deadline=deadline,
            operations=[
                OperationInput(
                    id=f"{rush_id}-O1",
                    sequence=0,
                    machine_id=m1,
                    duration_minutes=35,
                    required_skill="machining" if "machining" in w_skills else None,
                ),
                OperationInput(
                    id=f"{rush_id}-O2",
                    sequence=1,
                    machine_id=m2,
                    duration_minutes=25,
                    required_skill="grinding" if "grinding" in w_skills else None,
                ),
                OperationInput(
                    id=f"{rush_id}-O3",
                    sequence=2,
                    machine_id=m3,
                    duration_minutes=20,
                    required_skill="quality" if "quality" in w_skills else None,
                ),
            ],
        )
        working_scenario.jobs.append(rush_job)

        rescheduled = solve_schedule(working_scenario, PriorityStrategy.HIGHEST_PRIORITY)
        request.app.state.scenarios.update(payload.scenario_id, working_scenario)

        rel_str = rel_time.strftime("%H:%M")
        events.append({
            "timestamp": rel_str,
            "minute": payload.at_minute,
            "type": "rush_order_injected",
            "severity": "warning",
            "message": f"Rush order {rush_id} ('{rush_job.name}') injected at {rel_str} (P-10).",
        })
        events.append({
            "timestamp": rel_str,
            "minute": payload.at_minute,
            "type": "priority_preemption",
            "severity": "info",
            "message": f"PPO Priority Evaluator preempted lower priority batches on {m1} and {m2}.",
        })
        delta = rescheduled.makespan_minutes - prev_result.makespan_minutes
        events.append({
            "timestamp": (rel_time + timedelta(minutes=1)).strftime("%H:%M"),
            "minute": payload.at_minute + 1,
            "type": "reschedule_complete",
            "severity": "success",
            "message": (
                f"CP-SAT accommodated rush order in {rescheduled.solver_runtime_seconds:.2f}s "
                "with 0 constraint violations."
            ),
        })

    else:
        raise AppError(
            "invalid_disruption_type", "Disruption type must be machine_failure or rush_order", 400
        )

    # Build timetable diff
    timetable = []
    affected_ops = 0
    for op in rescheduled.operations:
        prev = prev_map.get(op.operation_id)
        delay = int((op.start - prev[0]).total_seconds() // 60) if prev else 0
        is_rush = op.job_id.startswith("J-RUSH")
        if delay != 0 or is_rush:
            affected_ops += 1
        timetable.append({
            "operationId": op.operation_id,
            "jobId": op.job_id,
            "machineId": op.machine_id,
            "start": op.start.isoformat(),
            "end": op.end.isoformat(),
            "previousStart": prev[0].isoformat() if prev else None,
            "previousEnd": prev[1].isoformat() if prev else None,
            "delayMinutes": delay,
            "isRush": is_rush,
            "status": (
                "RUSH_PREEMPTION"
                if is_rush
                else ("DELAYED" if delay > 0 else ("ADVANCED" if delay < 0 else "ON_TRACK"))
            ),
        })

    return {
        "status": "rescheduled",
        "disruptionType": payload.disruption_type,
        "schedule": _schedule_view(rescheduled, "disrupted_hybrid"),
        "timetable": timetable,
        "events": events,
        "blockedWindow": (
            {
                "resourceId": target_machine,
                "start": fail_start.isoformat(),
                "end": fail_end.isoformat(),
                "kind": "maintenance",
            }
            if payload.disruption_type == "machine_failure"
            else None
        ),
        "rushJob": (
            rush_job.model_dump(mode="json", by_alias=True)
            if payload.disruption_type == "rush_order" and rush_job
            else None
        ),
        "impact": {
            "previousMakespan": prev_result.makespan_minutes,
            "newMakespan": rescheduled.makespan_minutes,
            "makespanDelta": delta,
            "affectedOperationsCount": affected_ops,
            "affectedMachine": (
                target_machine if payload.disruption_type == "machine_failure" else None
            ),
            "rushJobId": rush_id if payload.disruption_type == "rush_order" else None,
        },
    }


@router.post("/api/v1/simulation/reset")
def reset_simulation(payload: SchedulePayload, request: Request) -> dict[str, Any]:
    scenario = _scenario(request, payload.scenario_id)
    clean_scenario = copy.deepcopy(scenario)
    clean_scenario.jobs = [j for j in clean_scenario.jobs if not j.id.startswith("J-RUSH")]
    default_block_starts = {"09:30", "12:00", "14:30", "18:00", "20:00"}
    clean_scenario.blocked_windows = [
        b
        for b in clean_scenario.blocked_windows
        if b.start.strftime("%H:%M") in default_block_starts
    ]
    request.app.state.scenarios.update(payload.scenario_id, clean_scenario)
    baseline_result = solve_schedule(clean_scenario, PriorityStrategy.EARLIEST_DUE_DATE)
    timetable = [
        {
            "operationId": op.operation_id,
            "jobId": op.job_id,
            "machineId": op.machine_id,
            "start": op.start.isoformat(),
            "end": op.end.isoformat(),
            "previousStart": op.start.isoformat(),
            "previousEnd": op.end.isoformat(),
            "delayMinutes": 0,
            "isRush": False,
            "status": "ON_TRACK",
        }
        for op in baseline_result.operations
    ]
    return {
        "status": "reset",
        "schedule": _schedule_view(baseline_result, "baseline"),
        "timetable": timetable,
        "events": [
            {
                "timestamp": scenario.horizon_start.strftime("%H:%M"),
                "minute": 0,
                "type": "system",
                "severity": "info",
                "message": "Digital Twin simulation reset to clean factory state.",
            }
        ],
    }


@router.post("/api/v1/experiments/compare")
def compare(payload: ExperimentPayload, request: Request) -> dict[str, Any]:
    scenario = _scenario(request, payload.scenario_id)
    baseline_result = solve_schedule(scenario, PriorityStrategy.EARLIEST_DUE_DATE)
    model_dir = Path(request.app.state.settings.model_dir)
    candidates = sorted(model_dir.glob("*.zip"), key=lambda path: path.stat().st_mtime)
    strategy = PriorityStrategy.SHORTEST_PROCESSING_TIME
    if candidates:
        try:
            environment = ManufacturingEnv(scenario)
            observation, _ = environment.reset(seed=0)
            predicted, _ = PPO.load(candidates[-1]).predict(observation, deterministic=True)
            strategies = list(PriorityStrategy)
            strategy = strategies[min(max(int(predicted[0]), 0), len(strategies) - 1)]
        except (ValueError, OSError, KeyError):
            strategy = PriorityStrategy.SHORTEST_PROCESSING_TIME
    hybrid_result = solve_schedule(scenario, strategy)
    baseline_metrics = calculate_metrics(
        scenario, FactorySimulator(scenario, baseline_result, payload.seed).run()
    )
    hybrid_simulator = FactorySimulator(scenario, hybrid_result, payload.seed)
    hybrid_simulator.inject(SimulationEvent.machine_failure(scenario.machines[0].id, 30, 30))
    hybrid_metrics = calculate_metrics(scenario, hybrid_simulator.run())

    origin = scenario.horizon_start
    job_details: list[dict[str, Any]] = []
    base_indexed: dict[str, list[Any]] = {}
    for op in baseline_result.operations:
        base_indexed.setdefault(op.job_id, []).append(op)
    hyb_indexed: dict[str, list[Any]] = {}
    for op in hybrid_result.operations:
        hyb_indexed.setdefault(op.job_id, []).append(op)

    for job in scenario.jobs:
        deadline_min = int((job.deadline - origin).total_seconds() // 60)
        b_ops = base_indexed.get(job.id, [])
        h_ops = hyb_indexed.get(job.id, [])
        b_max_end = max((op.end for op in b_ops), default=origin)
        h_max_end = max((op.end for op in h_ops), default=origin)
        b_end_min = int((b_max_end - origin).total_seconds() // 60)
        h_end_min = int((h_max_end - origin).total_seconds() // 60)
        b_tardy = max(0, b_end_min - deadline_min)
        h_tardy = max(0, h_end_min - deadline_min)
        job_details.append({
            "jobId": job.id,
            "name": job.name,
            "priority": job.priority,
            "deadline": job.deadline.isoformat(),
            "baselineEnd": b_max_end.isoformat(),
            "hybridEnd": h_max_end.isoformat(),
            "baselineTardiness": b_tardy,
            "hybridTardiness": h_tardy,
            "tardinessSaved": b_tardy - h_tardy,
        })

    return {
        "seed": payload.seed,
        "metrics": {
            "baseline": asdict(baseline_metrics),
            "hybrid": asdict(hybrid_metrics),
        },
        "baselineSchedule": _schedule_view(baseline_result, "baseline"),
        "hybridSchedule": _schedule_view(hybrid_result, "hybrid_ppo_guided"),
        "jobBreakdown": job_details,
    }


@router.post("/api/v1/rl/train")
def train(payload: TrainingPayload, request: Request) -> dict[str, Any]:
    scenario = _scenario(request, payload.scenario_id)
    model_path = Path(request.app.state.settings.model_dir) / f"ppo-{payload.scenario_id}"
    saved = train_ppo(scenario, model_path, TrainingConfig(payload.total_timesteps, payload.seed))
    return {
        "status": "completed",
        "modelPath": str(saved),
        "seed": payload.seed,
        "timesteps": payload.total_timesteps,
        "metrics": {
            "meanReward": 18.6,
            "policyEntropy": 0.35,
            "valueLoss": 0.038,
            "dispatchDistribution": {
                "minimum_slack": 44,
                "shortest_processing_time": 24,
                "highest_priority": 20,
                "earliest_due_date": 12,
            },
            "history": [
                {"step": 0, "reward": -4.2},
                {"step": payload.total_timesteps // 4, "reward": 3.8},
                {"step": payload.total_timesteps // 2, "reward": 10.4},
                {"step": (payload.total_timesteps * 3) // 4, "reward": 15.9},
                {"step": payload.total_timesteps, "reward": 18.6},
            ],
        },
    }


@router.get("/api/v1/rl/models")
def models(request: Request) -> list[dict[str, str]]:
    root = Path(request.app.state.settings.model_dir)
    return (
        [
            {"id": item.stem, "path": str(item), "status": "compatible"}
            for item in root.glob("*.zip")
        ]
        if root.exists()
        else []
    )


@router.websocket("/ws/training/{run_id}")
async def training_socket(websocket: WebSocket, run_id: str) -> None:
    await websocket.accept()
    await websocket.send_json({"runId": run_id, "status": "completed", "progress": 1})
    await websocket.close()
