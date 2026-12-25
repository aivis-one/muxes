"""The suite about itself."""

import asyncio
import gc
import weakref

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import forget, settings_for


def test_an_app_that_ended_is_not_kept(migrated_db: str, redis_url: str) -> None:
    """Else each of hundreds stays to the end of the suite, and the garbage collector
    goes round all of them inside a test that has two seconds."""

    def ran() -> weakref.ref[asyncio.AbstractEventLoop]:
        with TestClient(create_app(settings_for(migrated_db, redis_url))) as client:
            assert client.get("/health").status_code == 200
            assert client.portal is not None
            return weakref.ref(client.portal.call(asyncio.get_running_loop))

    loop = ran()
    forget()
    gc.collect()
    assert loop() is None
