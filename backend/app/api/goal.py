from fastapi import APIRouter
from app.models.schemas import GoalParseRequest, GoalParseResponse
from app.services.goal_parser import parse_goal

router = APIRouter(prefix="/goal", tags=["Goal"])


@router.post("", response_model=GoalParseResponse)
async def parse_learning_goal(req: GoalParseRequest):
    """Stateless free-text goal classification with ambiguity & out-of-scope detection."""
    return await parse_goal(req.goal_text)
