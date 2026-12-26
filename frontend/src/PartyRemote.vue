<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { lengthOf } from './music'
import PartyFly from './PartyFly.vue'
import PartyMidnight from './PartyMidnight.vue'
import {
  LIGHTS,
  LOOKS,
  remoteOf,
  secondOf,
  tell,
  type Command,
  type Remote,
  type Turn,
  type Word,
} from './remote'
import type { Texts } from './texts'

// The remote of a party: the evening is led from a telephone, with one hand. While somebody
// looks at it, it is asked for every three seconds; between, the time goes on by itself.
//
// A press on "Skip" asks nothing, and the button is silent until the screen has gone on.
// The rehearsal does ask: it stops the music.
const props = defineProps<{ apiOrigin: string; texts: Texts; party: string }>()
const emit = defineEmits<{ over: []; missing: []; out: [] }>()

const LOOK_MS = 3000
const TICK_MS = 1000

const remote = shallowRef<Remote | null>(null)
const failed = ref(false) // the last question had no answer
const wrong = ref(false) // the last command had none
const word = ref<keyof Texts | null>(null) // what came of the last command
const busy = ref<string | null>(null)
const asking = ref(false)
const since = ref(0) // seconds from the answer

let came = 0
let timer: number | undefined
let ticking: number | undefined
// The last question or command: an answer to one before it knows less than the page does.
let last = 0
let open = true // until the page is closed (./closed.ts), or there is nothing to lead
// The press that is not answered yet: sent again, it is the same one.
let press: string | null = null

const NOTES: Partial<Record<Word, keyof Texts>> = {
  nothing_next: 'remote_nothing_next',
  nothing_to_mix: 'remote_nothing_to_mix',
}

const named = (turn: Turn) => turn.title || props.texts.untitled
const time = computed(() => {
  const second = secondOf(remote.value?.playing ?? null, since.value)
  return second === null ? null : lengthOf(Math.floor(second))
})
const screen = computed(() => {
  const words = { none: 'remote_none', open: 'remote_open', on: 'remote_on' } as const
  return props.texts[words[remote.value?.screen ?? 'none']]
})
const skipText = computed(() => {
  const { texts } = props
  if (!remote.value?.skipping) {
    return texts.remote_skip
  }
  return remote.value.scene ? texts.remote_after_scene : texts.remote_skipping
})
// One track alone goes on from its beginning.
const alone = computed(() => {
  const { playing, next } = remote.value ?? { playing: null, next: [] }
  return playing !== null && next.length === 1 && next[0]?.track === playing.track
})
const rehearsal = computed((): { text: string; can: boolean } => {
  const { texts } = props
  const now = remote.value
  if (now === null || now.screen === 'none') {
    return { text: texts.rehearse_none, can: false }
  }
  if (now.screen === 'open') {
    return { text: texts.rehearse_open, can: false }
  }
  if (now.rehearsal === 'waiting') {
    return { text: texts.rehearse_waiting, can: false }
  }
  if (now.rehearsal === 'on') {
    return { text: texts.rehearse_on, can: false }
  }
  if (now.midnight) {
    return { text: texts.rehearse_midnight, can: false }
  }
  return { text: now.rehearsal === 'lost' ? texts.rehearse_lost : texts.rehearse_hint, can: true }
})

function put(value: Remote): void {
  remote.value = value
  came = Date.now()
  since.value = 0
}

function wait(): void {
  window.clearTimeout(timer)
  timer = undefined
  if (open && document.visibilityState === 'visible') {
    timer = window.setTimeout(look, LOOK_MS)
  }
}

// Every way an answer has of saying that there is nothing to lead any more.
function ended(said: 'conflict' | 'missing' | 'out'): void {
  open = false
  if (said === 'conflict') {
    emit('over')
  } else if (said === 'missing') {
    emit('missing')
  } else {
    emit('out')
  }
}

async function look(): Promise<void> {
  const asked = (last += 1)
  const found = await remoteOf(props.apiOrigin, props.party)
  if (!open || asked !== last) {
    return // whatever came meanwhile asks again by itself
  }
  failed.value = found.said === 'failed'
  if (found.said === 'done') {
    put(found.value)
  } else if (found.said !== 'failed') {
    ended(found.said)
    return
  }
  wait()
}

async function command(name: string, given: Command): Promise<boolean> {
  busy.value = name
  wrong.value = false
  word.value = null
  const asked = (last += 1)
  window.clearTimeout(timer)
  const answer = await tell(props.apiOrigin, props.party, given)
  if (!open) {
    return false
  }
  busy.value = null
  if (answer.said === 'done') {
    failed.value = false
    word.value = NOTES[answer.value.word] ?? null
    if (asked === last) {
      put(answer.value.remote)
    }
  } else if (answer.said === 'failed') {
    wrong.value = true
  } else {
    ended(answer.said)
    return false
  }
  if (asked === last) {
    if (answer.said === 'done') {
      wait()
    } else {
      void look() // it may have come, and the answer was lost
    }
  }
  return answer.said === 'done'
}

function skip(): void {
  const playing = remote.value?.playing
  if (playing) {
    void command('skip', { name: 'skip', play: playing.play })
  }
}

async function shuffle(): Promise<void> {
  if (remote.value !== null) {
    const done = await command('shuffle', { name: 'shuffle', mix: remote.value.mix })
    if (done && word.value === null) {
      word.value = 'remote_shuffled'
    }
  }
}

async function rehearse(): Promise<void> {
  asking.value = false
  press ??= crypto.randomUUID()
  if (await command('rehearse', { name: 'rehearse', id: press })) {
    press = null
  }
}

function seen(): void {
  if (document.visibilityState === 'visible') {
    void look()
  } else {
    window.clearTimeout(timer)
  }
}

onMounted(() => {
  document.addEventListener('visibilitychange', seen)
  ticking = window.setInterval(() => (since.value = (Date.now() - came) / 1000), TICK_MS)
  void look()
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', seen)
  open = false
  window.clearTimeout(timer)
  window.clearInterval(ticking)
})
</script>

<template>
  <section data-test="remote">
    <h3>{{ texts.remote }}</h3>
    <div v-if="failed && remote === null" data-test="remote-failed">
      <p role="alert">{{ texts.remote_failed }}</p>
      <button type="button" data-test="retry-remote" @click="look">{{ texts.retry }}</button>
    </div>
    <p v-else-if="remote === null" role="status">{{ texts.loading }}</p>
    <template v-else>
      <p :class="['screen', remote.screen]" role="status" data-test="remote-screen">{{ screen }}</p>
      <p v-if="failed" role="status" data-test="remote-lost">{{ texts.remote_lost }}</p>

      <div class="now" data-test="now">
        <template v-if="remote.playing">
          <p class="label">{{ texts.screen_now }}</p>
          <p class="track">
            <bdi class="title" data-test="now-title">{{ named(remote.playing) }}</bdi>
            <bdi v-if="remote.playing.artist" data-test="now-artist">{{
              remote.playing.artist
            }}</bdi>
          </p>
          <p v-if="time" class="time" data-test="now-time">{{ time }}</p>
        </template>
        <p v-else data-test="quiet">{{ texts.remote_quiet }}</p>
      </div>

      <button
        type="button"
        class="main"
        :disabled="remote.playing === null || remote.skipping || busy === 'skip'"
        data-test="skip"
        @click="skip"
      >
        {{ skipText }}
      </button>
      <p v-if="alone" class="hint" data-test="alone">{{ texts.remote_alone }}</p>
      <p v-if="word" role="status" data-test="word">{{ texts[word] }}</p>
      <p v-if="wrong" role="alert" data-test="command-wrong">{{ texts.remote_wrong }}</p>

      <template v-if="remote.next.length > 0">
        <p class="label">{{ texts.screen_next }}</p>
        <ol data-test="next">
          <li v-for="turn in remote.next" :key="turn.play">
            <bdi class="title">{{ named(turn) }}</bdi>
            <bdi v-if="turn.artist">{{ turn.artist }}</bdi>
          </li>
        </ol>
      </template>
      <button
        type="button"
        :disabled="remote.next.length === 0 || busy === 'shuffle'"
        data-test="shuffle"
        @click="shuffle"
      >
        {{ texts.remote_shuffle }}
      </button>

      <fieldset data-test="looks">
        <legend>{{ texts.remote_look }}</legend>
        <button
          v-for="[name, key] in LOOKS"
          :key="name"
          type="button"
          :aria-pressed="remote.look === name"
          :disabled="busy === 'look'"
          @click="command('look', { name: 'look', look: name })"
        >
          {{ texts[key] }}
        </button>
      </fieldset>
      <fieldset data-test="lights">
        <legend>{{ texts.remote_light }}</legend>
        <button
          v-for="[name, key] in LIGHTS"
          :key="name"
          type="button"
          :aria-pressed="remote.light === name"
          :disabled="busy === 'look'"
          @click="command('look', { name: 'look', light: name })"
        >
          {{ texts[key] }}
        </button>
        <p class="hint">{{ texts.remote_light_hint }}</p>
      </fieldset>

      <PartyFly
        :texts="texts"
        :fly="remote.mc"
        :busy="busy === 'mc'"
        @edge="(edge) => command('mc', { name: 'mc', edge })"
        @pace="(pace) => command('mc', { name: 'mc', pace })"
      />
      <PartyMidnight
        v-if="remote.midnight_on !== null"
        :api-origin="apiOrigin"
        :texts="texts"
        :party="party"
        :on="remote.midnight_on"
        @changed="look"
        @over="ended('conflict')"
        @missing="ended('missing')"
        @out="ended('out')"
      />

      <div class="rehearsal" data-test="rehearsal">
        <div v-if="asking && rehearsal.can" role="group" data-test="rehearse-asking">
          <p role="alert">{{ texts.rehearse_ask }}</p>
          <button type="button" data-test="rehearse-yes" @click="rehearse">
            {{ texts.rehearse_yes }}
          </button>
          <button type="button" data-test="rehearse-no" @click="asking = false">
            {{ texts.rehearse_no }}
          </button>
        </div>
        <button
          v-else
          type="button"
          :disabled="!rehearsal.can || busy === 'rehearse'"
          data-test="rehearse"
          @click="asking = true"
        >
          {{ texts.rehearse }}
        </button>
        <p class="hint" role="status" data-test="rehearse-said">{{ rehearsal.text }}</p>
      </div>
    </template>
  </section>
</template>

<style scoped>
section {
  margin: 1.5rem 0 2rem;
}

p {
  margin: 0.5rem 0;
}

section > button {
  width: 100%;
  margin-top: 0.75rem;
}

.screen::before {
  content: '';
  display: inline-block;
  width: 0.75rem;
  height: 0.75rem;
  margin-right: 0.5rem;
  border: 2px solid var(--color-brand-primary);
  border-radius: 50%;
}

.screen.on::before {
  background: var(--color-brand-primary);
}

.now {
  min-height: 6.5rem;
}

.label {
  margin-bottom: 0;
  font-size: 0.875rem;
}

.track,
li {
  display: grid;
  gap: 0.25rem;
}

.title {
  font-weight: var(--font-weight-heading);
}

.now .title {
  font-size: 1.25rem;
}

.time {
  font-variant-numeric: tabular-nums;
}

ol {
  margin: 0.25rem 0 0;
  padding: 0;
  list-style: none;
}

li {
  padding: 0.5rem 0;
  border-bottom: 1px solid var(--color-brand-primary);
}

fieldset {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  min-width: 0;
  margin: 1.5rem 0 0;
  padding: 0;
  border: 0;
}

legend {
  padding: 0 0 0.5rem;
  font-weight: var(--font-weight-heading);
}

fieldset button {
  flex: 1 1 8rem;
}

fieldset button[aria-pressed='true'] {
  background: var(--color-brand-primary);
  color: var(--color-brand-on-primary);
}

fieldset .hint {
  flex-basis: 100%;
}

.rehearsal {
  margin-top: 2rem;
}

.rehearsal button {
  margin: 0 0.75rem 0.5rem 0;
}
</style>
