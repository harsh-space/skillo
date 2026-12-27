from fastapi import APIRouter
from app.models.schemas import ExplainRequest, ExplanationResponse
from app.services.xai import explain_step

router = APIRouter(prefix="/explain", tags=["Explainability"])


@router.post("", response_model=ExplanationResponse)
async def get_step_explanation(req: ExplainRequest):
    """Stateless on-demand explanation (optional Gemini synthesis with deterministic fallback)."""
    return await explain_step(
        step=req.step,
        target_role=req.target_role,
        all_steps=req.all_steps or [req.step],
    )
