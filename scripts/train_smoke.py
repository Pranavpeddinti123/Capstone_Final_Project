import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.domain.schemas import ScenarioInput  # noqa: E402
from app.rl.training import TrainingConfig, train_ppo  # noqa: E402

scenario = ScenarioInput.model_validate_json((ROOT / "sample-data" / "demo-factory.json").read_text())
output = train_ppo(scenario, ROOT / "models" / "demo-ppo", TrainingConfig(total_timesteps=256))
print(f"Saved PPO model: {output}")
