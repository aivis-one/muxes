"""What the remote says of the screen: it knows by the open streams, and by nothing the
screen tells. In a scene of midnight the music stands and no word comes for a minute and
more, and the screen is there all the same."""

from enum import StrEnum

from app.core.state import Core
from app.parties.models import Party


class Screen(StrEnum):
    NONE = "none"
    """No stream is open."""
    OPEN = "open"
    """Some are, and none has the stage: "Begin the show" is not pressed."""
    ON = "on"
    """The stream is open of the screen that has the stage."""


def screen_of(core: Core, party: Party) -> Screen:
    stages = core.crowd.stages(party.id)
    if party.stage in stages:
        return Screen.ON
    return Screen.OPEN if stages else Screen.NONE
