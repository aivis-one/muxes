"""The owner's one word on the guests: another code. What they offered stays, for it is
the owner's to decide; whoever came by the code before has no party until they come by
the new one. The screen shows it by itself (``app/screens/stream.py``)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.access.rules import PartyWrite
from app.core.errors import AppError, ErrorClass
from app.parties.locks import Held
from app.parties.models import NEW_CODE

router = APIRouter(prefix="/api/v1", tags=["guests"])


@router.post("/parties/{party_id}/guests/code", status_code=204)
async def change_code(held: Annotated[Held, Depends(PartyWrite())]) -> None:
    if held.party.ends_at <= held.now:
        raise AppError(ErrorClass.CONFLICT, "The party is over")
    held.party.guest_code = text(NEW_CODE)  # type: ignore[assignment]
    await held.session.flush()
