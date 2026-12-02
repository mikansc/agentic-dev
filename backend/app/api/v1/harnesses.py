from fastapi import APIRouter

from app.core.harnesses import list_harnesses
from app.schemas.harnesses import HarnessRead

router = APIRouter(prefix="/harnesses", tags=["harnesses"])


@router.get("", response_model=list[HarnessRead])
async def get_harnesses() -> list[HarnessRead]:
    """Return the ordered list of execution harnesses registered on the platform."""
    return [HarnessRead.model_validate(spec) for spec in list_harnesses()]
