<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { clockInWords, zoneLabel } from './clock'
import { useClosed } from './closed'
import { draftOf, dropDraft, keepDraft } from './kept'
import {
  changeParty,
  FIELDS,
  oneParty,
  removeParty,
  type Faults,
  type Form,
  type Party,
} from './parties'
import PartyForm from './PartyForm.vue'
import PartyGuests from './PartyGuests.vue'
import PartyMusic from './PartyMusic.vue'
import PartyOffers from './PartyOffers.vue'
import PartyRemote from './PartyRemote.vue'
import PartyScreen from './PartyScreen.vue'
import type { Texts } from './texts'

// One party: its form, its screen, its music, and the way to delete it. One that is over comes
// again with new hours; one whose music is gone is only read and deleted. Of two tabs that change one the last stands.
const props = defineProps<{ apiOrigin: string; texts: Texts; person: string; id: string }>()
const emit = defineEmits<{ out: [] }>()

const path = useRoute().path
const router = useRouter()
const closed = useClosed()

const party = shallowRef<Party | null>(null)
const state = ref<'loading' | 'failed' | 'missing' | 'here'>('loading')
const start = shallowRef<Form | null>(null)
const faults = ref<Faults>({})
const wrong = ref<keyof Texts | null>(null)
const saved = ref(false)
const busy = ref(false)
const asking = ref(false)
const checking = ref(false)
const music = ref<InstanceType<typeof PartyMusic> | null>(null)

let form: Form | null = null

// Only the last question about the party counts, and none asked before it was changed here.
let asked = 0

// No such party: nothing to come back to.
function gone(): void {
  music.value?.stop()
  dropDraft(props.person, path)
  state.value = 'missing'
}

async function look(): Promise<void> {
  state.value = 'loading'
  const found = await oneParty(props.apiOrigin, props.id)
  if (closed()) {
    return
  }
  if (found.said === 'done') {
    const { name, zone, starts, ends } = found.value
    const entered: Form = { name, zone, starts, ends }
    const draft = draftOf(props.person, path)
    for (const field of FIELDS) {
      const kept = draft?.[field]
      if (typeof kept === 'string') {
        entered[field] = kept
      }
    }
    party.value = found.value
    if (found.value.state === 'closed') {
      dropDraft(props.person, path)
    }
    form = start.value = entered
    state.value = 'here'
  } else if (found.said === 'missing') {
    gone()
  } else if (found.said === 'out') {
    emit('out')
  } else {
    state.value = 'failed'
  }
}

// The party as it is now, elsewhere changed or begun; the form is left as it is.
async function fresh(): Promise<'done' | 'missing' | 'out' | 'failed' | 'old'> {
  const mine = ++asked
  const found = await oneParty(props.apiOrigin, props.id)
  if (closed() || mine !== asked) {
    return 'old'
  }
  if (found.said === 'done') {
    party.value = found.value
    if (found.value.state === 'closed') {
      dropDraft(props.person, path)
    }
    return 'done'
  }
  if (found.said === 'out') {
    emit('out')
    return 'out'
  }
  return found.said === 'missing' ? 'missing' : 'failed'
}

// What is to be deleted is asked about until the answer is of now.
async function sure(): ReturnType<typeof fresh> {
  let said = await fresh()
  while (said === 'old' && !closed()) {
    said = await fresh()
  }
  return said
}

// Somebody comes back to the tab, or to its window that stood beside another one: the party
// may have begun, or be no more. A network that blinked changes nothing.
async function returned(): Promise<void> {
  if (document.visibilityState !== 'visible' || state.value !== 'here') {
    return
  }
  if (!busy.value && !checking.value && (await fresh()) === 'missing') {
    gone()
  }
}

function changed(now: Form): void {
  form = now
  saved.value = false
  keepDraft(props.person, path, now)
}

async function save(): Promise<void> {
  if (busy.value || form === null) {
    return
  }
  busy.value = true
  asked += 1
  wrong.value = null
  saved.value = false
  const done = await changeParty(props.apiOrigin, props.id, form)
  if (closed()) {
    return
  }
  // Too many, or this one has closed while the page was open: the party itself says.
  const now = done.said === 'conflict' ? await oneParty(props.apiOrigin, props.id) : null
  if (closed()) {
    return
  }
  busy.value = false
  asked += 1
  faults.value = done.said === 'faults' ? done.faults : {}
  if (now?.said === 'done' && now.value.state === 'closed') {
    party.value = now.value
    dropDraft(props.person, path)
  } else if (done.said === 'done') {
    party.value = done.value
    dropDraft(props.person, path)
    saved.value = true
  } else if (done.said === 'missing') {
    gone()
  } else if (done.said === 'out') {
    emit('out')
  } else if (done.said === 'conflict') {
    wrong.value = 'too_many_again'
  } else if (done.said === 'failed') {
    wrong.value = 'save_failed'
  }
}

// A place for a file was refused: it ended while the page was open.
function over(): void {
  asked += 1
  if (party.value !== null) {
    party.value = { ...party.value, state: 'ended' }
  }
}

// The question is about the party as it is: one that is going on has a sentence of its own.
async function ask(): Promise<void> {
  checking.value = true
  wrong.value = null
  const said = await sure()
  if (closed()) {
    return
  }
  checking.value = false
  if (said === 'missing') {
    gone()
  } else if (said === 'done') {
    asking.value = true
  } else if (said === 'failed') {
    wrong.value = 'remove_failed'
  }
}

async function remove(): Promise<void> {
  const known = party.value?.state === 'live'
  busy.value = true
  wrong.value = null
  const said = await sure()
  if (closed()) {
    return
  }
  if (said === 'done' && party.value?.state === 'live' && !known) {
    busy.value = false // it has begun since: the question is another one now
    return
  }
  const done = said === 'done' ? await removeParty(props.apiOrigin, props.id) : { said }
  if (closed()) {
    return
  }
  busy.value = false
  asking.value = false
  if (done.said === 'done' || done.said === 'missing') {
    dropDraft(props.person, path)
    music.value?.stop() // nothing to ask about: the party is no more
    await router.replace('/')
  } else if (done.said === 'out') {
    emit('out')
  } else {
    wrong.value = 'remove_failed'
  }
}

onMounted(() => {
  document.addEventListener('visibilitychange', returned)
  window.addEventListener('focus', returned)
  void look()
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', returned)
  window.removeEventListener('focus', returned)
})
</script>

<template>
  <section data-test="party-page">
    <RouterLink to="/">{{ texts.all_parties }}</RouterLink>
    <p v-if="state === 'loading'" role="status">{{ texts.loading }}</p>
    <h2 v-else-if="state === 'missing'" data-test="missing">{{ texts.party_missing }}</h2>
    <div v-else-if="state === 'failed'" data-test="party-failed">
      <p role="alert">{{ texts.party_failed }}</p>
      <button type="button" data-test="retry-party" @click="look">{{ texts.retry }}</button>
    </div>
    <template v-else-if="party !== null && start !== null">
      <h2>
        <bdi data-test="party-name">{{ party.name }}</bdi>
      </h2>
      <p data-test="state">{{ texts[party.state] }}</p>
      <p v-if="wrong" role="alert" data-test="wrong">{{ texts[wrong] }}</p>
      <p v-if="party.state === 'ended'" data-test="over">{{ texts.party_again }}</p>
      <template v-if="party.state === 'closed'">
        <p data-test="hours">
          {{ clockInWords(party.starts) }} — {{ clockInWords(party.ends) }}<br />
          {{ zoneLabel(party.zone, texts) }}
        </p>
        <p data-test="music-gone">{{ texts.music_gone }}</p>
      </template>
      <PartyRemote
        v-if="party.state === 'upcoming' || party.state === 'live'"
        :api-origin="apiOrigin"
        :texts="texts"
        :party="party.id"
        @over="over"
        @missing="gone"
        @out="emit('out')"
      />
      <PartyOffers
        v-if="party.state === 'upcoming' || party.state === 'live'"
        :api-origin="apiOrigin"
        :texts="texts"
        :party="party.id"
        @over="over"
        @missing="gone"
        @out="emit('out')"
      />
      <PartyForm
        v-if="party.state !== 'closed'"
        :texts="texts"
        :start="start"
        :faults="faults"
        :busy="busy"
        :submit="texts.save"
        @change="changed"
        @submit="save"
      />
      <p v-if="saved" role="status" data-test="saved">{{ texts.saved }}</p>
      <PartyScreen
        v-if="party.state !== 'closed'"
        :api-origin="apiOrigin"
        :texts="texts"
        :party="party.id"
        @missing="gone"
        @out="emit('out')"
      />
      <PartyGuests
        v-if="party.state === 'upcoming' || party.state === 'live'"
        :api-origin="apiOrigin"
        :texts="texts"
        :party="party.id"
        @over="over"
        @missing="gone"
        @out="emit('out')"
      />
      <PartyMusic
        v-if="party.state !== 'closed'"
        ref="music"
        :api-origin="apiOrigin"
        :texts="texts"
        :party="party.id"
        :over="party.state === 'ended'"
        :kept="party.kept"
        @over="over"
        @missing="gone"
        @out="emit('out')"
      />
      <div v-if="asking" class="remove" role="group" data-test="asking">
        <p role="alert">
          {{ party.state === 'live' ? texts.remove_ask_live : texts.remove_ask }}
        </p>
        <button type="button" :disabled="busy" data-test="remove-yes" @click="remove">
          {{ texts.remove_yes }}
        </button>
        <button type="button" :disabled="busy" data-test="remove-no" @click="asking = false">
          {{ texts.remove_no }}
        </button>
      </div>
      <button
        v-else
        type="button"
        class="remove"
        :disabled="busy || checking"
        data-test="remove"
        @click="ask"
      >
        {{ texts.remove }}
      </button>
    </template>
  </section>
</template>

<style scoped>
.remove {
  margin-top: 2rem;
}

.remove button {
  margin: 0 0.75rem 0.75rem 0;
}
</style>
