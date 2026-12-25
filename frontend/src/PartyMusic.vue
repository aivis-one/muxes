<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { termInWords } from './clock'
import { useClosed } from './closed'
import {
  filled,
  flaw,
  lengthOf,
  musicOf,
  removeTrack,
  sizeOf,
  takeStarter,
  Uploads,
  type Music,
  type Stage,
  type Track,
  type Upload,
} from './music'
import type { Texts } from './texts'

// The music of a party: the files on their way, and the tracks that are there. What a
// file and its tags say is somebody's text.
//
// A track is measured after it is there, in its turn: while one waits the list is asked
// for anew every few seconds, as long as somebody looks at it.
const props = defineProps<{
  apiOrigin: string
  texts: Texts
  party: string
  over: boolean
  kept: string
}>()
const emit = defineEmits<{ over: []; missing: []; out: [] }>()

const music = shallowRef<Music | null>(null)
const failed = ref(false)
const wrong = ref(false)
const taking = ref(false)
const starterFailed = ref(false)
const lacked = ref(0)
const removing = ref(new Set<string>())
const chooser = ref<HTMLInputElement | null>(null)

const LOOK_MS = 3000
let timer: number | undefined
// The last question about the list, or change of it here: an answer to a question before
// it knows less than the page does.
let last = 0
const closed = useClosed()

const uploads = new Uploads(props.apiOrigin, props.party, {
  stored: (track, size) => {
    if (music.value !== null) {
      last += 1
      const { tracks, used } = music.value
      music.value = { ...music.value, tracks: [...tracks, track], used: used + size }
      wait()
    }
  },
  over: () => emit('over'),
  missing: () => emit('missing'),
  out: () => emit('out'),
})

const STAGES: Record<Exclude<Stage, 'refused'>, keyof Texts> = {
  waiting: 'file_waiting',
  held: 'file_at_once',
  reading: 'file_reading',
  sending: 'file_sending',
  saving: 'file_saving',
}
const said = (upload: Upload) =>
  props.texts[upload.stage === 'refused' ? (upload.wrong ?? 'file_failed') : STAGES[upload.stage]]
const named = (track: Track) => track.title || props.texts.untitled

const flawed = (track: Track) => {
  const key = flaw(track)
  return key === null ? null : props.texts[key]
}

const count = computed(() => {
  const { tracks, most } = music.value ?? { tracks: [], most: 0 }
  return filled(props.texts.music_count, { count: String(tracks.length), most: String(most) })
})
const term = computed(() => filled(props.texts.music_kept, { until: termInWords(props.kept) }))
const room = computed(() => {
  const { used, room: all } = music.value ?? { used: 0, room: 0 }
  return filled(props.texts.music_room, { used: sizeOf(used), room: sizeOf(all) })
})

function wait(): void {
  const waits = music.value?.tracks.some((each) => each.verdict === null)
  if (waits && timer === undefined && document.visibilityState === 'visible') {
    timer = window.setTimeout(look, LOOK_MS)
  }
}

async function look(): Promise<void> {
  window.clearTimeout(timer)
  timer = undefined
  failed.value = false
  const asked = (last += 1)
  const found = await musicOf(props.apiOrigin, props.party)
  if (closed() || asked !== last) {
    return // whatever came meanwhile asks again by itself
  }
  if (found.said === 'done') {
    music.value = found.value
    wait()
  } else if (found.said === 'missing') {
    emit('missing')
  } else if (found.said === 'out') {
    emit('out')
  } else {
    failed.value = true
    wait()
  }
}

// Whatever came of it the list says: another tab may have taken the set before.
async function take(): Promise<void> {
  taking.value = true
  starterFailed.value = false
  lacked.value = 0
  const given = await takeStarter(props.apiOrigin, props.party)
  if (closed()) {
    return
  }
  if (given.said === 'done') {
    lacked.value = given.value.lacked
    await look()
  } else if (given.said === 'conflict') {
    emit('over')
  } else if (given.said === 'missing') {
    emit('missing')
  } else if (given.said === 'out') {
    emit('out')
  } else {
    starterFailed.value = true
  }
  taking.value = false
}

function seen(): void {
  window.clearTimeout(timer)
  timer = undefined
  wait()
}

function add(files: FileList | null | undefined): void {
  if (music.value !== null && !props.over && files) {
    uploads.add(files, music.value.most - music.value.tracks.length - uploads.awaited)
  }
}

function chosen(): void {
  add(chooser.value?.files)
  if (chooser.value !== null) {
    chooser.value.value = '' // the same files may be chosen again
  }
}

async function remove(track: Track): Promise<void> {
  wrong.value = false
  lacked.value = 0 // there is a place now
  removing.value.add(track.id)
  const done = await removeTrack(props.apiOrigin, props.party, track.id)
  if (closed()) {
    return
  }
  removing.value.delete(track.id)
  if (done.said === 'done' || done.said === 'missing') {
    if (music.value !== null) {
      last += 1
      const tracks = music.value.tracks.filter((each) => each.id !== track.id)
      music.value = { ...music.value, tracks }
    }
    await look() // the room is of all the parties
  } else if (done.said === 'out') {
    emit('out')
  } else {
    wrong.value = true
  }
}

// The browser asks in its own words before the page is closed.
function closing(event: BeforeUnloadEvent): void {
  if (uploads.awaited > 0) {
    event.preventDefault()
  }
}
onBeforeRouteLeave(() => uploads.awaited === 0 || window.confirm(props.texts.file_leave))

onMounted(() => {
  window.addEventListener('beforeunload', closing)
  document.addEventListener('visibilitychange', seen)
  void look()
})
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', closing)
  document.removeEventListener('visibilitychange', seen)
  window.clearTimeout(timer)
  uploads.stop()
})
defineExpose({ stop: () => uploads.stop() })
</script>

<template>
  <section data-test="music" @dragover.prevent @drop.prevent="add($event.dataTransfer?.files)">
    <h3>{{ texts.music }}</h3>
    <div v-if="failed && music === null" data-test="music-failed">
      <p role="alert">{{ texts.music_failed }}</p>
      <button type="button" data-test="retry-music" @click="look">{{ texts.retry }}</button>
    </div>
    <p v-else-if="music === null" role="status">{{ texts.loading }}</p>
    <template v-else>
      <p data-test="music-count">
        {{ count }}<br />
        {{ room }}
      </p>
      <p data-test="kept">{{ term }}</p>
      <template v-if="!over">
        <input
          ref="chooser"
          type="file"
          multiple
          hidden
          accept="audio/*,.mp3,.m4a,.aac,.flac,.wav,.ogg,.opus"
          data-test="files"
          @change="chosen"
        />
        <button type="button" class="main" data-test="add-music" @click="chooser?.click()">
          {{ texts.music_add }}
        </button>
        <p class="hint">{{ texts.music_hint }}</p>
        <div v-if="music.starter !== null" class="starter" data-test="starter">
          <template v-if="music.starter > 0">
            <button type="button" :disabled="taking" data-test="take-starter" @click="take">
              {{ texts.starter_take }}
            </button>
            <p class="hint">{{ filled(texts.starter_hint, { count: String(music.starter) }) }}</p>
          </template>
          <p v-else class="hint" data-test="starter-taken">{{ texts.starter_taken }}</p>
          <p v-if="lacked > 0" role="status" data-test="starter-lacked">
            {{ filled(texts.starter_lacked, { count: String(lacked), most: String(music.most) }) }}
          </p>
          <p v-if="starterFailed" role="alert" data-test="starter-failed">
            {{ texts.starter_failed }}
          </p>
        </div>
      </template>

      <ul v-if="uploads.list.length > 0" data-test="uploads">
        <li v-for="each in uploads.list" :key="each.key" data-test="upload">
          <div>
            <bdi class="title">{{ each.name }}</bdi>
            <span :role="each.stage === 'refused' ? 'alert' : undefined" data-test="said">
              {{ said(each) }}
            </span>
            <progress v-if="each.stage === 'sending'" :value="each.part" :aria-label="each.name" />
          </div>
          <button v-if="each.again" type="button" data-test="again" @click="uploads.again(each)">
            {{ texts.retry }}
          </button>
          <button type="button" data-test="drop" @click="uploads.drop(each)">
            {{ each.stage === 'refused' ? texts.file_hide : texts.file_cancel }}
          </button>
        </li>
      </ul>

      <p v-if="wrong" role="alert" data-test="track-wrong">{{ texts.track_remove_failed }}</p>
      <p v-if="music.tracks.length === 0" data-test="no-tracks">{{ texts.no_tracks }}</p>
      <ul v-else data-test="tracks">
        <li v-for="track in music.tracks" :key="track.id" data-test="track">
          <div>
            <bdi class="title">{{ named(track) }}</bdi>
            <bdi v-if="track.artist" data-test="artist">{{ track.artist }}</bdi>
            <span v-if="track.origin" class="origin" data-test="origin">
              <a :href="track.origin.source" target="origin" rel="noopener noreferrer">{{
                texts.track_source
              }}</a>
              <a
                :href="track.origin.license_url"
                target="origin"
                rel="noopener noreferrer"
                :aria-label="`${texts.track_license}: ${track.origin.license}`"
                ><bdi>{{ track.origin.license }}</bdi></a
              >
            </span>
            <span v-if="track.verdict === null" data-test="waits">{{
              track.late ? texts.track_late : texts.track_waiting
            }}</span>
            <span v-else-if="flawed(track)" data-test="flaw">{{ flawed(track) }}</span>
          </div>
          <span v-if="track.verdict === 'ok' && track.seconds !== null" data-test="length">{{
            lengthOf(track.seconds)
          }}</span>
          <button
            type="button"
            :disabled="removing.has(track.id)"
            :aria-label="`${texts.track_remove}: ${named(track)}`"
            data-test="track-remove"
            @click="remove(track)"
          >
            {{ texts.track_remove }}
          </button>
        </li>
      </ul>
    </template>
  </section>
</template>

<style scoped>
section {
  margin-top: 2rem;
}

ul {
  margin: 1rem 0;
  padding: 0;
  list-style: none;
}

li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 0.75rem;
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--color-brand-primary);
}

li div {
  display: grid;
  flex: 1 1 10rem;
  gap: 0.25rem;
  min-width: 0;
}

.title {
  font-weight: var(--font-weight-heading);
}

progress {
  width: 100%;
  accent-color: var(--color-brand-primary);
}

.starter {
  margin-top: 1rem;
}

.starter button {
  width: 100%;
}

.origin {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1rem;
  font-size: 0.875rem;
}

.hint {
  margin: 0.5rem 0 0;
}
</style>
