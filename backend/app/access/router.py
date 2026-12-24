"""What the page asks about whoever is signed in."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from app.access.rules import AnyPerson
from app.access.sessions import Person

router = APIRouter(prefix="/api/v1")


class Me(BaseModel):
    """The person of the session; ``first_name`` is ``null`` when Telegram gave none."""

    first_name: str | None


@router.get("/me")
async def me(person: Annotated[Person, Depends(AnyPerson())], response: Response) -> Me:
    response.headers["Cache-Control"] = "no-store"
    return Me(first_name=person.first_name)
