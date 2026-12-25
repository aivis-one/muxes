"""Parties of the tests: forms in the hours of a place, counted from now."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx

from tests.signin import Browser

PARTIES = "/api/v1/parties"
COUNT = "SELECT count(*) FROM parties"
NOT_FOUND = {"error": {"class": "not_found", "message": "Not found"}}


def hours(ahead: float, zone: str = "UTC") -> str:
    """What the clocks of ``zone`` show in ``ahead`` hours."""
    when = datetime.now(UTC) + timedelta(hours=ahead)
    return when.astimezone(ZoneInfo(zone)).strftime("%Y-%m-%dT%H:%M")


def later(clock: object, **by: float) -> str:
    """The same clocks some time later, in a place that does not turn them."""
    when = datetime.fromisoformat(str(clock)) + timedelta(**by)
    return when.strftime("%Y-%m-%dT%H:%M")


def form(**changed: object) -> dict[str, object]:
    """A good form of a party that begins in five hours."""
    good = {
        "name": "New Year",
        "zone": "UTC",
        "starts": hours(5),
        "ends": hours(10),
        "attempt": str(uuid4()),
    }
    return {**good, **changed}


def make(owner: Browser, **changed: object) -> str:
    """A party of ``owner``; its address."""
    answer = owner.ask("POST", PARTIES, json=form(**changed))
    assert answer.status_code == 201, answer.text
    return f"{PARTIES}/{answer.json()['id']}"


def faults(answer: httpx.Response) -> object:
    """What is wrong, field by field."""
    assert answer.status_code == 422, answer.text
    error = answer.json()["error"]
    assert set(error) == {"class", "message", "fields"}
    assert error["class"] == "invalid"
    return error["fields"]
