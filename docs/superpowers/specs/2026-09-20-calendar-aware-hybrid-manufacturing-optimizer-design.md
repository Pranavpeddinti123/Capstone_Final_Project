# Calendar-Aware Hybrid Manufacturing Optimizer Design

## 1. Purpose

Build a portfolio-ready manufacturing scheduling application that demonstrates a genuine hybrid of mathematical optimization and reinforcement learning. The system must run locally, include useful example data, and let a user create a calendar-aware schedule, simulate factory disruptions, train or load a PPO policy, and compare an OR-Tools baseline with PPO-guided OR-Tools under the same conditions.

The project is intended for an academic demonstration and technical interviews. It must favor reproducibility, clear behavior, and explainability over production-scale distributed infrastructure.

## 2. Scope

### Included

- React and TypeScript browser interface.
- FastAPI Python backend with generated OpenAPI documentation.
- SQLite persistence through SQLAlchemy.
- Google OR-Tools CP-SAT scheduling.
- SimPy discrete-event manufacturing simulation.
- A custom Gymnasium environment and Stable-Baselines3 PPO agent.
- PPO-guided priority selection and rescheduling decisions.
- WebSocket delivery of simulation and training progress.
- Schedule Gantt visualization and KPI analytics.
- Reproducible OR-Tools-versus-hybrid experiments.
- Example factory data, automated tests, local launch scripts, and lightweight Docker Compose support.

### Excluded

- Spring Boot, Kafka, Redis, PostgreSQL, Kubernetes, AWS, and live cloud deployment.
- Multi-tenant operation, billing, enterprise SSO, or production identity management.
- Safety-critical control of physical machinery.
- A predictive-maintenance model trained on real sensor data.
- Guaranteed optimization of industrial-scale instances.

## 3. Success Criteria

The delivered application is accepted when a new user can:

1. Start the backend and frontend by following the README or using the supplied launcher.
2. Load a sample factory containing jobs, machines, workers, shifts, breaks, a holiday, and maintenance.
3. Generate a valid OR-Tools baseline schedule.
4. Confirm visually and through automated validation that scheduled operations do not violate precedence, resource capacity, or calendar constraints.
5. Run the digital twin and inject a machine failure, worker absence, or rush order.
6. Train a small PPO model locally, save it, load it, and use it for hybrid decisions.
7. Run baseline and hybrid experiments with the same scenario and random seed.
8. Compare makespan, total tardiness, machine utilization, throughput, energy estimate, and rescheduling count.
9. Export a schedule or experiment result as JSON or CSV.
10. Run the automated test suites successfully.

## 4. Architecture

The system uses a modular monolith for the backend rather than distributed microservices. This keeps setup practical while preserving boundaries between scheduling, simulation, reinforcement learning, persistence, and transport.

```text
React browser application
        |
   REST + WebSocket
        |
FastAPI application
  |       |       |       |
CRUD   OR-Tools  SimPy   PPO/Gymnasium
  |       |       |       |
  +-------+-------+-------+
              |
            SQLite
```

The frontend is a separate Vite React application. The backend exposes versioned REST endpoints under `/api/v1`, WebSocket streams for long-running activity, and OpenAPI documentation at `/docs`.

## 5. Backend Components

### 5.1 Domain and Persistence

SQLAlchemy models and Pydantic schemas represent factories, machines, workers, calendars, jobs, ordered operations, schedule runs, scheduled operations, simulation runs, events, RL training runs, and comparison experiments.

Database migrations are managed with Alembic. SQLite is the default database. Timestamps are stored as timezone-aware UTC values and presented in the factory's selected timezone.

### 5.2 Calendar Service

The calendar service converts working shifts and unavailable intervals into normalized machine and worker availability windows. Unavailable intervals include:

- recurring breaks;
- weekly non-working days;
- dated holidays;
- machine maintenance;
- machine failures;
- worker absences.

Intervals use half-open semantics `[start, end)`. Overlapping unavailable intervals are merged. Zero-length intervals and end-before-start intervals are rejected. A factory horizon bounds all schedule calculations.

### 5.3 OR-Tools Scheduler

The CP-SAT scheduler creates one interval variable per operation and enforces:

- job-operation precedence;
- non-overlap on each machine;
- release times and deadlines;
- machine and worker calendar availability;
- one eligible worker when an operation requires a skill;
- fixed completed operations during rescheduling;
- preservation of operations already in progress.

The baseline objective minimizes a weighted combination of makespan and tardiness. The hybrid scheduler adds PPO-selected priority guidance to the same constraint-safe model. Solver time limits are configurable and default to a value suitable for a laptop demonstration. An infeasible result includes actionable diagnostic details.

### 5.4 Digital Twin

The SimPy simulator executes a selected schedule with a configurable simulation speed. It records operation starts and completions, job completions, queue lengths, machine busy/idle time, failures, recoveries, worker absences, rush orders, and rescheduling events.

The simulator supports deterministic seeding. Manual event injection is allowed while a simulation is running. A simulation can be started, paused, resumed, stopped, and reset. State snapshots are emitted through WebSocket messages and persisted at meaningful events rather than every simulated minute.

### 5.5 Reinforcement Learning Environment

`ManufacturingEnv` implements the Gymnasium API and uses the same scenario definitions and simulation rules as the application.

The observation is a normalized fixed-length vector containing:

- current time relative to the horizon;
- aggregate and per-machine utilization and availability;
- queue size and remaining workload per machine;
- counts of released, running, completed, and late jobs;
- minimum and mean due-date slack;
- time until the next maintenance window;
- available worker ratios by required skill;
- active failure, absence, and rush-order indicators;
- elapsed time and number of decisions since the last reschedule.

Scenario dimensions are bounded by configuration. Smaller factories are padded; instances exceeding configured limits are rejected with a clear validation error.

The action space is `MultiDiscrete`:

1. Select one priority strategy: earliest due date, shortest processing time, highest declared priority, minimum slack, or critical ratio.
2. Select whether to keep the current schedule or request OR-Tools rescheduling.

At each decision epoch, the selected priority strategy produces deterministic priority scores. When rescheduling is selected, OR-Tools rebuilds the remaining feasible schedule using those scores as objective guidance. PPO never bypasses feasibility constraints.

The reward combines:

- positive reward for completed operations and jobs;
- positive reward for throughput;
- penalties for tardiness and missed deadlines;
- penalties for machine idle time when work is available;
- a small penalty for every reschedule to discourage schedule churn;
- an episode-end penalty for makespan and unfinished work.

All reward coefficients are explicit configuration values and are recorded with training runs.

### 5.6 PPO Training and Inference

Stable-Baselines3 PPO trains on vectorized instances of `ManufacturingEnv`. Training supports a random seed, total timesteps, learning rate, batch size, and scenario selection. Training runs report episode reward, mean tardiness, mean makespan, and progress through WebSocket events.

Completed models are saved with metadata that includes observation schema version, action schema version, scenario limits, reward coefficients, library versions, and seed. Loading rejects incompatible models.

Inference is deterministic by default. If no compatible model is available, hybrid execution uses the highest-priority deterministic rule with OR-Tools and clearly identifies the run as fallback mode. The baseline scheduler remains available independently of PPO.

### 5.7 Analytics

Metrics are calculated from immutable schedule and simulation results:

- makespan;
- total and mean tardiness;
- on-time completion rate;
- machine utilization;
- throughput;
- estimated energy consumption based on configured busy and idle rates;
- rescheduling count;
- solver runtime.

A comparison experiment clones one scenario and disruption stream, applies the same random seed, runs the baseline and hybrid strategies separately, and stores both metric sets. The UI must not describe hybrid performance as superior unless the recorded metrics support that claim.

## 6. Frontend

The frontend uses React, TypeScript, Vite, Tailwind CSS, TanStack Query, React Router, Recharts, and a React-compatible Gantt implementation that permits redistribution with the project.

Pages:

- **Dashboard:** primary KPIs, machine status, active work, schedule health, and recent events.
- **Jobs:** CRUD forms, operation sequencing, validation, and JSON import.
- **Machines and Calendar:** machines, workers, skills, shifts, breaks, holidays, maintenance, and availability.
- **Scheduling:** baseline or hybrid generation, run status, validation summary, and machine-oriented Gantt chart.
- **Digital Twin:** simulation controls, speed, event injection, factory clock, queues, and live event log.
- **RL Training:** training configuration, progress, reward curve, run history, model selection, and evaluation.
- **Analytics:** metric cards, comparison charts, detailed tables, and export actions.
- **Experiment History:** stored run metadata and reproducible rerun actions.

The interface follows an industrial control-room visual language but prioritizes readability on a typical laptop. Empty, loading, error, and unavailable-model states are designed explicitly. A sample scenario is selectable from the first-run experience.

## 7. API Surface

The exact payload schemas live in OpenAPI, but the public route groups are fixed:

- `/api/v1/health`
- `/api/v1/scenarios`
- `/api/v1/jobs`
- `/api/v1/machines`
- `/api/v1/workers`
- `/api/v1/calendars`
- `/api/v1/schedules/baseline`
- `/api/v1/schedules/hybrid`
- `/api/v1/schedules/{id}`
- `/api/v1/simulations`
- `/api/v1/simulations/{id}/events`
- `/api/v1/rl/train`
- `/api/v1/rl/training-runs/{id}`
- `/api/v1/rl/models`
- `/api/v1/rl/evaluate`
- `/api/v1/experiments/compare`
- `/api/v1/experiments/{id}`
- `/api/v1/exports/{resource}/{id}`
- `/ws/simulations/{id}`
- `/ws/training/{id}`

Long-running requests return a run identifier and status URL. The frontend receives progress through WebSocket and falls back to polling if the socket disconnects.

## 8. Validation and Error Handling

The API returns structured errors with a stable code, human-readable message, field path when applicable, and optional details. Validation covers:

- missing machines referenced by operations;
- invalid or overlapping input intervals;
- operation sequences with gaps or duplicates;
- deadlines earlier than release times;
- operations longer than all available windows;
- missing eligible workers;
- schedule horizon overflow;
- invalid RL configuration;
- incompatible or corrupt model artifacts;
- infeasible solver results;
- invalid simulation state transitions.

Unexpected errors are logged with a correlation identifier and returned without internal stack traces. Training, simulation, and scheduling failures leave persisted runs in a failed state with a useful explanation.

## 9. Reproducibility

Every schedule, simulation, training run, and comparison experiment stores its scenario revision, configuration, random seed, software strategy, and timestamps. The sample experiment uses fixed seeds. PPO training is stochastic, so documentation describes expected variability and reports aggregate results instead of promising that RL always wins.

## 10. Testing Strategy

### Backend unit tests

- interval normalization and calendar availability;
- CP-SAT constraint construction and schedule validation;
- reward calculation and observation encoding;
- KPI and energy-estimate calculations;
- schema validation and model compatibility checks.

### Backend integration tests

- sample scenario creation;
- baseline and hybrid schedule generation;
- disruption-driven simulation and rescheduling;
- training lifecycle with a short smoke-training configuration;
- model save/load and deterministic inference;
- REST and WebSocket behavior;
- CSV and JSON export.

### Frontend tests

- forms and validation;
- loading, empty, and error states;
- baseline and hybrid schedule flows;
- event injection;
- training progress display;
- analytics comparison rendering.

### End-to-end acceptance test

A browser workflow loads the sample factory, generates a baseline schedule, starts a simulation, injects a failure, generates a hybrid schedule using a smoke-trained model, and opens the comparison report.

## 11. Repository Layout

```text
backend/
  app/
    api/
    core/
    db/
    domain/
    scheduling/
    simulation/
    rl/
    analytics/
  tests/
frontend/
  src/
    api/
    components/
    features/
    pages/
    types/
  tests/
scripts/
sample-data/
docs/
docker-compose.yml
README.md
```

## 12. Operational Delivery

Local development supports Windows PowerShell and standard Unix shells. Dependency versions are pinned. The repository includes environment examples that contain no secrets, database initialization, sample-data loading, backend and frontend launch commands, test commands, PPO smoke-training and longer-training commands, and comparison experiment commands.

Docker Compose is limited to the frontend and backend application containers with a persisted SQLite volume. Docker is optional; native local execution is fully documented.

## 13. Demonstration Scenario

The supplied scenario contains at least three machines, multiple workers and skills, six jobs with ordered operations, two daily shifts, a lunch break, a weekly non-working day, one dated holiday, and one maintenance interval. Its scripted disruption stream contains a machine failure, a worker absence, and a rush order.

The demonstration must be small enough to schedule and simulate promptly on a typical student laptop while still producing meaningful baseline-versus-hybrid differences.

## 14. Quality Constraints

- Python code is typed and formatted consistently.
- TypeScript runs with strict mode enabled.
- New domain behavior is developed test-first.
- Logs are structured and do not contain secrets.
- Stored and exported records identify whether PPO, deterministic fallback, or baseline logic made each scheduling decision.
- The README distinguishes measured results from illustrative examples.
- The application must remain usable when PPO training has not yet been performed.
