# ForgeFlow — Calendar-Aware Smart Manufacturing Optimizer

ForgeFlow is a full-stack academic manufacturing optimizer combining three real engines:

- **Google OR-Tools CP-SAT** creates feasible schedules with job precedence, machine capacity, breaks, and maintenance.
- **Stable-Baselines3 PPO** learns a dispatch-priority and rescheduling policy in a custom Gymnasium environment.
- **SimPy** executes the schedule as a digital twin and introduces failures, absences, and rush orders.

The React dashboard provides factory configuration, a live Gantt view, disruption controls, PPO training, and baseline-versus-hybrid analytics. SQLite stores versioned scenarios. No Kafka, Redis, Kubernetes, cloud account, or external database is required.

## Quick start on Windows

Prerequisites: Python 3.12 and Node.js 22 or newer.

```powershell
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"
cd frontend
npm install
cd ..
.\scripts\dev.ps1
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). Click **Load demo factory**, generate the OR-Tools baseline, inject a failure in Digital Twin, and run the PPO-guided hybrid schedule. Interactive API documentation is at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

## PPO training

The environment observation contains time, machine/job counts, padded machine state, queues, deadline pressure, and disruption state. The `MultiDiscrete([5, 2])` action selects one of five dispatch rules and whether to reschedule. Rewards favor completions and penalize tardiness, avoidable idle time, and schedule churn. OR-Tools always builds the final schedule; PPO cannot violate constraints.

```powershell
backend\.venv\Scripts\python.exe scripts\train_smoke.py
```

This writes `models/demo-ppo.zip`. Training is stochastic; use the same seed and scenario when comparing runs. The application labels deterministic fallback separately when a compatible model is unavailable.

## Verification

```powershell
cd backend
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m ruff check app tests
cd ..\frontend
npm test -- --run
npm run typecheck
npm run build
```

## Docker

```powershell
docker compose up --build
```

The Compose setup contains only the frontend and backend. SQLite and PPO models use named volumes.

## Architecture

```text
React/Vite UI ── REST/WebSocket ── FastAPI
                                     ├── OR-Tools CP-SAT scheduler
                                     ├── SimPy digital twin
                                     ├── Gymnasium + PPO policy
                                     └── SQLite scenario repository
```

The included sample is intentionally small enough for a student laptop. It is a research and demonstration system, not a safety controller for physical machinery.
