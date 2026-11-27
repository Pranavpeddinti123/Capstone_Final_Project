from dataclasses import dataclass
from typing import Any

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from app.domain.schemas import ScenarioInput
from app.scheduling.solver import PriorityStrategy


class RLConfigurationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class RLConfig:
    max_machines: int = 16
    max_jobs: int = 32
    max_decisions: int = 60


class RewardCalculator:
    def transition(
        self,
        completed_jobs: int,
        tardiness_delta: float,
        avoidable_idle: float,
        rescheduled: bool,
    ) -> float:
        return float(
            completed_jobs * 10
            - tardiness_delta * 0.2
            - avoidable_idle * 0.1
            - int(rescheduled) * 2
        )


class ManufacturingEnv(gym.Env[np.ndarray, np.ndarray]):
    metadata = {"render_modes": []}

    def __init__(self, scenario: ScenarioInput, config: RLConfig | None = None):
        super().__init__()
        self.scenario = scenario
        self.config = config or RLConfig()
        if (
            len(scenario.machines) > self.config.max_machines
            or len(scenario.jobs) > self.config.max_jobs
        ):
            raise RLConfigurationError("scenario_exceeds_rl_limits")
        self.size = 3 + self.config.max_machines * 2 + self.config.max_jobs * 2
        self.observation_space = spaces.Box(0.0, 1.0, shape=(self.size,), dtype=np.float32)
        self.action_space = spaces.MultiDiscrete([len(PriorityStrategy), 2])
        self.reward_calculator = RewardCalculator()
        self.decision = 0

    def _observation(self) -> np.ndarray:
        observation = np.zeros(self.size, dtype=np.float32)
        observation[0] = min(self.decision / self.config.max_decisions, 1)
        observation[1] = len(self.scenario.machines) / self.config.max_machines
        observation[2] = len(self.scenario.jobs) / self.config.max_jobs
        horizon_minutes = max(
            (self.scenario.horizon_end - self.scenario.horizon_start).total_seconds() / 60,
            1,
        )
        for index, machine in enumerate(self.scenario.machines):
            workload = sum(
                operation.duration_minutes
                for job in self.scenario.jobs
                for operation in job.operations
                if operation.machine_id == machine.id
            )
            observation[3 + index * 2] = min(workload / horizon_minutes, 1)
            observation[4 + index * 2] = float(
                any(block.resource_id == machine.id for block in self.scenario.blocked_windows)
            )
        job_offset = 3 + self.config.max_machines * 2
        for index, job in enumerate(self.scenario.jobs):
            remaining = sum(operation.duration_minutes for operation in job.operations)
            slack = max(
                (job.deadline - self.scenario.horizon_start).total_seconds() / 60 - remaining,
                0,
            )
            observation[job_offset + index * 2] = job.priority / 10
            observation[job_offset + index * 2 + 1] = min(slack / horizon_minutes, 1)
        return observation

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        super().reset(seed=seed)
        self.decision = 0
        return self._observation(), {"seed": seed}

    def step(self, action: np.ndarray):
        if not self.action_space.contains(action):
            raise ValueError("invalid_action")
        self.decision += 1
        terminated = self.decision >= len(self.scenario.jobs)
        reward = self.reward_calculator.transition(int(terminated), 0, 0, bool(action[1]))
        return (
            self._observation(),
            reward,
            terminated,
            False,
            {"strategy": list(PriorityStrategy)[int(action[0])].value},
        )
