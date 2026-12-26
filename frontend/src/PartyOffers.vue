<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { filled, lengthOf } from './music'
import { decide, offersOf, takeOffers, type Offer, type Offers, type Word } from './offers'
import type { Said } from './remote'
import type { Texts } from './texts'

// The tracks the guests offer, right under the remote: the host leads the evening and decides
// here too, or in the chat with the bot, where a track may be listened to. While somebody
// looks at it, it is asked for every three seconds.
const props = defineProps<{ apiOrigin: string; texts: Texts; party: string }>()
const emit = defineEmits<{ over: []; missing: []; out: [] }>()

const LOOK_MS = 3000

const offers = shallowRef<Offers | null>(null)
const failed = ref(false) // the last question had no answer
const said = ref<{ key: keyof Texts; wrong: boolean } | null>(null) // of the last word
const busy = ref(false)

let timer: number | undefined
// The last question or word: an answer to one before it knows less than the page does.
let last = 0
let open = true

const WORDS: Partial<Record<Word, keyof Texts>> = { passed: 'offer_done' }
const WHY: Record<string, keyof Texts> = {
  again: 'offer_again',
  too_many: 'offer_full',
  no_room: 'offer_no_room',
  no_disk: 'offer_no_disk',
}

const named = ({ artist, title }: Offer) =>
  [artist, title].filter((each) => each !== '').join(' — ') || props.texts.untitled
const guestOf = ({ guest }: Offer) =>
  filled(props.texts.offer_guest, { guest: guest || props.texts.guest_unnamed })

function whyOf({ coming, why }: Offer): string | null {
  if (coming) return props.texts.offer_loading
  const key = why === null ? undefined : WHY[why]
  return key ? filled(props.texts[key], { most: String(offers.value?.most ?? '') }) : null
}

function wait(): void {
  window.clearTimeout(timer)
  timer = undefined
  if (open && document.visibilityState === 'visible') timer = window.setTimeout(look, LOOK_MS)
}

function ended(how: 'conflict' | 'missing' | 'out'): void {
  open = false
  if (how === 'conflict') emit('over')
  else if (how === 'missing') emit('missing')
  else emit('out')
}

async function look(): Promise<void> {
  const asked = (last += 1)
  const found = await offersOf(props.apiOrigin, props.party)
  if (!open || asked !== last) return
  failed.value = found.said === 'failed'
  if (found.said === 'done') offers.value = found.value
  else if (found.said !== 'failed') return ended(found.said)
  wait()
}

// What came of a word that was sent; null when it had no answer to use.
async function answered<T>(sent: Promise<Said<T>>): Promise<T | null> {
  busy.value = true
  said.value = null
  const asked = (last += 1)
  window.clearTimeout(timer)
  const answer = await sent
  if (!open) return null
  busy.value = false
  if (answer.said === 'done') {
    failed.value = false
    if (asked === last) wait()
    return answer.value
  }
  if (answer.said === 'conflict' || answer.said === 'out') {
    ended(answer.said)
    return null
  }
  // no such offer any more, or no answer: it may have come all the same
  if (answer.said === 'failed') said.value = { key: 'offer_wrong', wrong: true }
  void look()
  return null
}

async function word(offer: Offer, yes: boolean): Promise<void> {
  const done = await answered(decide(props.apiOrigin, props.party, offer.id, yes))
  if (done === null) return
  offers.value = done.offers
  const key = done.word === 'done' ? (yes ? 'offer_taken' : 'offer_declined') : WORDS[done.word]
  if (key) said.value = { key, wrong: false }
}

async function take(takes: boolean): Promise<void> {
  const done = await answered(takeOffers(props.apiOrigin, props.party, takes))
  if (done !== null) offers.value = done
}

function seen(): void {
  if (document.visibilityState === 'visible') void look()
  else window.clearTimeout(timer)
}

onMounted(() => {
  document.addEventListener('visibilitychange', seen)
  void look()
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', seen)
  open = false
  window.clearTimeout(timer)
})
</script>

<template>
  <section data-test="offers">
    <h3>{{ texts.offers }}</h3>
    <p>{{ texts.offers_hint }}</p>
    <p v-if="failed" role="status" data-test="offers-failed">{{ texts.offers_failed }}</p>
    <p v-else-if="offers === null" role="status">{{ texts.loading }}</p>
    <template v-if="offers !== null">
      <p v-if="offers.bot !== 'on'" class="bot" data-test="bot">
        {{ offers.bot === 'off' ? texts.bot_off : texts.bot_failed }}
        <a :href="offers.link">{{ texts.bot_open }}</a>
      </p>
      <p v-if="offers.offers.length === 0" data-test="offers-empty">{{ texts.offers_empty }}</p>
      <ul v-else data-test="offered">
        <li v-for="offer in offers.offers" :key="offer.id" data-test="offer">
          <p class="track">
            <bdi>{{ named(offer) }}</bdi>
            <span v-if="offer.seconds" class="hint">{{ lengthOf(offer.seconds) }}</span>
          </p>
          <p class="hint">
            <bdi>{{ guestOf(offer) }}</bdi>
          </p>
          <p v-if="whyOf(offer)" role="status" data-test="offer-why">{{ whyOf(offer) }}</p>
          <div v-if="!offer.coming" class="both">
            <button type="button" :disabled="busy" data-test="yes" @click="word(offer, true)">
              {{ texts.offer_play }}
            </button>
            <button type="button" :disabled="busy" data-test="no" @click="word(offer, false)">
              {{ texts.offer_no }}
            </button>
          </div>
        </li>
      </ul>
      <p v-if="said" :role="said.wrong ? 'alert' : 'status'" data-test="offer-said">
        {{ texts[said.key] }}
      </p>
      <p v-if="!offers.takes" data-test="offers-stopped">{{ texts.offers_stopped }}</p>
      <button type="button" :disabled="busy" data-test="takes" @click="take(!offers.takes)">
        {{ offers.takes ? texts.offers_stop : texts.offers_start }}
      </button>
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

ul {
  list-style: none;
  margin: 0;
  padding: 0;
}

li {
  padding: 0.75rem 0;
  border-top: 1px solid var(--color-brand-primary);
}

.track {
  display: flex;
  gap: 0.75rem;
  justify-content: space-between;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.both {
  display: flex;
  gap: 0.75rem;
}

.both button {
  flex: 1;
}
</style>
