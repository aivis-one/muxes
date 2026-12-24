# muxes

A party with two flies on the screen, as a service: a host starts a party,
guests send their tracks, the flies mix and joke. This is the core of the
product; for now it is a frame -- an API with `/health` and `/ready`, a page, a
database and Redis. The deploy machine `pridem` installs it from `primer.yaml`.

## What it is made of

- `primer.yaml` -- what the machine installs: the stack `muxes`, edition
  `core`, the sources of its environment, routes for the frontend and the API.
  No service is taken, so there is no `primer.lock`; no `test`: the suite
  empties its database and its Redis, and runs in CI only.
- `docker-compose.yml` -- `app`, `frontend`, `postgres`, `redis`. Redis keeps
  nothing on disk: a restart empties it.
- `docker-compose.storage.yml` -- the stack `muxes-storage`, the tracks of the
  parties: RustFS, closed, and the job that prepares it from
  `backend/app/core/storage_registry.yaml`. It is in no backup, and a reinstall
  of the server takes it away. The verb `storage-check` compares it with the
  registry.
- `backend/` -- the API. `app/main.py` builds the application, `app/core/` is
  what it stands on: the state of one application (`state.py`), the engine and
  the sessions of a request (`database.py`), Redis (`redis.py`), the storage
  (`storage.py`), the one form of every error (`errors.py`). `primer_report/`
  serves `/health` and `/ready` and writes JSON logs.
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
No state is kept at module level: `python -m tests.singletons` in `backend/`
holds it.

CI (`.github/workflows/ci.yml`) runs four jobs: backend, frontend, image and
check.

## How a track is read

A track lies in the storage as `<party>/<track>`, two UUIDs. The backend puts it
there and signs a link to it, good for a time it is asked for, seven days at the
most. A browser reads by the link from the domain `files`: the machine's nginx,
then the frontend's, then the storage, which judges the signature. That domain
gives nothing else: GET of a track alone, to the page of the domain `frontend`
alone, and every refusal says so to that page (403 -- the link is wrong or out of
time, 404 -- no track, 502 -- the storage is down).

A link is a secret. It is in no log of the application and the frontend; the
machine's nginx writes it into its own (the marker in `primer.yaml`). Without the
storage the application starts and stays ready: only what needs a track fails.

A server needs three domains: `frontend`, `api` and `files`.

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
- The files that begin with `From inzoddwetrust/primer-panel@a8e18fe` and a
  path, and the service `redis` of `docker-compose.yml`: from there, copied once.
