from fastapi import APIRouter, Request, status

from app.core.errors import AppError
from app.domain.schemas import ScenarioInput, ScenarioView

router = APIRouter(prefix="/api/v1/scenarios", tags=["scenarios"])


@router.post(
    "",
    response_model=ScenarioView,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
)
def create_scenario(payload: ScenarioInput, request: Request) -> ScenarioView:
    return request.app.state.scenarios.create(payload)


@router.get("", response_model=list[ScenarioView], response_model_by_alias=True)
def list_scenarios(request: Request) -> list[ScenarioView]:
    return request.app.state.scenarios.list()


@router.get("/{scenario_id}", response_model=ScenarioView, response_model_by_alias=True)
def get_scenario(scenario_id: str, request: Request) -> ScenarioView:
    scenario = request.app.state.scenarios.get(scenario_id)
    if scenario is None:
        raise AppError("scenario_not_found", "Scenario not found", 404)
    return scenario
