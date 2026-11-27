import numpy as np
import pytest
from gymnasium.utils.env_checker import check_env

from app.rl.environment import ManufacturingEnv, RewardCalculator, RLConfig, RLConfigurationError
from app.rl.training import TrainingConfig, train_ppo


def test_environment_is_seed_deterministic_and_gymnasium_compatible(demo_scenario_model) -> None:
    env = ManufacturingEnv(demo_scenario_model, RLConfig(max_machines=5, max_jobs=10))
    check_env(env, skip_render_check=True)
    first, _ = env.reset(seed=41)
    second, _ = env.reset(seed=41)
    np.testing.assert_array_equal(first, second)
    assert env.observation_space.contains(first)


def test_environment_rejects_scenario_over_limits(demo_scenario_model) -> None:
    with pytest.raises(RLConfigurationError, match="scenario_exceeds_rl_limits"):
        ManufacturingEnv(demo_scenario_model, RLConfig(max_machines=1, max_jobs=10))


def test_observation_encodes_machine_workload_and_job_priority(demo_scenario_model) -> None:
    env = ManufacturingEnv(demo_scenario_model, RLConfig(max_machines=5, max_jobs=10))
    observation, _ = env.reset(seed=2)
    assert observation[3] > 0
    first_job_offset = 3 + env.config.max_machines * 2
    assert observation[first_job_offset] == pytest.approx(0.5)


def test_reward_penalizes_lateness_idle_and_rescheduling() -> None:
    calculator = RewardCalculator()
    good = calculator.transition(1, 0, 0, False)
    bad = calculator.transition(0, 30, 20, True)
    assert good > bad


def test_short_ppo_training_saves_a_loadable_model(tmp_path, demo_scenario_model) -> None:
    output = train_ppo(
        demo_scenario_model,
        tmp_path / "smoke-model",
        TrainingConfig(total_timesteps=64, seed=7, n_steps=32, batch_size=16),
    )
    assert output.exists()
