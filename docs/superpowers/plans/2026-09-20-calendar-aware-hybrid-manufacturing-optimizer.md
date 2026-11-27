# Calendar-Aware Hybrid Manufacturing Optimizer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a locally runnable application that combines PPO decisions with OR-Tools constraint-safe scheduling, executes schedules in a SimPy digital twin, and compares hybrid and baseline results in a React interface.

**Architecture:** A Vite React client communicates with a modular FastAPI backend over REST and WebSocket. The backend isolates calendar normalization, CP-SAT scheduling, simulation, Gymnasium/PPO training, analytics, and SQLite persistence behind typed interfaces so each subsystem can be tested independently.

**Tech Stack:** Python 3.12, FastAPI 0.116.1, Pydantic 2.11.7, SQLAlchemy 2.0.43, Alembic 1.16.5, OR-Tools 9.14.6206, SimPy 4.1.1, Gymnasium 1.2.0, Stable-Baselines3 2.7.0, PyTorch 2.8.0, pytest 8.4.1, Node.js 22, React 19.1.1, TypeScript 5.9.2, Vite 7.1.4, Tailwind CSS 4.1.12, TanStack Query 5.87.1, Recharts 3.1.2, Vitest 3.2.4, Playwright 1.55.0.

**Spec:** `docs/superpowers/specs/2026-09-20-calendar-aware-hybrid-manufacturing-optimizer-design.md`

## Global Constraints

- The system runs locally and favors reproducibility, clear behavior, and explainability over production-scale distributed infrastructure.
- Spring Boot, Kafka, Redis, PostgreSQL, Kubernetes, AWS, and live cloud deployment are excluded.
- SQLite is the default database, and timestamps are stored as timezone-aware UTC values.
- Calendar intervals use half-open semantics `[start, end)`.
- PPO never bypasses OR-Tools feasibility constraints.
- The application remains usable when PPO training has not been performed.
- Every persisted run records its scenario revision, configuration, random seed, strategy, and timestamps.
- Python code is typed; TypeScript strict mode is enabled; dependency versions are pinned.
- New domain behavior follows test-first red-green-refactor cycles.
- Measured experiment results must be distinguished from illustrative examples.

## Review Focus

1. **Daylight-saving transition or timezone offset change:** calendar expansion must preserve local shift intent and produce unambiguous UTC windows; Task 3 adds this test.
2. **Operation longer than every available window:** scheduling must return a structured infeasibility error instead of hanging; Task 4 adds this test.
3. **Scenario larger than the configured RL observation limits:** environment construction must reject it with a field-specific error; Task 6 adds this test.
4. **Saved PPO model with mismatched observation schema:** loading must fail clearly and hybrid mode must use its declared deterministic fallback; Task 7 adds this test.
5. **WebSocket disconnect during a long run:** the REST status endpoint must still expose terminal state and progress; Task 8 adds this test.

---

### Task 1: Backend foundation, health endpoint, and database session

**Files:**
- Create: `backend/pyproject.toml`
- Create: `backend/app/__init__.py`
- Create: `backend/app/main.py`
- Create: `backend/app/core/config.py`
- Create: `backend/app/core/errors.py`
- Create: `backend/app/db/base.py`
- Create: `backend/app/db/session.py`
- Create: `backend/tests/conftest.py`
- Create: `backend/tests/test_health.py`
- Create: `.gitignore`

**Interfaces:**
- Consumes: no application interfaces.
- Produces: `create_app(settings: Settings | None = None) -> FastAPI`, `Settings`, `get_session() -> Iterator[Session]`, and structured `AppError` responses.

- [ ] **Step 1: Write the failing health and error-shape tests**

```python
# backend/tests/test_health.py
from fastapi.testclient import TestClient

from app.main import create_app


def test_health_reports_ready_and_version():
    response = TestClient(create_app()).get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "version": "0.1.0"}


def test_unknown_route_uses_structured_error_shape():
    response = TestClient(create_app()).get("/api/v1/not-present")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["message"]
    assert "correlationId" in body["error"]
```

- [ ] **Step 2: Run the test and verify RED**

Run: `cd backend; python -m pytest tests/test_health.py -v`

Expected: collection fails because `app.main` does not exist.

- [ ] **Step 3: Add pinned backend dependencies and minimal application implementation**

```toml
# backend/pyproject.toml
[project]
name = "smart-manufacturing-optimizer"
version = "0.1.0"
requires-python = ">=3.12,<3.13"
dependencies = [
  "fastapi==0.116.1", "uvicorn[standard]==0.35.0",
  "pydantic==2.11.7", "pydantic-settings==2.10.1",
  "sqlalchemy==2.0.43", "alembic==1.16.5",
  "ortools==9.14.6206", "simpy==4.1.1", "gymnasium==1.2.0",
  "stable-baselines3==2.7.0", "torch==2.8.0",
  "numpy==2.2.6", "pandas==2.3.2", "python-multipart==0.0.20"
]

[project.optional-dependencies]
dev = ["pytest==8.4.1", "pytest-asyncio==1.1.0", "httpx==0.28.1", "ruff==0.12.11", "mypy==1.17.1"]

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]
```

```python
# backend/app/main.py
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings()
    app = FastAPI(title=resolved.app_name, version="0.1.0")

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ready", "version": app.version}

    @app.exception_handler(404)
    async def not_found(request: Request, _exc: Exception) -> JSONResponse:
        correlation_id = request.headers.get("x-correlation-id", "local")
        return JSONResponse(404, {"error": {"code": "not_found", "message": "Route not found", "correlationId": correlation_id}})

    return app


app = create_app()
```

Implement `Settings` with `app_name`, `database_url`, `timezone`, `model_dir`, and `artifact_dir`; implement SQLAlchemy `Base`, engine creation, and the `get_session` dependency. Configure SQLite with `check_same_thread=False`.

- [ ] **Step 4: Run backend foundation checks and verify GREEN**

Run: `cd backend; python -m pytest tests/test_health.py -v; python -m ruff check app tests`

Expected: two tests pass and Ruff reports no errors.

- [ ] **Step 5: Commit**

```powershell
git add .gitignore backend
git commit -m "build: scaffold FastAPI backend"
```

---

### Task 2: Domain schemas, persistence, sample factory, and CRUD API

**Files:**
- Create: `backend/app/domain/enums.py`
- Create: `backend/app/domain/schemas.py`
- Create: `backend/app/db/models.py`
- Create: `backend/app/db/repositories.py`
- Create: `backend/app/api/scenarios.py`
- Create: `backend/app/api/resources.py`
- Create: `backend/app/sample_data.py`
- Create: `backend/alembic.ini`
- Create: `backend/alembic/env.py`
- Create: `backend/alembic/versions/0001_initial.py`
- Create: `sample-data/demo-factory.json`
- Create: `backend/tests/test_scenarios_api.py`
- Modify: `backend/app/main.py`

**Interfaces:**
- Consumes: `get_session()` and `AppError` from Task 1.
- Produces: `ScenarioInput`, `ScenarioView`, `MachineInput`, `WorkerInput`, `JobInput`, `OperationInput`, `CalendarInput`, `ScenarioRepository.create/get/list/update/delete`, and REST CRUD routes.

- [ ] **Step 1: Write failing scenario round-trip and validation tests**

```python
# backend/tests/test_scenarios_api.py
def test_create_and_read_scenario(client, demo_scenario):
    created = client.post("/api/v1/scenarios", json=demo_scenario)
    assert created.status_code == 201
    scenario_id = created.json()["id"]
    loaded = client.get(f"/api/v1/scenarios/{scenario_id}")
    assert loaded.status_code == 200
    assert loaded.json()["jobs"][0]["operations"][0]["machineId"] == "M1"


def test_rejects_duplicate_operation_sequence(client, demo_scenario):
    demo_scenario["jobs"][0]["operations"][1]["sequence"] = 0
    response = client.post("/api/v1/scenarios", json=demo_scenario)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_operation_sequence"
    assert response.json()["error"]["field"] == "jobs.0.operations"
```

- [ ] **Step 2: Run scenario tests and verify RED**

Run: `cd backend; python -m pytest tests/test_scenarios_api.py -v`

Expected: tests fail because the scenario router and schemas do not exist.

- [ ] **Step 3: Implement typed schemas, normalized JSON persistence, migration, and routes**

```python
# backend/app/domain/schemas.py
class OperationInput(BaseModel):
    id: str
    sequence: int = Field(ge=0)
    machine_id: str
    duration_minutes: int = Field(gt=0)
    required_skill: str | None = None


class JobInput(BaseModel):
    id: str
    name: str
    priority: int = Field(default=1, ge=1, le=10)
    release_time: datetime
    deadline: datetime
    operations: list[OperationInput] = Field(min_length=1)

    @model_validator(mode="after")
    def ordered_operations(self) -> "JobInput":
        sequences = sorted(operation.sequence for operation in self.operations)
        if sequences != list(range(len(sequences))):
            raise ValueError("invalid_operation_sequence")
        if self.deadline <= self.release_time:
            raise ValueError("deadline_before_release")
        return self
```

Use SQLAlchemy tables for scenarios and run metadata, with each revision's complete validated scenario stored as JSON. Implement nested resource routes as views over scenario revisions so updates are atomic and reproducible. Seed `sample-data/demo-factory.json` with three machines, four workers, six jobs, shifts, lunch breaks, Sunday closure, a dated holiday, maintenance, energy rates, and the scripted disruption stream.

- [ ] **Step 4: Run migrations and domain tests**

Run: `cd backend; python -m alembic upgrade head; python -m pytest tests/test_scenarios_api.py -v`

Expected: migration succeeds; both scenario tests pass.

- [ ] **Step 5: Commit**

```powershell
git add backend sample-data
git commit -m "feat: add factory scenario domain and persistence"
```

---

### Task 3: Calendar normalization and timezone-safe availability

**Files:**
- Create: `backend/app/calendar/models.py`
- Create: `backend/app/calendar/service.py`
- Create: `backend/tests/calendar/test_service.py`

**Interfaces:**
- Consumes: `CalendarInput`, machine calendars, worker calendars, factory timezone, and scheduling horizon from Task 2.
- Produces: `TimeWindow(start: datetime, end: datetime)`, `CalendarService.availability(resource_id, start, end) -> list[TimeWindow]`, `merge_windows`, and `subtract_windows`.

- [ ] **Step 1: Write failing half-open, merge, holiday, and DST tests**

```python
# backend/tests/calendar/test_service.py
def test_touching_unavailable_windows_merge_without_losing_half_open_boundary():
    merged = merge_windows([window("12:00", "12:30"), window("12:30", "13:00")])
    assert merged == [window("12:00", "13:00")]


def test_holiday_removes_shift_and_maintenance_is_subtracted():
    service = CalendarService(factory_calendar_with_holiday_and_maintenance())
    assert service.availability("M1", dt("2026-12-25 00:00"), dt("2026-12-26 00:00")) == []
    assert service.availability("M1", dt("2026-12-26 08:00"), dt("2026-12-26 16:00")) == [
        window("2026-12-26 08:00", "2026-12-26 12:00"),
        window("2026-12-26 13:00", "2026-12-26 14:00"),
        window("2026-12-26 15:00", "2026-12-26 16:00"),
    ]


def test_dst_shift_preserves_local_wall_clock_and_distinct_utc_instants():
    service = CalendarService(new_york_spring_transition_calendar())
    windows = service.availability("M1", utc("2026-03-08T00:00Z"), utc("2026-03-09T00:00Z"))
    assert windows[0].start.astimezone(ZoneInfo("America/New_York")).hour == 8
    assert windows[0].start.utcoffset() == timedelta(hours=-4)
```

- [ ] **Step 2: Run calendar tests and verify RED**

Run: `cd backend; python -m pytest tests/calendar/test_service.py -v`

Expected: import fails because `app.calendar.service` does not exist.

- [ ] **Step 3: Implement interval algebra and recurring-calendar expansion**

```python
# backend/app/calendar/service.py
def merge_windows(windows: Sequence[TimeWindow]) -> list[TimeWindow]:
    merged: list[TimeWindow] = []
    for current in sorted(windows, key=lambda item: item.start):
        if current.end <= current.start:
            raise CalendarError("invalid_interval")
        if merged and current.start <= merged[-1].end:
            merged[-1] = TimeWindow(merged[-1].start, max(merged[-1].end, current.end))
        else:
            merged.append(current)
    return merged


def subtract_windows(available: Sequence[TimeWindow], blocked: Sequence[TimeWindow]) -> list[TimeWindow]:
    result = list(available)
    for block in merge_windows(blocked):
        result = [piece for source in result for piece in source.subtract(block)]
    return result
```

Expand recurring shifts in the configured IANA timezone with `zoneinfo.ZoneInfo`, resolve them to aware datetimes, then convert to UTC. Apply closures, breaks, maintenance, failures, and absences through the same subtraction API.

- [ ] **Step 4: Run calendar tests and the backend suite**

Run: `cd backend; python -m pytest tests/calendar/test_service.py -v; python -m pytest -q`

Expected: calendar tests pass and the complete backend suite is green.

- [ ] **Step 5: Commit**

```powershell
git add backend/app/calendar backend/tests/calendar
git commit -m "feat: add timezone-safe calendar availability"
```

---

### Task 4: Constraint-safe OR-Tools baseline and guided scheduler

**Files:**
- Create: `backend/app/scheduling/models.py`
- Create: `backend/app/scheduling/priorities.py`
- Create: `backend/app/scheduling/solver.py`
- Create: `backend/app/scheduling/validator.py`
- Create: `backend/tests/scheduling/test_solver.py`
- Create: `backend/tests/scheduling/test_validator.py`

**Interfaces:**
- Consumes: `ScenarioView` and `CalendarService` from Tasks 2-3.
- Produces: `PriorityStrategy`, `ScheduleRequest`, `ScheduledOperation`, `ScheduleResult`, `SchedulingError`, `solve_schedule(request) -> ScheduleResult`, and `validate_schedule(scenario, result) -> list[Violation]`.

- [ ] **Step 1: Write failing feasibility, precedence, and impossible-window tests**

```python
# backend/tests/scheduling/test_solver.py
def test_solver_respects_precedence_machine_capacity_lunch_and_maintenance(demo_scenario):
    result = solve_schedule(ScheduleRequest(scenario=demo_scenario, strategy=PriorityStrategy.EARLIEST_DUE_DATE))
    assert result.status in {"optimal", "feasible"}
    assert validate_schedule(demo_scenario, result) == []
    first, second = operations_for(result, "J1")
    assert first.end <= second.start
    assert no_machine_overlaps(result)
    assert no_blocked_calendar_overlap(demo_scenario, result)


def test_operation_longer_than_every_window_returns_actionable_infeasibility(demo_scenario):
    demo_scenario.jobs[0].operations[0].duration_minutes = 600
    with pytest.raises(SchedulingError) as error:
        solve_schedule(ScheduleRequest(scenario=demo_scenario, time_limit_seconds=2))
    assert error.value.code == "operation_exceeds_available_window"
    assert error.value.details["operationId"] == "J1-O1"
```

- [ ] **Step 2: Run solver tests and verify RED**

Run: `cd backend; python -m pytest tests/scheduling -v`

Expected: import fails because scheduling modules do not exist.

- [ ] **Step 3: Implement priority functions, CP-SAT model, extraction, and independent validation**

```python
# backend/app/scheduling/priorities.py
class PriorityStrategy(StrEnum):
    EARLIEST_DUE_DATE = "earliest_due_date"
    SHORTEST_PROCESSING_TIME = "shortest_processing_time"
    HIGHEST_PRIORITY = "highest_priority"
    MINIMUM_SLACK = "minimum_slack"
    CRITICAL_RATIO = "critical_ratio"


def priority_score(job: JobInput, strategy: PriorityStrategy, now: datetime) -> float:
    remaining = sum(operation.duration_minutes for operation in job.operations)
    slack = (job.deadline - now).total_seconds() / 60 - remaining
    return {
        PriorityStrategy.EARLIEST_DUE_DATE: job.deadline.timestamp(),
        PriorityStrategy.SHORTEST_PROCESSING_TIME: remaining,
        PriorityStrategy.HIGHEST_PRIORITY: -job.priority,
        PriorityStrategy.MINIMUM_SLACK: slack,
        PriorityStrategy.CRITICAL_RATIO: max((job.deadline - now).total_seconds() / 60, 0) / max(remaining, 1),
    }[strategy]
```

Build integer-minute variables relative to the horizon. Represent availability by optional intervals bound to one permitted window, require exactly one window per operation, add machine `AddNoOverlap`, add precedence, keep completed/in-progress operations fixed during rescheduling, minimize weighted makespan and tardiness plus stable priority guidance, and independently validate the extracted schedule before returning it.

- [ ] **Step 4: Run scheduler tests and full backend suite**

Run: `cd backend; python -m pytest tests/scheduling -v; python -m pytest -q`

Expected: every scheduling test and all earlier tests pass.

- [ ] **Step 5: Commit**

```powershell
git add backend/app/scheduling backend/tests/scheduling
git commit -m "feat: implement calendar-aware CP-SAT scheduling"
```

---

### Task 5: SimPy digital twin, disruption events, and KPI calculation

**Files:**
- Create: `backend/app/simulation/events.py`
- Create: `backend/app/simulation/models.py`
- Create: `backend/app/simulation/engine.py`
- Create: `backend/app/analytics/metrics.py`
- Create: `backend/tests/simulation/test_engine.py`
- Create: `backend/tests/analytics/test_metrics.py`

**Interfaces:**
- Consumes: `ScenarioView`, `ScheduleResult`, and scheduling reschedule callback.
- Produces: `EventType`, `SimulationEvent`, `SimulationSnapshot`, `SimulationResult`, `FactorySimulator.run/inject/pause/resume/stop`, and `calculate_metrics(...) -> Metrics`.

- [ ] **Step 1: Write failing deterministic-event and KPI tests**

```python
# backend/tests/simulation/test_engine.py
def test_failure_pauses_machine_and_emits_reschedule_request(demo_scenario, valid_schedule):
    simulator = FactorySimulator(demo_scenario, valid_schedule, seed=17)
    simulator.inject(SimulationEvent.machine_failed("M2", at_minute=40, duration_minutes=60))
    result = simulator.run()
    assert result.events_named("machine_failed")[0].resource_id == "M2"
    assert result.reschedule_requests[0].reason == "machine_failed"
    assert result.operation("J2-O2").actual_end >= result.operation("J2-O2").planned_end


def test_same_seed_produces_identical_event_trace(demo_scenario, valid_schedule):
    first = FactorySimulator(demo_scenario, valid_schedule, seed=29).run()
    second = FactorySimulator(demo_scenario, valid_schedule, seed=29).run()
    assert first.events == second.events
```

```python
# backend/tests/analytics/test_metrics.py
def test_metrics_report_tardiness_utilization_throughput_energy_and_reschedules(simulation_result):
    metrics = calculate_metrics(simulation_result)
    assert metrics.makespan_minutes > 0
    assert metrics.total_tardiness_minutes >= 0
    assert 0 <= metrics.machine_utilization["M1"] <= 1
    assert metrics.throughput_jobs > 0
    assert metrics.energy_kwh > 0
    assert metrics.rescheduling_count == len(simulation_result.reschedule_requests)
```

- [ ] **Step 2: Run simulation tests and verify RED**

Run: `cd backend; python -m pytest tests/simulation tests/analytics -v`

Expected: imports fail because simulation and analytics modules do not exist.

- [ ] **Step 3: Implement deterministic simulation and immutable metric results**

```python
# backend/app/simulation/engine.py
class FactorySimulator:
    def __init__(self, scenario: ScenarioView, schedule: ScheduleResult, seed: int):
        self.env = simpy.Environment()
        self.rng = np.random.default_rng(seed)
        self.state = SimulationState.from_schedule(scenario, schedule, seed)

    def inject(self, event: SimulationEvent) -> None:
        if event.at_minute < self.env.now:
            raise SimulationError("event_in_past")
        self.state.pending_events.append(event)

    def run(self, until: int | None = None) -> SimulationResult:
        self._register_processes()
        self.env.run(until=until)
        return self.state.to_result()
```

Model machine failure/recovery, worker absence/return, rush-order arrival, operation start/completion, job completion, and reschedule request as typed immutable events. Track busy and idle minutes by machine and energy from busy/idle rates. The control methods alter explicit simulator states and reject invalid transitions.

- [ ] **Step 4: Run simulation tests and complete backend suite**

Run: `cd backend; python -m pytest tests/simulation tests/analytics -v; python -m pytest -q`

Expected: all tests pass with deterministic traces.

- [ ] **Step 5: Commit**

```powershell
git add backend/app/simulation backend/app/analytics backend/tests/simulation backend/tests/analytics
git commit -m "feat: add digital twin and manufacturing metrics"
```

---

### Task 6: Gymnasium environment and hybrid decision loop

**Files:**
- Create: `backend/app/rl/config.py`
- Create: `backend/app/rl/observation.py`
- Create: `backend/app/rl/reward.py`
- Create: `backend/app/rl/environment.py`
- Create: `backend/app/rl/hybrid.py`
- Create: `backend/tests/rl/test_environment.py`
- Create: `backend/tests/rl/test_hybrid.py`

**Interfaces:**
- Consumes: scenario, simulator, metrics, `PriorityStrategy`, and `solve_schedule`.
- Produces: `RLConfig`, `ObservationEncoder`, `RewardCalculator`, `ManufacturingEnv`, `HybridDecision(strategy, should_reschedule)`, and `HybridScheduler.decide/apply`.

- [ ] **Step 1: Write failing Gymnasium contract, determinism, bounds, reward, and hybrid tests**

```python
# backend/tests/rl/test_environment.py
def test_environment_passes_checker_and_is_seed_deterministic(demo_scenario):
    env = ManufacturingEnv(demo_scenario, RLConfig(max_machines=5, max_jobs=10))
    check_env(env, skip_render_check=True)
    first, _ = env.reset(seed=41)
    second, _ = env.reset(seed=41)
    np.testing.assert_array_equal(first, second)
    assert env.observation_space.contains(first)


def test_environment_rejects_scenario_over_configured_limits(large_scenario):
    with pytest.raises(RLConfigurationError) as error:
        ManufacturingEnv(large_scenario, RLConfig(max_machines=3, max_jobs=6))
    assert error.value.code == "scenario_exceeds_rl_limits"
    assert error.value.field == "machines"


def test_reward_penalizes_lateness_idle_time_and_schedule_churn():
    calculator = RewardCalculator(RewardWeights())
    good = calculator.transition(completed_jobs=1, tardiness_delta=0, avoidable_idle=0, rescheduled=False)
    bad = calculator.transition(completed_jobs=0, tardiness_delta=30, avoidable_idle=20, rescheduled=True)
    assert good > bad
```

```python
# backend/tests/rl/test_hybrid.py
def test_hybrid_action_selects_priority_and_only_ortools_builds_schedule(demo_scenario):
    policy = FixedPolicy(action=np.array([3, 1]))
    result = HybridScheduler(policy).schedule(demo_scenario)
    assert result.decision.strategy == PriorityStrategy.MINIMUM_SLACK
    assert result.decision.should_reschedule is True
    assert validate_schedule(demo_scenario, result.schedule) == []
```

- [ ] **Step 2: Run RL environment tests and verify RED**

Run: `cd backend; python -m pytest tests/rl -v`

Expected: import fails because RL modules do not exist.

- [ ] **Step 3: Implement fixed observation encoding, MultiDiscrete actions, reward, and hybrid adapter**

```python
# backend/app/rl/environment.py
class ManufacturingEnv(gym.Env[np.ndarray, np.ndarray]):
    metadata = {"render_modes": []}

    def __init__(self, scenario: ScenarioView, config: RLConfig):
        validate_limits(scenario, config)
        self.action_space = spaces.MultiDiscrete([len(PriorityStrategy), 2])
        self.encoder = ObservationEncoder(config)
        self.observation_space = spaces.Box(0.0, 1.0, shape=(self.encoder.size,), dtype=np.float32)
        self.scenario = scenario
        self.config = config

    def reset(self, *, seed: int | None = None, options: dict | None = None):
        super().reset(seed=seed)
        self.simulator = build_episode(self.scenario, seed=int(self.np_random.integers(0, 2**31 - 1)))
        return self.encoder.encode(self.simulator.snapshot()), {}

    def step(self, action: np.ndarray):
        strategy = list(PriorityStrategy)[int(action[0])]
        should_reschedule = bool(action[1])
        transition = self.simulator.advance_decision_epoch(strategy, should_reschedule)
        return self.encoder.encode(transition.snapshot), transition.reward, transition.terminated, transition.truncated, transition.info
```

Normalize every feature to `[0, 1]`, pad missing machines/jobs, include documented feature indices, and verify observation length at runtime. The hybrid adapter maps the PPO action to a deterministic priority function and delegates every generated schedule to `solve_schedule`.

- [ ] **Step 4: Run RL tests and full backend suite**

Run: `cd backend; python -m pytest tests/rl -v; python -m pytest -q`

Expected: Gymnasium checker, reward, bounds, determinism, and hybrid feasibility tests pass.

- [ ] **Step 5: Commit**

```powershell
git add backend/app/rl backend/tests/rl
git commit -m "feat: add PPO environment and hybrid scheduler"
```

---

### Task 7: PPO training, artifact compatibility, evaluation, and fallback

**Files:**
- Create: `backend/app/rl/artifacts.py`
- Create: `backend/app/rl/training.py`
- Create: `backend/app/rl/evaluation.py`
- Create: `backend/tests/rl/test_artifacts.py`
- Create: `backend/tests/rl/test_training.py`
- Create: `scripts/train_smoke.py`

**Interfaces:**
- Consumes: `ManufacturingEnv`, `RLConfig`, and `HybridScheduler`.
- Produces: `ModelMetadata`, `ModelArtifactStore.save/load/list`, `TrainingConfig`, `TrainingService.train`, `EvaluationService.evaluate`, and `load_policy_or_fallback`.

- [ ] **Step 1: Write failing smoke-training, save/load, mismatch, and fallback tests**

```python
# backend/tests/rl/test_training.py
def test_short_ppo_training_saves_loadable_model(tmp_path, demo_scenario):
    service = TrainingService(ModelArtifactStore(tmp_path))
    run = service.train(demo_scenario, TrainingConfig(total_timesteps=64, n_steps=32, batch_size=16, seed=7))
    assert run.status == "completed"
    policy, metadata = service.artifacts.load(run.model_id)
    assert metadata.seed == 7
    assert policy.predict(run.initial_observation, deterministic=True)[0].shape == (2,)
```

```python
# backend/tests/rl/test_artifacts.py
def test_incompatible_observation_schema_uses_declared_fallback(tmp_path, trained_artifact):
    store = ModelArtifactStore(tmp_path, observation_schema_version="2")
    policy, mode = load_policy_or_fallback(store, trained_artifact.model_id)
    assert isinstance(policy, DeterministicPriorityPolicy)
    assert mode == "fallback_incompatible_model"
```

- [ ] **Step 2: Run artifact and training tests and verify RED**

Run: `cd backend; python -m pytest tests/rl/test_artifacts.py tests/rl/test_training.py -v`

Expected: imports fail because training and artifact services do not exist.

- [ ] **Step 3: Implement PPO service, callbacks, metadata validation, and fallback**

```python
# backend/app/rl/training.py
class TrainingService:
    def train(self, scenario: ScenarioView, config: TrainingConfig, on_progress: ProgressCallback | None = None) -> TrainingRun:
        set_random_seed(config.seed)
        env = DummyVecEnv([lambda: ManufacturingEnv(scenario, config.rl_config)])
        model = PPO(
            "MlpPolicy", env, seed=config.seed, verbose=0,
            n_steps=config.n_steps, batch_size=config.batch_size,
            learning_rate=config.learning_rate,
        )
        callback = MetricsCallback(on_progress)
        model.learn(total_timesteps=config.total_timesteps, callback=callback)
        return self.artifacts.save(model, config, callback.metrics)
```

Write the model zip and metadata JSON atomically. Metadata includes observation/action schema versions, dimensions, limits, reward coefficients, seed, library versions, training scenario revision, and metrics. `load_policy_or_fallback` catches missing, corrupt, or incompatible artifacts and returns `DeterministicPriorityPolicy(HIGHEST_PRIORITY)` with an explicit mode; it never silently labels fallback as PPO.

- [ ] **Step 4: Run smoke training and complete backend tests**

Run: `cd backend; python -m pytest tests/rl/test_artifacts.py tests/rl/test_training.py -v; python scripts/train_smoke.py --timesteps 128 --seed 7; python -m pytest -q`

Expected: a compatible model artifact is written, smoke inference succeeds, and the backend suite is green.

- [ ] **Step 5: Commit**

```powershell
git add backend/app/rl backend/tests/rl scripts/train_smoke.py
git commit -m "feat: add reproducible PPO training and model artifacts"
```

---

### Task 8: Scheduling, simulation, RL, comparison, export, and WebSocket APIs

**Files:**
- Create: `backend/app/api/schedules.py`
- Create: `backend/app/api/simulations.py`
- Create: `backend/app/api/rl.py`
- Create: `backend/app/api/experiments.py`
- Create: `backend/app/api/exports.py`
- Create: `backend/app/core/run_manager.py`
- Create: `backend/app/db/run_models.py`
- Create: `backend/alembic/versions/0002_runs.py`
- Create: `backend/tests/api/test_workflows.py`
- Create: `backend/tests/api/test_websockets.py`
- Modify: `backend/app/main.py`

**Interfaces:**
- Consumes: scheduler, simulator, training, evaluation, analytics, repositories, and artifact store.
- Produces: all REST and WebSocket routes listed in the specification plus `RunManager.start/get/publish/fail/complete`.

- [ ] **Step 1: Write failing end-to-end API and disconnect-resilience tests**

```python
# backend/tests/api/test_workflows.py
def test_baseline_hybrid_and_comparison_workflow(client, seeded_scenario, smoke_model):
    baseline = client.post("/api/v1/schedules/baseline", json={"scenarioId": seeded_scenario}).json()
    hybrid = client.post("/api/v1/schedules/hybrid", json={"scenarioId": seeded_scenario, "modelId": smoke_model}).json()
    comparison = client.post("/api/v1/experiments/compare", json={
        "scenarioId": seeded_scenario, "baselineScheduleId": baseline["id"],
        "hybridScheduleId": hybrid["id"], "seed": 11,
    })
    assert comparison.status_code == 202
    terminal = wait_for_terminal(client, comparison.json()["runId"])
    assert set(terminal["metrics"]) == {"baseline", "hybrid"}
```

```python
# backend/tests/api/test_websockets.py
def test_disconnected_socket_does_not_lose_run_status(client, seeded_scenario):
    started = client.post("/api/v1/rl/train", json={"scenarioId": seeded_scenario, "totalTimesteps": 64}).json()
    with client.websocket_connect(f"/ws/training/{started['runId']}") as socket:
        assert socket.receive_json()["status"] in {"queued", "running"}
    terminal = wait_for_terminal(client, started["runId"])
    assert terminal["status"] in {"completed", "failed"}
    assert terminal["progress"] >= 0
```

- [ ] **Step 2: Run API workflow tests and verify RED**

Run: `cd backend; python -m pytest tests/api -v`

Expected: routes return 404 because workflow APIs do not exist.

- [ ] **Step 3: Implement route groups, persisted run manager, event broker, and exports**

```python
# backend/app/core/run_manager.py
class RunManager:
    def start(self, kind: RunKind, metadata: dict[str, Any], worker: Callable[[RunContext], Any]) -> RunView:
        run = self.repository.create(kind=kind, status=RunStatus.QUEUED, metadata=metadata)
        self.executor.submit(self._execute, run.id, worker)
        return RunView.from_record(run)

    def publish(self, run_id: str, progress: float, payload: dict[str, Any]) -> None:
        self.repository.update_progress(run_id, progress, payload)
        self.broker.publish(run_id, payload)
```

Return `202 Accepted` plus `runId` and `statusUrl` for long work. Persist status before publishing events so reconnecting and polling clients see the same state. CSV exports use stable column order; JSON exports include strategy, seed, configuration, and scenario revision. Mount all routers in `create_app`.

Implement these exact public routes: `GET /api/v1/health`; CRUD under `/api/v1/scenarios`, `/api/v1/jobs`, `/api/v1/machines`, `/api/v1/workers`, and `/api/v1/calendars`; `POST /api/v1/schedules/baseline`; `POST /api/v1/schedules/hybrid`; `GET /api/v1/schedules/{id}`; create/control/status routes under `/api/v1/simulations` plus `POST /api/v1/simulations/{id}/events`; `POST /api/v1/rl/train`; `GET /api/v1/rl/training-runs/{id}`; `GET /api/v1/rl/models`; `POST /api/v1/rl/evaluate`; `POST /api/v1/experiments/compare`; `GET /api/v1/experiments/{id}`; `GET /api/v1/exports/{resource}/{id}`; `WS /ws/simulations/{id}`; and `WS /ws/training/{id}`.

- [ ] **Step 4: Run API tests, migration, and full backend verification**

Run: `cd backend; python -m alembic upgrade head; python -m pytest tests/api -v; python -m pytest -q; python -m mypy app`

Expected: workflow and disconnect tests pass, all backend tests pass, and mypy reports no errors.

- [ ] **Step 5: Commit**

```powershell
git add backend
git commit -m "feat: expose optimizer workflows and live progress APIs"
```

---

### Task 9: Frontend foundation, typed API client, navigation, and scenario editor

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/tsconfig.json`
- Create: `frontend/vite.config.ts`
- Create: `frontend/vitest.config.ts`
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/app/App.tsx`
- Create: `frontend/src/app/router.tsx`
- Create: `frontend/src/styles.css`
- Create: `frontend/src/api/client.ts`
- Create: `frontend/src/api/types.ts`
- Create: `frontend/src/components/AppShell.tsx`
- Create: `frontend/src/pages/DashboardPage.tsx`
- Create: `frontend/src/pages/JobsPage.tsx`
- Create: `frontend/src/pages/ResourcesPage.tsx`
- Create: `frontend/src/test/setup.ts`
- Create: `frontend/src/pages/JobsPage.test.tsx`

**Interfaces:**
- Consumes: OpenAPI JSON and scenario/resource endpoints from Tasks 2 and 8.
- Produces: strict TypeScript API types, `apiClient`, route shell, dashboard, job editor, and machine/worker/calendar editor.

- [ ] **Step 1: Write failing job-page workflow test**

```tsx
// frontend/src/pages/JobsPage.test.tsx
it("loads the demo scenario and adds an operation with field validation", async () => {
  renderWithApp(<JobsPage />);
  await userEvent.click(await screen.findByRole("button", { name: /load demo factory/i }));
  expect(await screen.findByText("Demo Factory")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /add operation/i }));
  await userEvent.clear(screen.getByLabelText(/duration minutes/i));
  await userEvent.type(screen.getByLabelText(/duration minutes/i), "0");
  await userEvent.click(screen.getByRole("button", { name: /save job/i }));
  expect(await screen.findByText(/duration must be greater than zero/i)).toBeInTheDocument();
});
```

- [ ] **Step 2: Run frontend test and verify RED**

Run: `cd frontend; npm install; npm test -- --run src/pages/JobsPage.test.tsx`

Expected: test fails because the frontend and `JobsPage` do not exist.

- [ ] **Step 3: Implement the strict Vite app, industrial shell, client, and resource forms**

```ts
// frontend/src/api/client.ts
export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const payload = (await response.json()) as ApiErrorResponse;
    throw new ApiError(payload.error.code, payload.error.message, payload.error.field);
  }
  return response.json() as Promise<T>;
}
```

Configure Tailwind, React Router, TanStack Query, Testing Library, and MSW. Use accessible labels and native controls. The shell exposes Dashboard, Jobs, Machines & Calendar, Scheduling, Digital Twin, RL Training, Analytics, and Experiment History. Generate or manually mirror exact OpenAPI property names in `api/types.ts` and fail CI if `tsc` finds drift.

- [ ] **Step 4: Run frontend unit and type checks**

Run: `cd frontend; npm test -- --run; npm run typecheck; npm run build`

Expected: unit test passes, TypeScript reports no errors, and Vite builds successfully.

- [ ] **Step 5: Commit**

```powershell
git add frontend
git commit -m "feat: add frontend shell and factory editors"
```

---

### Task 10: Schedule Gantt, digital twin controls, and live status

**Files:**
- Create: `frontend/src/features/scheduling/ScheduleGantt.tsx`
- Create: `frontend/src/features/scheduling/ScheduleControls.tsx`
- Create: `frontend/src/features/live/useRunProgress.ts`
- Create: `frontend/src/pages/SchedulingPage.tsx`
- Create: `frontend/src/pages/SimulationPage.tsx`
- Create: `frontend/src/pages/SchedulingPage.test.tsx`
- Create: `frontend/src/pages/SimulationPage.test.tsx`
- Modify: `frontend/src/app/router.tsx`

**Interfaces:**
- Consumes: schedule, simulation, run-status, event-injection, and WebSocket APIs.
- Produces: accessible machine-oriented SVG Gantt, baseline/hybrid controls, WebSocket-with-polling hook, simulation controls, and event log.

- [ ] **Step 1: Write failing schedule and reconnect tests**

```tsx
// frontend/src/pages/SchedulingPage.test.tsx
it("generates a baseline and renders operations grouped by machine", async () => {
  renderWithApp(<SchedulingPage />);
  await userEvent.click(screen.getByRole("button", { name: /generate baseline/i }));
  expect(await screen.findByRole("img", { name: /schedule gantt/i })).toBeInTheDocument();
  expect(screen.getByText("M1")).toBeInTheDocument();
  expect(screen.getByText("J1-O1")).toBeInTheDocument();
});


it("falls back to polling when progress websocket closes", async () => {
  server.use(closingTrainingSocket(), http.get("*/training-runs/run-1", () => HttpResponse.json(completedRun)));
  renderHook(() => useRunProgress("training", "run-1"), { wrapper });
  await waitFor(() => expect(screenStatus()).toBe("completed"));
});
```

- [ ] **Step 2: Run page tests and verify RED**

Run: `cd frontend; npm test -- --run src/pages/SchedulingPage.test.tsx src/pages/SimulationPage.test.tsx`

Expected: imports fail because schedule and simulation components do not exist.

- [ ] **Step 3: Implement Gantt rendering, controls, progress fallback, and disruption injection**

```tsx
// frontend/src/features/live/useRunProgress.ts
export function useRunProgress(kind: RunKind, runId: string | undefined) {
  const query = useQuery({
    queryKey: [kind, runId],
    queryFn: () => getRun(kind, runId!),
    enabled: Boolean(runId),
    refetchInterval: (state) => isTerminal(state.state.data?.status) ? false : 2000,
  });
  useEffect(() => {
    if (!runId) return;
    const socket = new WebSocket(wsUrl(kind, runId));
    socket.onmessage = (event) => queryClient.setQueryData([kind, runId], JSON.parse(event.data));
    return () => socket.close();
  }, [kind, runId]);
  return query;
}
```

Render Gantt bars as SVG elements with text alternatives, UTC-backed/local-time labels, zoom, legend, machine rows, maintenance overlays, and disruption markers. Implement start/pause/resume/stop/reset, speed control, failure/absence/rush-order forms, factory clock, queue state, and live event log.

- [ ] **Step 4: Run frontend tests, typecheck, and build**

Run: `cd frontend; npm test -- --run; npm run typecheck; npm run build`

Expected: all frontend tests and the production build pass.

- [ ] **Step 5: Commit**

```powershell
git add frontend
git commit -m "feat: visualize schedules and control the digital twin"
```

---

### Task 11: PPO training UI, analytics, experiment history, and exports

**Files:**
- Create: `frontend/src/pages/TrainingPage.tsx`
- Create: `frontend/src/pages/AnalyticsPage.tsx`
- Create: `frontend/src/pages/ExperimentsPage.tsx`
- Create: `frontend/src/features/training/RewardChart.tsx`
- Create: `frontend/src/features/analytics/MetricComparison.tsx`
- Create: `frontend/src/pages/TrainingPage.test.tsx`
- Create: `frontend/src/pages/AnalyticsPage.test.tsx`
- Modify: `frontend/src/app/router.tsx`

**Interfaces:**
- Consumes: training, model, evaluation, comparison, history, progress, and export endpoints.
- Produces: training form and progress curve, compatible-model selector, baseline/hybrid metric comparison, truthful result messaging, rerun/history actions, and download actions.

- [ ] **Step 1: Write failing training-progress and truthful-comparison tests**

```tsx
// frontend/src/pages/TrainingPage.test.tsx
it("starts PPO training and displays streamed reward progress", async () => {
  renderWithApp(<TrainingPage />);
  await userEvent.clear(screen.getByLabelText(/total timesteps/i));
  await userEvent.type(screen.getByLabelText(/total timesteps/i), "128");
  await userEvent.click(screen.getByRole("button", { name: /start training/i }));
  expect(await screen.findByText(/episode reward/i)).toBeInTheDocument();
  expect(await screen.findByText(/completed/i)).toBeInTheDocument();
});
```

```tsx
// frontend/src/pages/AnalyticsPage.test.tsx
it("does not claim hybrid is better when baseline makespan is lower", async () => {
  server.use(http.get("*/experiments/e-1", () => HttpResponse.json(baselineWinsFixture)));
  renderWithApp(<AnalyticsPage experimentId="e-1" />);
  expect(await screen.findByText(/baseline achieved the lower makespan/i)).toBeInTheDocument();
  expect(screen.queryByText(/hybrid outperformed/i)).not.toBeInTheDocument();
});
```

- [ ] **Step 2: Run training and analytics tests and verify RED**

Run: `cd frontend; npm test -- --run src/pages/TrainingPage.test.tsx src/pages/AnalyticsPage.test.tsx`

Expected: imports fail because training and analytics pages do not exist.

- [ ] **Step 3: Implement training configuration, charts, comparisons, history, and export actions**

```tsx
// frontend/src/features/analytics/MetricComparison.tsx
export function resultSummary(result: ComparisonResult): string {
  const baseline = result.metrics.baseline;
  const hybrid = result.metrics.hybrid;
  if (hybrid.makespanMinutes < baseline.makespanMinutes) return "Hybrid achieved the lower makespan in this recorded run.";
  if (baseline.makespanMinutes < hybrid.makespanMinutes) return "Baseline achieved the lower makespan in this recorded run.";
  return "Both strategies produced the same makespan in this recorded run.";
}
```

Use Recharts for rewards and metrics. Show seed, scenario revision, model/fallback mode, reward weights, solver time, and training parameters. Implement JSON/CSV downloads from backend URLs, model compatibility badges, and reproducible rerun buttons.

- [ ] **Step 4: Run all frontend verification commands**

Run: `cd frontend; npm test -- --run; npm run typecheck; npm run build`

Expected: all frontend tests pass and the production bundle builds.

- [ ] **Step 5: Commit**

```powershell
git add frontend
git commit -m "feat: add PPO training and comparison analytics UI"
```

---

### Task 12: End-to-end acceptance, launchers, Docker, and project documentation

**Files:**
- Create: `frontend/playwright.config.ts`
- Create: `frontend/e2e/demo-workflow.spec.ts`
- Create: `backend/Dockerfile`
- Create: `frontend/Dockerfile`
- Create: `docker-compose.yml`
- Create: `.env.example`
- Create: `scripts/dev.ps1`
- Create: `scripts/dev.sh`
- Create: `scripts/compare.py`
- Create: `README.md`
- Create: `docs/architecture.md`
- Create: `docs/demo-script.md`
- Modify: `frontend/package.json`

**Interfaces:**
- Consumes: the complete backend and frontend.
- Produces: one-command native launchers, optional two-container Compose launch, browser acceptance coverage, reproducible comparison CLI, architecture documentation, and demonstration instructions.

- [ ] **Step 1: Write the failing Playwright acceptance test**

```ts
// frontend/e2e/demo-workflow.spec.ts
test("demo factory completes baseline, disruption, hybrid, and comparison flow", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /load demo factory/i }).click();
  await page.getByRole("link", { name: /scheduling/i }).click();
  await page.getByRole("button", { name: /generate baseline/i }).click();
  await expect(page.getByRole("img", { name: /schedule gantt/i })).toBeVisible();
  await page.getByRole("link", { name: /digital twin/i }).click();
  await page.getByRole("button", { name: /start simulation/i }).click();
  await page.getByRole("button", { name: /inject machine failure/i }).click();
  await page.getByRole("link", { name: /scheduling/i }).click();
  await page.getByRole("button", { name: /generate hybrid/i }).click();
  await page.getByRole("link", { name: /analytics/i }).click();
  await expect(page.getByText(/baseline.*hybrid/i)).toBeVisible();
});
```

- [ ] **Step 2: Run acceptance test and verify RED**

Run: `cd frontend; npx playwright install chromium; npm run test:e2e`

Expected: test fails until launch scripts, sample loading, and final navigation integration exist.

- [ ] **Step 3: Implement launchers, Compose, comparison CLI, and documentation**

```powershell
# scripts/dev.ps1
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Start-Process -FilePath python -ArgumentList '-m','uvicorn','app.main:app','--reload','--port','8000' -WorkingDirectory "$repoRoot\backend" -WindowStyle Hidden
Start-Process -FilePath npm -ArgumentList 'run','dev','--','--host','127.0.0.1' -WorkingDirectory "$repoRoot\frontend" -WindowStyle Hidden
Write-Host 'Frontend: http://127.0.0.1:5173  API docs: http://127.0.0.1:8000/docs'
```

Docker Compose contains only `backend` and `frontend`; mount a named SQLite/artifact volume and add health checks. `scripts/compare.py` accepts `--scenario`, `--model`, and `--seed`, then prints and saves both metric sets. README commands cover native setup, migration, sample import, tests, smoke/long PPO training, comparison, exports, Docker, architecture, limitations, and a five-minute demo. Document that actual PPO results vary and include no invented benchmark values.

- [ ] **Step 4: Run full fresh verification**

Run:

```powershell
cd backend
python -m alembic upgrade head
python -m pytest -q
python -m ruff check app tests
python -m mypy app
cd ..\frontend
npm ci
npm test -- --run
npm run typecheck
npm run build
npm run test:e2e
cd ..
docker compose config
python scripts/compare.py --scenario sample-data/demo-factory.json --seed 11
```

Expected: migrations succeed; backend, frontend, and browser tests report zero failures; lint/type/build commands exit 0; Compose validates; comparison produces baseline and hybrid metric files labeled with seed and strategy.

- [ ] **Step 5: Commit**

```powershell
git add .
git commit -m "docs: complete runnable optimizer delivery"
```

---

## Final Review Checklist

- [ ] Map every section of the design specification to Tasks 1-12 and record any deviation in `README.md`.
- [ ] Confirm every public API route from the specification appears in OpenAPI.
- [ ] Confirm baseline, fallback, and PPO-guided runs are labeled distinctly in the database, API, UI, and exports.
- [ ] Run the complete verification block from Task 12 with fresh output.
- [ ] Inspect `git status --short` and ensure only intentional files remain.
