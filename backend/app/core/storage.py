# From VELO2026-app/velo@d69f121: backend/app/core/storage.py
# From aivis-one/aivis@323e35f: backend/app/core/storage.py (the public signer)
"""The storage of the tracks: put, get, look, delete, and a link to read by.

A track lies in the bucket ``music`` under ``<party>/<track>``, two UUIDs: no
name a person gave is in it, and a track of one party is not there under
another. Anything that is not two UUIDs is refused before the network.

THE LINK is a presigned GET (SigV4) on the storage's PUBLIC address, the domain
``files``. The signature covers the host, so the proxies on the way hand the
host on as it is. It is made here, with no request to the storage: it works
while the storage is down and says nothing of whether the track is there. It
opens one track, for reading, until its time is out -- a secret, as the key is.

THE CLIENTS, two of them -- for the requests and for the links -- are made once,
in the lifespan (``opened``): making one takes some 100 ms in which the process
answers nobody, a link on a made one 0.2 ms. Making them needs no storage: the
application starts without it.

FAILURES are told by their kind, by S3's code and never by a message:
``StorageUnavailableError``, ``BucketMissingError``, ``TrackMissingError``,
``StorageRefusedError``, else ``StorageError``. No failure has an address, a link or
a secret in its text. A request is tried once: a fast clear answer beats a minute of
silence.
"""

import asyncio
import io
from collections.abc import AsyncIterator, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import BinaryIO, Protocol, TypedDict, cast
from uuid import UUID

from aiobotocore.config import AioConfig
from aiobotocore.session import get_session
from aiohttp import ClientError as BrokenBodyError
from botocore.exceptions import BotoCoreError, ClientError

from app.config import Common
from app.core.storage_registry import load_registry

BUCKET = "music"
SECRET_ENV = "STORAGE_SECRET_KEY"  # noqa: S105 -- the name of the variable

# SigV4 needs a region; RustFS answers to the default one.
REGION = "us-east-1"
# SigV4 takes no link of more than seven days.
LINK_LONGEST_S = 7 * 24 * 3600

CONNECT_TIMEOUT_S = 3
READ_TIMEOUT_S = 30


# How much of a track is in memory at once while it is read.
PIECE = 2**20


class Body(Protocol):
    """The body of an object, as it comes."""

    async def __aenter__(self) -> object: ...

    async def __aexit__(self, *error: object) -> object: ...

    async def read(self, amt: int) -> bytes: ...


class Found(TypedDict):
    Body: Body


class S3(Protocol):
    """What of the S3 client is used; the library has no types of its own."""

    async def put_object(
        self, *, Bucket: str, Key: str, Body: BinaryIO, ContentType: str
    ) -> object: ...

    async def get_object(self, *, Bucket: str, Key: str) -> Found: ...

    async def head_object(self, *, Bucket: str, Key: str) -> object: ...

    async def head_bucket(self, *, Bucket: str) -> object: ...

    async def delete_object(self, *, Bucket: str, Key: str) -> object: ...

    async def generate_presigned_url(
        self, ClientMethod: str, *, Params: Mapping[str, str], ExpiresIn: int
    ) -> str: ...


class StorageError(Exception):
    """A failure of the storage; its text is the bucket and S3's code, and so
    it is written to the log (``primer_report.logs``)."""

    log_text = True


class StorageUnavailableError(StorageError):
    """The storage did not answer, or answered that it cannot."""


class BucketMissingError(StorageError):
    """The bucket is not there: the storage was not prepared."""


class TrackMissingError(StorageError):
    """The bucket is there, and the track is not in it."""


class StorageRefusedError(StorageError):
    """The storage does not take the backend's key."""


def object_key(party: UUID, track: UUID) -> str:
    """``<party>/<track>``; anything but two UUIDs is a ``TypeError``."""
    if not isinstance(party, UUID) or not isinstance(track, UUID):
        raise TypeError("the name of a track is two UUIDs: its party's and its own")
    return f"{party}/{track}"


def _status(error: ClientError) -> int:
    return int(error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0))


def _failure(error: Exception) -> StorageError:
    """The kind of ``error``."""
    if not isinstance(error, ClientError):  # no answer at all
        return StorageUnavailableError(f"{BUCKET}: {type(error).__name__}")
    status = _status(error)
    code = str(error.response.get("Error", {}).get("Code", "")) or str(status)
    if code == "NoSuchBucket":
        return BucketMissingError(BUCKET)
    if code == "NoSuchKey":
        return TrackMissingError(BUCKET)
    if status >= 500:
        return StorageUnavailableError(f"{BUCKET}: {code}")
    if status == 403:
        return StorageRefusedError(f"{BUCKET}: {code}")
    return StorageError(f"{BUCKET}: {code}")


@asynccontextmanager
async def _told() -> AsyncIterator[None]:
    """A failure of the library as one of ours."""
    try:
        yield
    # A body cut off half-way is told by the library of http itself.
    except (ClientError, BotoCoreError, BrokenBodyError, TimeoutError) as error:
        raise _failure(error) from None


class Storage:
    """The storage as one application sees it; ``opened`` for its lifetime."""

    def __init__(self, settings: Common) -> None:
        self._inner_url = settings.storage_endpoint
        self._public_url = settings.storage_public_url
        self._secret = settings.storage_secret_key
        self._key = load_registry().key_of(SECRET_ENV)
        self._session = get_session()  # one: its models are read once
        self._inner: S3 | None = None
        self._signer: S3 | None = None

    def _client(self, url: str) -> AbstractAsyncContextManager[S3]:
        client = self._session.create_client(
            "s3",
            endpoint_url=url,
            region_name=REGION,
            aws_access_key_id=self._key,
            aws_secret_access_key=self._secret.get_secret_value(),
            # The bucket in the path: one domain serves it. SigV4 said, not left
            # to the default: an older scheme does not cover the host.
            config=AioConfig(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                retries={"total_max_attempts": 1, "mode": "standard"},
                connect_timeout=CONNECT_TIMEOUT_S,
                read_timeout=READ_TIMEOUT_S,
            ),
        )
        return cast(AbstractAsyncContextManager[S3], client)

    @asynccontextmanager
    async def opened(self) -> AsyncIterator[None]:
        """The two clients, for as long as the application runs."""
        async with (
            self._client(self._inner_url) as inner,
            self._client(self._public_url) as signer,
        ):
            self._inner, self._signer = inner, signer
            try:
                yield
            finally:
                self._inner = self._signer = None

    def _open(self, client: S3 | None) -> S3:
        if client is None:
            raise RuntimeError("the storage is used outside the application's lifespan")
        return client

    async def put(
        self, party: UUID, track: UUID, body: bytes | BinaryIO, content_type: str
    ) -> None:
        """Store the track, over the one of the same name. ``body`` -- bytes, or
        a binary file read from where it stands, never whole into memory."""
        key = object_key(party, track)
        file = io.BytesIO(body) if isinstance(body, bytes) else body
        async with _told():
            await self._open(self._inner).put_object(
                Bucket=BUCKET, Key=key, Body=file, ContentType=content_type
            )

    async def get(self, party: UUID, track: UUID, file: BinaryIO) -> None:
        """Write the track to ``file``, as it comes."""
        key = object_key(party, track)
        async with _told():
            found = await self._open(self._inner).get_object(Bucket=BUCKET, Key=key)
            body = found["Body"]
            async with body:
                while piece := await body.read(PIECE):
                    await asyncio.to_thread(file.write, piece)

    async def exists(self, party: UUID, track: UUID) -> bool:
        """Is the track there. HEAD says a bare 404 of a missing track and of a
        missing bucket alike: the bucket is asked then."""
        key = object_key(party, track)
        client = self._open(self._inner)
        async with _told():
            try:
                await client.head_object(Bucket=BUCKET, Key=key)
            except ClientError as error:
                if _status(error) != 404:
                    raise
            else:
                return True
            try:
                await client.head_bucket(Bucket=BUCKET)
            except ClientError as error:
                if _status(error) == 404:
                    raise BucketMissingError(BUCKET) from None
                raise
            return False

    async def delete(self, party: UUID, track: UUID) -> None:
        """Delete the track; one that is not there is deleted already."""
        key = object_key(party, track)
        async with _told():
            await self._open(self._inner).delete_object(Bucket=BUCKET, Key=key)

    async def link(self, party: UUID, track: UUID, seconds: int) -> str:
        """The link to read the track by, good for ``seconds``: 1 to seven days."""
        return await self._signed(self._signer, "get_object", party, track, seconds)

    async def link_to_put(self, party: UUID, track: UUID, seconds: int) -> str:
        """The link to put one file by, for a service on the network of the server: it
        is on the storage's inner address, and no browser has a use for it. The type of
        the file is not of the signature: whoever puts it says what it likes."""
        return await self._signed(self._inner, "put_object", party, track, seconds)

    async def _signed(
        self, client: S3 | None, act: str, party: UUID, track: UUID, seconds: int
    ) -> str:
        key = object_key(party, track)
        if type(seconds) is not int or not 1 <= seconds <= LINK_LONGEST_S:
            raise ValueError(f"a link is good for 1 to {LINK_LONGEST_S} seconds")
        return await self._open(client).generate_presigned_url(
            act, Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=seconds
        )
