<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { useClosed } from './closed'
import { giveScreen, takeScreensBack } from './parties'
import type { Texts } from './texts'

// The way to the screen of the party. Each press makes a link of its own: the server keeps
// none it could show again. Whoever has a link has the screen, and all of them are taken
// back at once.
const props = defineProps<{ apiOrigin: string; texts: Texts; party: string }>()
const emit = defineEmits<{ missing: []; out: [] }>()

const closed = useClosed()
const busy = ref(false)
const asking = ref(false)
const said = ref<'screen_copied' | 'screen_taken_back' | null>(null)
const wrong = ref(false)
const link = ref<string | null>(null) // to be copied by hand
const field = ref<HTMLInputElement | null>(null)

function anew(): void {
  said.value = null
  wrong.value = false
  link.value = null
}

function failed(why: string): void {
  if (why === 'missing') emit('missing')
  else if (why === 'out') emit('out')
  else wrong.value = true
}

async function newLink(): Promise<string | null> {
  busy.value = true
  const given = await giveScreen(props.apiOrigin, props.party)
  if (closed()) return null
  busy.value = false
  if (given.said === 'done') return `${location.origin}/screen#${given.value}`
  failed(given.said)
  return null
}

async function byHand(address: string): Promise<void> {
  link.value = address
  await nextTick()
  field.value?.select()
}

// The tab is opened by the press itself, for a browser lets no other; its address comes
// with the answer.
async function open(): Promise<void> {
  anew()
  const tab = window.open('')
  const address = await newLink()
  if (address === null) tab?.close()
  else if (tab === null) await byHand(address)
  else tab.location.replace(address)
}

// Safari may refuse to copy what came after an answer: then it is shown.
async function copy(): Promise<void> {
  anew()
  const address = await newLink()
  if (address === null) return
  try {
    await navigator.clipboard.writeText(address)
    said.value = 'screen_copied'
  } catch {
    await byHand(address)
  }
}

async function takeBack(): Promise<void> {
  anew()
  busy.value = true
  const done = await takeScreensBack(props.apiOrigin, props.party)
  busy.value = false
  asking.value = false
  if (done.said === 'done') said.value = 'screen_taken_back'
  else failed(done.said)
}
</script>

<template>
  <section class="screen" data-test="screen">
    <h3>{{ texts.screen }}</h3>
    <p>{{ texts.screen_hint }}</p>
    <button type="button" class="main" :disabled="busy" data-test="screen-open" @click="open">
      {{ texts.screen_open }}
    </button>
    <button type="button" :disabled="busy" data-test="screen-copy" @click="copy">
      {{ texts.screen_copy }}
    </button>
    <button
      v-if="!asking"
      type="button"
      :disabled="busy"
      data-test="screen-back"
      @click="asking = true"
    >
      {{ texts.screen_take_back }}
    </button>
    <div v-else role="group" data-test="screen-asking">
      <p role="alert">{{ texts.screen_take_back_ask }}</p>
      <button type="button" :disabled="busy" data-test="screen-back-yes" @click="takeBack">
        {{ texts.screen_take_back_yes }}
      </button>
      <button type="button" :disabled="busy" data-test="screen-back-no" @click="asking = false">
        {{ texts.remove_no }}
      </button>
    </div>
    <p v-if="said" role="status" data-test="screen-said">{{ texts[said] }}</p>
    <p v-if="wrong" role="alert" data-test="screen-wrong">{{ texts.screen_failed }}</p>
    <label v-if="link" data-test="screen-link">
      {{ texts.screen_by_hand }}
      <input ref="field" type="text" readonly :value="link" @focus="field?.select()" />
    </label>
  </section>
</template>

<style scoped>
.screen {
  margin-top: 2rem;
}

.screen button {
  margin: 0 0.75rem 0.75rem 0;
}
</style>
