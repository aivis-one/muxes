# muxes

A party with two flies on the screen, as a service: a host starts a party,
guests send their tracks, the flies mix and joke. This is the core of the
product; for now a person signs in through Telegram, makes parties of their own,
changes and deletes them, and brings their music. The deploy machine `pridem`
installs it from `primer.yaml`.

## What it is made of

- `primer.yaml` -- what the machine installs: the stack `muxes`, edition
  `core`, the sources of its environment, routes for the frontend and the API.
  There is no `test`: the suite empties its database and its Redis, and runs in
  CI only.
- `primer.lock` and `comms-profile/` -- the service beside the product, `comms`:
  its exact version, and what it must know of the product. It signs people in
  through Telegram; the product itself goes nowhere outside.
- `docker-compose.yml` -- `app`, `frontend`, `postgres`, `redis`. Redis keeps
  nothing on disk, for a restart may empty it: the limits of requests and the
  attempts to sign in.
- `docker-compose.storage.yml` -- the stack `muxes-storage`, the tracks of the
  parties: RustFS, closed, and the job that prepares it from
  `backend/app/core/storage_registry.yaml`. It is in no backup, and a reinstall
  of the server takes it away. The verb `storage-check` compares it with the
  registry.
- `backend/` -- the API. `app/main.py` builds the application, `app/core/` is
  what it stands on: the state of one application (`state.py`), the engine and
  the sessions of a request (`database.py`), Redis (`redis.py`), the storage
  (`storage.py`), the one form of every error (`errors.py`), the refusal of
  other sites (`origin.py`). `app/access/` is the sign-in, the sessions and the
  rules of access, `app/parties/` the parties, `app/music/` their music.
  `primer_report/` serves `/health` and `/ready` and writes JSON logs.
- `frontend/` -- the page. It reads `/config.json`, which its container renders
  from `API_BASE_URL`, `LANGUAGES` and `DEFAULT_LANGUAGE` at start; the image
  carries no instance value. Its colors, fonts and logo are CSS custom
  properties (`src/theme.css`), its texts are `src/texts/<language>.json`:
  these files are the product's languages, declared in `primer.yaml` -- Russian
  alone for now. A `/config.json` that cannot be read is a sentence for the
  person on the page; the reason is on the browser's console.
- `packages` of `primer.yaml` -- the brand, `skin` and `texts`: the machine
  mounts them read-only, `frontend/nginx/package.js` checks and serves them as
  `/skin.css` and `/texts.json`. With no brand the page keeps its neutral look
  and its own texts. CI checks the core with the product's brand,
  `aivis-one/muxes-brand`, at its pinned tag.
- `probes/` -- checks of the built images and of the way of a track through both
  proxies (they need a docker daemon, and the machine for the config of its
  nginx), of the compose files, `primer.yaml` and the names in the tree.
- `ci/` -- checks of the repository, each with `--selftest`: `primer.yaml`
  through the machine's loader, images pinned by tag and digest, the brand at
  its pinned commit, the template's name.

An error of the API is always `{"error": {"class": ..., "message": ...}}`.
Every route has exactly one rule of access (`app/access/rules.py`), and a test
holds it. No text of an exception is written to the log, for it may hold a
person's data: the line has the class, the traceback, and of an error of a form
the places (`primer_report/logs.py`).
No state is kept at module level: `python -m tests.singletons` in `backend/`
holds it.

CI (`.github/workflows/ci.yml`) runs four jobs: backend, frontend, image and
check.

## How a person signs in

The button of the page leads to the API, the API to Telegram, Telegram back to
the API, and the API to the page; comms tells the API who came. The first time
makes the person, there are no invitations. What is kept: a Telegram number, a
first name, whether the bot may write to them. A session is good for thirty days
and lies in the database: a restart of anything signs nobody out. A sign-in that
ended with none comes to the page with a word, and the page has a sentence for it.

**The domains `frontend` and `api` must be two names of one domain that was
bought**: `party.example.com` and `api.example.com`, or `example.com` and
`api.example.com`. The browser sends the cookie of the session from the page to
the API within one site alone. With two domains, or with two names under a shared
one (`duckdns.org`), everybody would be signed out for ever (seen in Chrome 159).

## A party

A party is the border of everything: what belongs to it is its owner's, and to
anybody else it does not exist -- `404`, the same as for one that never was. The row
of the party is its lock: whoever changes anything of it takes that row first, by
`hold_party` (`backend/app/parties/locks.py`), and there is no other way to take it.

A party that is over keeps its music, and comes again with it: its owner gives it
new hours. A person has twenty parties that are not over, and no more.

Its hours are those of its place. The page sends and shows them as the clock there
has them; the API makes moments of them (`backend/app/parties/plan.py`). The zones
are of the package `tzdata`, by the lock: a new version of it is how a change of the
law on time gets into the product.

What a person has entered and not saved lives in their tab, `sessionStorage`
(`frontend/src/kept.ts`): it outlives a page loaded again and a sign-in.

## How a file becomes a track

The page asks for a place, `POST /api/v1/parties/<party>/tracks`: the name, the size
and the SHA-256 of the file. Whatever can be refused without the file is refused
here. Then it sends the file itself, `PUT /api/v1/uploads/<party>/<track>`, the one
path that takes large bodies (`primer.yaml`). One place takes one upload.

The file comes to a temporary file of the container, is counted, hashed and judged
by its bytes (`backend/app/music/kinds.py`): mp3, m4a with AAC, aac, flac, wav, ogg
with Vorbis, Opus or FLAC. Only then it goes to the storage. Its title, artist and
length are read from its tags by `tinytag`, which is let to read so much and no more,
else from its name (`about.py`).

The limits (`places.py`): 200 tracks a party, 50 MB a file, 10 GB a person, over all
of their parties; two minutes to begin an upload, thirty to end it.

**No file lies in the storage that the database does not know.** The row of a track
is there before its file. What is removed is written into `leftovers` first, then
deleted from the storage, then struck out; what the storage did not delete stays
written down.

## How a track is read

A track lies in the storage as `<party>/<track>`, two UUIDs. The backend signs a
link to it, good for a time it is asked for, seven days at the most. A browser
reads by the link from the domain `files`: the machine's nginx, then the
frontend's, then the storage, which judges the signature. That domain gives
nothing else: GET of a track alone, to the page of the domain `frontend` alone,
and every refusal says so to that page (403 -- the link is wrong or out of time,
404 -- no track, 502 -- the storage is down).

A link is a secret. It is in no log of the application and the frontend; the
machine's nginx writes it into its own (the marker in `primer.yaml`). Without the
storage the application starts and stays ready: only what needs a track fails.

A server needs three domains: `frontend`, `api` and `files`; the first two of one
site (above).

## How a version is released

The version is the tag `vX.Y.Z`, and the button alone makes it: GitHub ->
Actions -> **release** -> **Run workflow** on `main`, the version as `X.Y.Z`. It
makes the tag and its release on the head of `main`, and refuses a version not
of that form, one that is released or not after the last, a head whose CI is not
green, and a version other than `0.0.0` in `pyproject.toml`: no file names a
version. A tag `v*` made any other way turns the workflow **tag** red.

The three files of the button are kept byte for byte as they came, so two things
in their comments are not true here: GitHub keeps no rule on tags `v*` for this
repository, and the environment `release` protects nothing -- a run off `main` is
refused by the step `choose`. A tag moved or deleted by hand is not prevented;
one moved is an alarm of **tag**. The releases listed as made by hand
(`KNOWN_MANUAL`) are of other repositories.

## Where it comes from

- The whole tree: From inzoddwetrust/primer-blank@90fb12e, copied once, without
  its test service, its second stack and its sample table.
- The button: From VELO2026-app/velpay@283fa71: .github/release.py,
  .github/workflows/release.yml, .github/workflows/tag.yml.
- The storage: From VELO2026-app/velo@d69f121 -- its stack, its registry, its
  client; From aivis-one/aivis@323e35f -- the signing for a public address. The
  files name their paths.
- The reading of a file's name (`backend/app/music/about.py`): the thought of
  `bare`, From aivis-one/DJMUXES@822ef83: server/library.py, written anew.
- The files that begin with `From inzoddwetrust/primer-panel@a8e18fe` and a
  path, and the service `redis` of `docker-compose.yml`: from there, copied once.
