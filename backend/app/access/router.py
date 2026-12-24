"""What the page asks about whoever is signed in."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from app.access.rules import AnyPerson
from app.access.sessions import Person

router = APIRouter(prefix="/api/v1")


class Me(BaseModel):
    """The person of the session; ``first_name`` is ``null`` when Telegram gave none.
    ``id`` is the product's own: the page tells by it one person from another, and
    the Telegram number it is never given."""

    id: uuid.UUID
    first_name: str | None


@router.get("/me")
async def me(person: Annotated[Person, Depends(AnyPerson())], response: Response) -> Me:
    response.headers["Cache-Control"] = "no-store"
    return Me(id=person.id, first_name=person.first_name)
