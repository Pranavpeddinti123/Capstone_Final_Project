from dataclasses import dataclass
from pathlib import Path

from stable_baselines3 import PPO

from app.domain.schemas import ScenarioInput
from app.rl.environment import ManufacturingEnv, RLConfig


@dataclass(frozen=True, slots=True)
class TrainingConfig:
    total_timesteps: int = 256
    seed: int = 7
    n_steps: int = 32
    batch_size: int = 16


def train_ppo(scenario: ScenarioInput, output: Path, config: TrainingConfig) -> Path:
    env = ManufacturingEnv(scenario, RLConfig())
    model = PPO(
        "MlpPolicy",
        env,
        seed=config.seed,
        verbose=0,
        n_steps=config.n_steps,
        batch_size=config.batch_size,
    )
    model.learn(total_timesteps=config.total_timesteps)
    output.parent.mkdir(parents=True, exist_ok=True)
    model.save(output)
    return output.with_suffix(".zip")
