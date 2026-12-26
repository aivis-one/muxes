# muxes

A party with two flies on the screen, as a service: a host starts a party,
guests send their tracks, the flies mix and joke. This is the core of the
product; for now a person signs in through Telegram, makes parties of their own,
changes and deletes them, brings their music, and guests offer theirs to the bot. The deploy machine `pridem`
installs it from `primer.yaml`.

## What it is made of

- `primer.yaml` -- what the machine installs: the stack `muxes`, edition
  `core`, the sources of its environment, routes for the frontend and the API.
  There is no `test`: the suite empties its database and its Redis, and runs in
  CI only.
- `primer.lock` and `comms-profile/` -- the service beside the product, `comms`:
  its exact version, and what it must know of the product. It signs people in
  through Telegram, brings what guests send the bot and sends what the bot answers, and
  asks a language model for lines of the fly; the product itself goes nowhere outside.
- `docker-compose.yml` -- `app`, `worker`, `grid`, `frontend`, `postgres`, `redis`. `worker`
  is the image of `app` with another command: it measures the tracks, removes the
  old music, keeps the starter set, speaks with the guests and has lines written for the fly. `grid`, an image of its own with a model in it,
  measures the beat of the tracks. Redis keeps nothing on disk, for a restart may empty it: the limits of
  requests and the attempts to sign in.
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
  rules of access, `app/parties/` the parties, `app/music/` their music,
  `app/queue/` what of it sounds and what is next, `app/screens/` the way of a screen
  to all that, `app/remote/` the remote its owner leads the evening with, `app/guests/` the
  guests and what they offer, `app/mc/` what a model writes for the fly,
  `app/starter/` the starter set,
  `app/worker/` the process `worker`, `app/grid/` the process `grid`; `model/` is the
  model it listens by.
  `primer_report/` serves `/health` and `/ready` and writes JSON logs.
- `frontend/` -- the page. It reads `/config.json`, which its container renders
  from `API_BASE_URL`, `LANGUAGES` and `DEFAULT_LANGUAGE` at start; the image
  carries no instance value. Its colors, fonts and logo are CSS custom
  properties (`src/theme.css`). It has no texts (below), only their names and the
  languages, `src/texts.json`; `primer.yaml` declares the languages too -- Russian
  alone for now. A `/config.json` that cannot be read is a sentence for the
  person on the page; the reason is on the browser's console.
- `frontend/src/screen/` -- the screen of a party: the flies, the stage, the sound.
  It is a piece of the build of its own, `assets/screen-*.js`, which the page loads at the
  address `/screen` alone (below).
- `packages` of `primer.yaml` -- the brand, `skin` and `texts`: the machine
  mounts them read-only, `frontend/nginx/package.js` checks and serves them as
  `/skin.css` and `/texts.json`. With no skin the page keeps its neutral look; with
  no texts it says one sentence and waits for them. CI checks the core with the product's brand,
  `aivis-one/muxes-brand`, at its pinned tag. A third package, `starter`, is the music
  for those who have none: `worker` alone sees it (below). `worker` has `texts` too, for
  the book of the role.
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

CI (`.github/workflows/ci.yml`) runs eight jobs: backend (in two halves), frontend, screen (in
parts side by side), image, show (a party that plays, on a server, in two parts), guests (a
guest, and a line of a model, with `comms` itself), grid (the beat, by the model) and check. The button
**starter** (`starter.yml`) checks a starter set and changes nothing.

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

A party that is over keeps its music for thirty days, and comes again with it: its
owner gives it new hours, and its queue begins with nothing heard. What its guests offered
and their names go sooner, in seven days (`backend/app/parties/term.py` has both terms). A
person has twenty parties that are not over, and no more.

Its hours are those of its place. The page sends and shows them as the clock there
has them; the API makes moments of them (`backend/app/parties/plan.py`). The zones
are of the package `tzdata`, by the lock: a new version of it is how a change of the
law on time gets into the product.

What a person has entered and not saved lives in their tab, `sessionStorage`
(`frontend/src/kept.ts`): it outlives a page loaded again and a sign-in.

When another person has signed in in the tab its page is opened anew. **A page that is
closed writes nothing and leads nowhere**: after every `await` it asks `closed()`
(`frontend/src/closed.ts`), for the answer may come when the tab is somebody else's.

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
of their parties; two minutes to begin an upload, thirty to end it. Eight files of a
person are on their way at once, over all their parties and tabs: the page holds the
ninth and tries again by itself.

**Under 10 GB of the disk free no new music is taken** (`backend/app/core/disk.py`), of
the hosts or of a new starter set. The host is told so, the administrator reads it in
`warnings` of `/health`, and everything else works. It is the disk of docker: that of
the database and of the storage too.

**No file lies in the storage that the database does not know.** The row of a track
is there before its file. What is removed is written into `leftovers` first, then
deleted from the storage, then struck out; what the storage did not delete stays
written down, and `worker` tries again every minute. A file that does not go holds up
none of the others.

## How a track is measured

A track that is there waits for `worker`, which looks every two seconds: the parties
that are not over first, the nearest above. It takes a track for six minutes, reads the
file and has `ffmpeg` listen to all of it (`backend/app/music/measure.py`): how loud it
is, where its sound begins and ends, how long it is. The owner sees the length, or why
the track is not played: it does not play, nothing is heard in it, there is less than
five seconds of sound, the file is lost. Such a track keeps its place until it is
removed, and holds up nobody.

A worker that died leaves its track to the next one, once the six minutes are out; one
that was asked to stop gives it back at once. A file the storage does not give rests a
minute and is tried again, for ever, and those nobody has tried go before it: one bad
file, or a storage that is down, stops nobody and is no fault of a track. The log has the
first failure of a file whole, then a line a minute with their count. After an hour the
owner is told that it takes long. A file no try of which came to any end is given up
after the fifth (`jobs.py`).

`ffmpeg` runs shut in (`cage.py`): no network, no writing, nobody's memory and nobody's
environment, so much memory and time and no more, and it dies with the worker. **Where
the server does not let the worker shut it in nothing is measured, and no music of a host
is ever played**: the log of `worker` says `worker.no_cage` and names the layer. A server
needs x86-64 and Landlock: Linux 5.13 or newer with `landlock` in
`/sys/kernel/security/lsm`, and a docker whose own rules let it be asked for. One command
tells of both, a number from 1 up is well, `-1` is not:

    docker run --rm python:3.12-slim python -c "import ctypes; print(ctypes.CDLL(None).syscall(444, None, 0, 1))"

**The program `ffmpeg` is of the package `imageio-ffmpeg`**, by the lock, and nothing
tells of a hole in it by itself. New versions: `pypi.org/project/imageio-ffmpeg`, and
what is in them, the releases of `github.com/imageio/imageio-ffmpeg`; which `ffmpeg` it
is says the name of its file, `imageio_ffmpeg/binaries/ffmpeg-linux-x86_64-v9.0.2` now;
what was mended in `ffmpeg` itself: `ffmpeg.org/security.html`.
To take one: the version in `backend/pyproject.toml`, both locks by `pip-compile
--strip-extras --generate-hashes --allow-unsafe` (`--extra dev` for the second), then
`python -m pytest tests/test_measure.py tests/test_cage.py tests/test_jobs.py` in `backend/` -- the
measure reads the words `ffmpeg` prints, and these tests hold them -- and `pytest
probes/test_worker.py`, the same in the image.

## What plays next

The server says what plays, the screen plays it. The queue of a party holds every good
track once: first those not heard yet, then those that were. A track that begins goes to
the end, so the queue never runs out while there is a track. The order is of chance, and
then of tempo: as many as may be are mixed on the beat into the next, a track of no known
tempo keeps about its place, and none comes back before more than half of the others. It
is found anew when a track comes or goes, a beat grid is measured, or the queue is
shuffled; the nearest stays. The order is a function with no database
(`backend/app/queue/order.py`); it is kept and read by `store.py` beside it.

Every place has a number of one playing. The screen and the remote name it, so what is
said twice or late changes nothing. A shuffle, which has no such number, brings the
count of the shuffles before it. It mixes what was not heard, or, once everything was,
all but what sounds and the nearest.

A track enters the queue when `worker` finds it good, one of the starter set at once when
it is taken, and leaves it when it is removed;
what sounds then sounds to its end. **One that the screen cannot play is no good from
then on**, though `worker` could: remove it and upload it again. Three such refusals
running, `queue.refused` in the log of `app` with no `queue.started` between them, mean
that the screen is broken, not the files.

The `version` of a party grows when what the screen is shown changes, and only then: the
queue, the look, and the beat or the file of a track (below), of whichever of its own.

## The beat of a track

To mix two tracks on the beat the screen must know the tempo of both, where their beats
are and where a phrase begins: the grid of a track (`backend/app/grid/`). `grid` measures
it in the background, one track at a time: those of the parties that go on now by their
queue, then the starter set, once for everybody, then the parties to come. **Nothing waits
for it**: a track plays as soon as `worker` finds it good, and with no grid, or with one
that is not sure, it is mixed by the plain fade.

`ffmpeg` in its cage makes the samples, the model `beat_this` hears the beats in them, and
the formulas of the show make the grid (`judge.py`): the numbers are the show's own, held by
`backend/tests/grids.json`. A track of four minutes takes some twenty seconds of one
processor. Of a longer one than ten minutes the first ten are measured. The columns of a
track, and of a file of the set: `grid` (the fields the show reads, or `reasons` why there
is no tempo), `grid_version`, `exact`. Another `VERSION` in `judge.py` measures every track
anew by itself.

**A file Chrome cannot seek in gives way to one it can** (`exact.py` has the numbers): an mp3
or an aac with a sure grid is put into an mp4, not a frame encoded anew. The first file is
left only after the new one was read back from the storage, is what was put, plays, and is
as long; it lies there an hour more, for a screen may hold its link. The track, its `sha256`
and the page of the host stay as they were. A grid, the new file (`file_id`), `exact` and the
ends of the sound come at once, by one transaction that raises the `version` of the party.
With under 20 GB of the disk free no file is replaced: under ten hosts are refused, and `grid`
never brings it to that.

The machine takes no limits of memory and processor from compose, so `grid` takes them on
itself: one thread; a process for each track, with an end to its memory, which gives all of it
back; and the kernel kills that one first when the server has none left. **Where it cannot
measure** -- the model is not the one of this version, or `ffmpeg` cannot be shut in -- it
says so in `warnings` of `/health` and in its log (`grid.off`), and everything plays.

**The model**, `backend/model/final0.onnx`, is made of the authors' weights by
`ci/beat_model.py`, by hand; its sum is in `app/grid/model.py`, and an image with another is
not built. Nothing is downloaded by a server, and nothing is told: `onnxruntime`, which runs
it, sends its makers word of itself unless it is forbidden, so it is, and its process has no
network besides. The code and the weights are under the MIT
License (`app/grid/LICENSE.beat_this.txt`); the authors add that some of the recordings the
model was taught on are under full copyright or limited Creative Commons licenses, and leave
it to the user to judge whether that touches their case.

## How a screen is connected

The owner presses "Open the screen" on the page of the party, or copies a link for
another laptop: nobody signs in there. The link carries a pass, after `#`, where no
server and no log sees it; the page changes it for a cookie of that party's screen
(`backend/app/screens/passes.py`). A pass opens nothing else and is good until the party
is closed. All the links of a party are taken back at once, and whatever screen plays
then stops.

One screen of a party plays: the one where the show was begun last. The other is told so
and falls silent, and what it says late changes nothing.

`app` tells a screen all it needs in one stream (`backend/app/screens/stream.py`) and
looks for a change every second; the screen tells what it plays, one word after another
(`frontend/src/screen/server.ts`). Between them the line may break, and `app` may be
restarted: the sound goes on for as long as the screen has tracks, and what it had to
tell waits. A page loaded again goes on from the last second it told, after one press.

The fly that leads the party speaks by itself: it announces a track, and jokes about every
forty seconds. Its phrases are in the brand, `texts/mc/ru.txt` there, which tells its own
form; the server reads them and the screen takes them at its start, `/phrases.json`, and
chooses among them, so it speaks with no network too. While they have not come it is silent,
and the show goes on. `app` gives it only the name of a track as it may be said aloud
(`backend/app/mc/titles.py`), and whether the New Year is in season. The voice
came from `aivis-one/DJMUXES@822ef83`.

The bounds -- eight screens of a party, five words a second -- are counted in the memory
of `app`, and are right while it is one process.

## How a guest sends a track

The code on the screen leads to the bot, `<bot>?start=<code>`: the bot is of `comms`
(`TELEGRAM_BOT_URL`), the code is of the party, twelve signs of the database's own making. It is
there from the beginning of the show to the end of the party. The owner changes it on the page of
the party when strangers came by it: whoever came by the one before is asked to come anew, and
what they offered stays for the owner.

`comms` alone speaks with Telegram. `worker` asks it for what people sent, once a second
(`backend/app/guests/feed.py`), and acts on one event after another, each in a transaction of its
own with its number and the answer; so an event that comes twice, late or in a crowd does its work
once. The answers go through the Redis of `comms` (`post.py`). While `comms` is down they wait, and
nothing else does.

A track that is sent is an **offer**: three of one guest wait at a party, a file is offered once,
whoever sends it. The file stays with Telegram until the host takes it (`offers.py`). Then `comms` puts it into the storage by a link good for an hour, under a name of
its own. **That object is of the guest's making, its type too, and no link leads a browser to it**:
`worker` reads it, judges it as an upload, and writes a track of the party by itself. From there it
is a track as any other. Meanwhile it holds a place of the party and 20 MB of the host's room.

What is kept of a guest is a number of Telegram, one clean name and where they are
(`models.py`). What they write is not kept, a caption neither, and is in no log. A guest with
nothing left at a party that is not over for seven days is forgotten in a day; in seven days after
the party all of them are, with their offers (`GUESTS_KEPT`). The name of a guest is read from there
and copied nowhere: it goes with them. `comms` is told then that they
have no chat, and never to delete them: it forgets by the number of Telegram, and the same person
may be a host.

The bot does not answer each message (`say.py`): the same is said once in a minute, six things in a
minute at the most, and to a sticker, or to a word of Telegram's own that comes in the same form,
once in an hour.

## How the host decides

The host gets each track in their own chat with the bot, the file itself to listen to, with two
buttons; the same is on the page of the party (`frontend/src/PartyOffers.vue`), with nothing to
listen to. The first word under the lock of the party is the word, wherever it was said
(`offers.py`, `decide`). A button is the host's alone, by the number of Telegram of whoever pressed.

The message in the chat is one, and it changes. What it is **to say** is written with the decision,
in the table `asks`; `worker` compares that with what it says and brings the one to the other
(`asks.py`). So nobody has to send an edit from each place where something is decided, and whatever
fails on the way, the last word comes. A row is gone when there is nothing more to say. The tracks
go by the lane `bulk` of `comms`, one at a time, so a crowd of them holds back no answer to a guest.

`comms` does not say why Telegram refused a message. The same goes once more without the file; when
that is refused too, nothing more is sent, and the page tells the host to start the bot again.

A track the host took comes in third, behind those taken before it, and only comes nearer
(`backend/app/queue/order.py`): the nearest is with the screen already. While it sounds the screen
and the fly name the guest. The name is read from the offer and is not with the track.

`comms` remembers a message for 90 days and a file for 30: a track sent longer before cannot be
brought any more, and both are told.

## What the fly says

She announces each track and jokes between them, in a bubble on the screen of the party. **The
screen decides when** (`frontend/src/screen/mc/host.ts`), and it always has the ready phrases of
the brand, so nobody ever waits for a word of hers.

With the option `llm` a language model writes for her too. `worker` asks beforehand
(`backend/app/mc/host.py`): a line for the track that comes next, and one to be said over the
track that sounds (`plan.py`). The question goes through `comms`, which alone knows the model and
its keys; it is the book of the role from the brand, `texts/mc/ru.md`, and a few facts, the name of
the track among them as data. The answer is judged by code (`answer.py`): its length, its language,
coarse words, addresses, markup, a line said again, alcohol on the gentle edge. What is no good, or
does not come in thirty seconds, is thrown away, and a phrase is said. A track a guest has sent is
announced by a phrase alone: no name of a person goes out.

**Nobody listens -- nobody is asked**: the word of the screen that has the stage, every five
seconds, must tell of a place in the track that has grown.

The owner chooses on the remote how far her jokes go (`mild`, `usual`, `harsh`) and how often she
speaks; both are good for the phrases as well. The numbers -- the shares of the bold, the paces, the
prices, the limits of a party -- are in `backend/app/mc/settings.json`.

**A line is paid for when the screen has shown it**, once: a row of `interactives`, which outlives
the party and has none of its words. The place of a line is taken when it is asked for and given
back when it will not be shown, so there are never more than the limit (`lines.py`). After it, and
with no model, there are the phrases.

What became of the answers is in `details.lines` of `/health`, by days a week back: `good`, and why
the others were thrown away. Many that are `long` or `late` speak of the model.

## The texts

**Every word a person reads is in `muxes-brand`, and none is here.** To change one is a commit
there, a release of the brand and an update of the server; the README there says how, in
Russian. The product has their names: `frontend/src/texts.json`, each with its placeholders.
Of it are the type `Texts`, the check of a package in the image and that of the brand itself.
What the bot writes
is there too, `texts/comms/ru.yaml`; the machine gives it to `comms`, and `letters` of the same
`texts.json` names it. In the specs the text of a name is the name (`standin.ts`), so no word of the brand turns them
red. `ci/check_words.py` finds a Russian letter in the code.

One sentence is the product's own (`frontend/src/unread.ts`): when nothing of the brand can be
read there is nothing else to say it with. The page then asks again by itself, more and more
seldom, up to a minute. A brand that is short of a text leaves the page at work, with the name
of the text in its place: the machine only warns of such a brand. CI, here and there, refuses
it.

A new text, in this order:

1. here: its name in `frontend/src/texts.json`, and the code that shows it;
2. in the brand: the same `texts.json` in `ci/`, the text in `texts/ui/ru.json`; commit, release;
3. here: `BRAND_TAG` and `BRAND_COMMIT` in `ci.yml`; commit.

A text that is not needed any more goes the same way: the product first stops asking for it.
`frontend/nginx/package.js` has a copy in the brand as well, and goes with it: CI compares the
bytes of both.

The probes in Chrome take the words from `MUXES_BRAND`, the directory of the brand:
`python ci/clone_packages.py <dir>` prints it.

## How the evening is led

The page of a party that goes on, or is to come, has a remote: what sounds and what is
next, "Skip", "Shuffle", the look and the light of the screen, how the fly speaks, and the rehearsal of
midnight (`backend/app/remote/`, `frontend/src/PartyRemote.vue`). It is for the owner
alone. The remote asks every three seconds while somebody looks at it.

Every command says what it is about: the playing it leaves, the count of the shuffles it
saw, the number of the press. Said twice, late, or from two tabs it does one thing. None
goes to the screen by itself: it changes the party, and the stream of the screen tells
of the change, at once or when the line is back. The rehearsal alone goes past the
database, through the memory of `app`: a press that no screen has taken in ten seconds
is lost, and the remote says so; one that a line brought later than that the screen
passes by. From five minutes before the true midnight to two
minutes after it there is no rehearsal.

The names of the looks and of the lights are in `backend/app/parties/looks.json`; a test
of the frontend compares them with what the show has (`frontend/src/looks.spec.ts`).

## The starter set

Music for a host who brought none, one for all the parties. It comes as a package of the
machine, `starter`: a repository of its own at a tag the passport names, bound read-only
to `worker` at `/srv/starter`. At its start and every five minutes `worker` looks at it
(`backend/app/starter/keep.py`): checks and measures it once, lays in the storage
whatever is not there, and in one transaction makes it the set. So it comes back by itself
after a reinstall. The machine runs the same check, `validate-starter`, on every rollout,
but only warns: the set that is refused by `worker` leaves the one before it in its place.

A set is taken whole or not at all (`package.py`). What is wrong with it stands in
`warnings` of `/health`, where the Panel shows it; that there is no package at all stands
there too, as one line, and is no fault.

The files lie as `<set>/<file>`, a UUID of the set in place of a party's (`places.SET`).
A track of it in a party is a row as any other, takes a place, and says whose file it has
(`tracks.starter_id`); it is not of the person's 10 GB, and its removal touches no file. A
file that is in the set no more is kept while a party has it, then goes through
`leftovers`. **After the storage is wiped only the set of the package comes back**: tracks
of a set before it are lost with the rest of the music.

To put a set on a server:

1. the repository, `aivis-one/muxes-starter`, public, its files as below;
2. the button **starter** of this repository on its branch `main` -- green;
3. in that repository: Releases -> Draft a new release, the tag `v0.1.0`, the next one
   `v0.1.1`. A tag that was given is never moved;
4. the passport of the server, `packages`:
   `starter: { repo: "git@github.com:aivis-one/muxes-starter.git", version: 0.1.0 }`;
5. the key the Panel shows for the new repository goes to its Deploy keys, then **Update**.
   In a minute or two `/health` has no line of the set, and the page has the button.

The machine takes the whole history of the repository, so a file that was replaced goes on
taking its place on the disk of the server: some 300 MB of music are 600 on the disk and
300 more in the storage.

### Стартовый набор: как его собрать

Этот раздел -- для того, кто подбирает музыку. Программировать не нужно.

**Что лежит в репозитории набора:**

```
primer-package.yaml
starter.yaml
tracks/
  01.mp3
  02.mp3
  03.flac
```

**1. Файлы.** Кладите музыку в папку `tracks`. Называйте файлы номерами: `01.mp3`,
`02.mp3` и так далее, после `99` -- `100.mp3`. Названий и имён в имени файла быть не
должно: они пишутся в список. Подходят MP3, M4A, AAC, FLAC, WAV, OGG и OPUS, до 50 МБ
каждый, не больше 200 файлов. Лишних файлов в папке `tracks` быть не должно.

**2. Файл `primer-package.yaml`.** Скопируйте эти две строки и больше его не трогайте:

```yaml
schema: 1
contract: "1.0"
```

**3. Список `starter.yaml`.** Про каждый файл -- шесть строк. Все шесть обязательны:

| Строка | Что вписать |
|---|---|
| `file` | имя файла из папки `tracks` |
| `title` | название трека |
| `artist` | исполнитель |
| `source` | адрес страницы, откуда трек взят; начинается с `https://` |
| `license` | название лицензии, как на той странице |
| `license_url` | адрес текста лицензии; начинается с `https://` |

Готовый пример. Скопируйте и замените своим:

```yaml
tracks:
  - file: 01.mp3
    title: "Ночной проспект"
    artist: "Группа «Пример»"
    source: "https://example.com/music/night-avenue"
    license: "CC BY 4.0"
    license_url: "https://creativecommons.org/licenses/by/4.0/"

  - file: 02.mp3
    title: "1999"
    artist: "Another Example"
    source: "https://example.com/music/1999"
    license: "CC0 1.0"
    license_url: "https://creativecommons.org/publicdomain/zero/1.0/"
```

Правила простые: текст -- в кавычках; отступы -- пробелами, как в примере, не клавишей
Tab; порядок в списке -- это порядок треков на вечеринке. Если кавычка нужна внутри
текста, берите «ёлочки». Название, исполнителя, источник и лицензию увидит хозяин
вечеринки.

**4. Лицензия.** Берите трек, только если на его странице прямо написано, что его можно
использовать на публичных мероприятиях бесплатно. Нет такой строки или вы сомневаетесь --
не берите. Сохраните ссылку на страницу: она и есть `source`.

**5. Отправка файлов.** Через сайт GitHub проходят файлы до 25 МБ. Файлы больше отправляйте
программой GitHub Desktop.

**6. Проверка, до выпуска.** Откройте репозиторий `muxes` на GitHub -> **Actions** ->
слева **starter** -> **Run workflow** -> оставьте `main` -> зелёная кнопка. Через пару минут
рядом появится знак:

- зелёный -- набор годен, скажите владельцу, что его можно выпускать;
- красный -- нажмите на строку, потом на **The starter set**, потом на **Check the set**. Там
  написано, что не так и с каким файлом. Исправьте и запустите ещё раз.

Что может быть написано:

| Сообщение | Что сделать |
|---|---|
| `01.mp3: no license` | в списке не заполнена строка `license`; так же с другими строками |
| `title is not a text: put it in quotes` | поставьте кавычки вокруг названия |
| `is not an address that begins with https://` | проверьте адрес: без пробелов, начинается с `https://` |
| `there is no such file` | файла нет в папке `tracks` или номер написан иначе |
| `files in tracks/ that starter.yaml does not name` | лишний файл: впишите его в список или удалите |
| `its file is not named by a number` | переименуйте файл в номер, например `07.mp3` |
| `it is the same file as 01.mp3` | один и тот же трек лежит дважды, удалите второй |
| `nothing is heard in it`, `less than five seconds` | в файле тишина, или он слишком короткий |
| `it is not music`, `it does not play`, `it is ALAC` | файл испорчен или не того вида: сохраните его в MP3 |
| `starter.yaml: it cannot be read, line 12` | в списке ошибка возле строки 12: кавычка, отступ или двоеточие |

## How long the music is kept

Thirty days after the end of its party (`backend/app/parties/term.py`): the page says till
when. Meanwhile it takes of the ten gigabytes its owner has for all their parties. Until
then the owner may give the party new hours, and its music stays. After that the party is
closed: it is read and deleted, and not changed. `worker` removes the music every minute,
and with it the uploads that never came and the files that are left in the storage; after
a storage that was down it goes on by itself.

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

## The screen of a party

`mountScreen(element, source, texts)` (`frontend/src/screen/screen.ts`) takes the whole
window and plays the evening. What it is told and what it tells is one form, `form.ts`:
snapshots and the commands `skip` and `rehearse` come in, events go out. The source of the
server is `server.ts` (above); the probes have their own.

A track sounds a hundred seconds from its beginning and goes over into the next one in
eight. The screen itself decides when. It keeps the next three tracks whole in the memory
of the page, up to 50 MB each beside the one that sounds, and so goes on for some five
minutes with no network. A track that cannot be played is passed by and told of once.

**Two tracks go over on the beat** when the grid of each is sure and their tempos are within
6 %, a half and a double counted as the same: 32 beats together, from the border of a phrase
to the border of a phrase, the bass changing hands in the middle. The track that goes keeps
its tempo; the one that comes takes it, with its pitch as it was, and is back at its own in
twelve seconds. Then a track is left between a minute and two from its start, by the border
nearest to its hundred seconds. Any other pair fades plainly, and until the overlap begins
whatever changes only lets the prepared track go. A snapshot brings the grid with the track
(`grid`) and says which file it is of (`file`): when the server puts a better file in the
place of one, the screen keeps the old one, with its own borders, until the new one is here.
The beats of the two are within 15 ms of each other or so; why no nearer, and what that
hangs on, is said in `show/audio/logic.js`.

The light rises three times a second at the most: this is for the safety of people. The
probes count it by the picture (`frontend/probes/light.ts`), not by the code.

**Midnight of the New Year** (`midnight.ts`) comes by the server's time and by the hours of
the party's place: a snapshot says both `now` and the moment, long ahead, so neither a wrong
clock of the laptop nor a lost network moves it (`clock.ts` says how, and what a sleep of the
laptop does). The scene is from 23:59:45 to 00:01:15, with a small countdown for five minutes
before; the music goes away and comes back to the same second. Where it is follows from the
time: a page loaded again goes on, and after it has nothing to play. Meanwhile neither the look
nor the track changes, what was asked waits. `rehearse` plays it any day. The owner may switch
it off on the remote (`backend/app/remote/midnight.py`): then a snapshot has no moment, so there
is no countdown, no scene and no word of the fly about it, and the music goes on. It is switched
at any time but in the scene, which is played out. A screen with no network goes by what it was
told last. A rocket of the fireworks bursts in its turn, one turn for it and the light of the club.

The probes (`frontend/probes/`) need Chrome and the built files: `npm run build`, then
`npm run test:screen`. CI looks at every look and at every light programme, not at each
with each; `SCREEN_LIGHT=all npm run test:screen` does. The light is looked at twice, by the
beat that is heard and by the grid of a track. Of midnight it takes parts, and
`SCREEN_MIDNIGHT=all npm run test:screen -- whole` all of it in every look, for an hour and
more. `SCREEN_KEEP=<directory>` keeps the pictures and the sound.

The licenses of what is not ours lie by the code and go out with it, as `/licenses.txt`.

## What the page lets in

Every answer of the page has a Content-Security-Policy (`frontend/nginx/default.conf.template`):
it runs its own scripts, asks the API and the files of this server, and stands in no frame. What
follows for the code: no `<script>`, `<style>` or `style="..."` written in a page, no `data:`, no
address of anybody else. A style that comes with a script is put on by `src/screen/dress.ts`; to
set `element.style` is allowed. Every probe in Chrome is red of anything that breaks the policy;
`probes/test_policy.py` has a stranger try. Who may hold the page in a frame is one line there,
`$framed_by`.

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
- The measure of a track (`backend/app/music/measure.py`): the thought of `analyse`,
  From aivis-one/DJMUXES@822ef83: server/library.py; the life of the worker
  (`backend/app/worker/pulse.py`): the thought of From aivis-one/comms@a481d80:
  app/core/liveness.py. Both written anew.
- The beat of a track (`backend/app/grid/`): `judge.py` is From
  aivis-one/DJMUXES@822ef83: server/grid.py; `beats.py` is From CPJKU/beat_this@b95c8ab,
  without torch; the model is `final0` of the same authors.
- The rules of what a guest may send (`backend/app/guests/feed.py`) and the name of a guest
  (`backend/app/mc/titles.py`): the thought of `on_track` and of `first_name`, From
  aivis-one/DJMUXES@822ef83: server/bot.py and server/mc.py, written anew.
- The show, `frontend/src/screen/show/`: From aivis-one/DJMUXES@822ef83, `show/`; whose
  work it is made of is in `frontend/src/screen/CREDITS.txt`.
- The files that begin with `From inzoddwetrust/primer-panel@a8e18fe` and a
  path, and the service `redis` of `docker-compose.yml`: from there, copied once.
