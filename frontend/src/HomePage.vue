<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { refusal, signInAddress, signOut, whoIsIn, type Who } from './access'
import type { Texts } from './texts'

// The cabinet, or the way into it. There is one page yet, so whatever address it
// was opened by, it is `/`; and the word of a refused sign-in is read once: a page
// loaded again does not repeat it.
const props = defineProps<{ apiOrigin: string; texts: Texts }>()

const who = ref<Who | null>(null)
const refused = ref<keyof Texts | null>(refusal(window.location.hash))
const leaving = ref(false)
const stayed = ref(false)

// Only the last question counts: an answer to one asked before a sign-out would
// open the cabinet again.
let asked = 0

async function look(): Promise<void> {
  const mine = ++asked
  const found = await whoIsIn(props.apiOrigin)
  // A cabinet already open is not closed by a network that blinked.
  if (mine === asked && !(found.state === 'failed' && who.value?.state === 'in')) {
    who.value = found
  }
}

async function retry(): Promise<void> {
  who.value = null
  await look()
}

async function leave(): Promise<void> {
  leaving.value = true
  stayed.value = false
  if (await signOut(props.apiOrigin)) {
    asked += 1
    refused.value = null
    who.value = { state: 'out' }
  } else {
    stayed.value = true
  }
  leaving.value = false
}

// Signed out in another tab, or out of term: seen when the person comes back.
function returned(): void {
  if (document.visibilityState === 'visible') {
    void look()
  }
}

// A page the browser kept whole and shows again: what it says is old.
function shown(event: PageTransitionEvent): void {
  if (event.persisted) {
    void retry()
  }
}

onMounted(() => {
  window.history.replaceState(null, '', '/')
  document.addEventListener('visibilitychange', returned)
  window.addEventListener('pageshow', shown)
  void look()
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', returned)
  window.removeEventListener('pageshow', shown)
})
</script>

<template>
  <p v-if="who === null" role="status" data-test="loading">{{ texts.loading }}</p>

  <section v-else-if="who.state === 'failed'" data-test="failed">
    <p role="alert">{{ texts.load_failed }}</p>
    <button type="button" class="main" data-test="retry" @click="retry">{{ texts.retry }}</button>
  </section>

  <section v-else-if="who.state === 'out'" data-test="door">
    <p v-if="refused" role="alert" data-test="refusal">{{ texts[refused] }}</p>
    <p v-else>{{ texts.sign_in_lead }}</p>
    <a class="main" :href="signInAddress(apiOrigin)" data-test="sign-in">{{ texts.sign_in }}</a>
  </section>

  <section v-else data-test="cabinet">
    <div class="person">
      <h2 data-test="name">
        <bdi>{{ who.firstName ?? texts.cabinet }}</bdi>
      </h2>
      <button type="button" :disabled="leaving" data-test="sign-out" @click="leave">
        {{ texts.sign_out }}
      </button>
    </div>
    <p v-if="stayed" role="alert" data-test="stayed">{{ texts.sign_out_failed }}</p>
    <p data-test="no-parties">{{ texts.no_parties }}</p>
  </section>
</template>

<style scoped>
/* Colors and fonts come only from the theme's custom properties. */
.main,
button {
  box-sizing: border-box;
  min-height: 3rem;
  padding: 0.75rem 1.25rem;
  border: 1px solid var(--color-brand-primary);
  border-radius: 0.75rem;
  background: transparent;
  color: var(--color-link);
  font: inherit;
  font-weight: var(--font-weight-heading);
  text-align: center;
  text-decoration: none;
  cursor: pointer;
}

.main {
  display: block;
  width: 100%;
  background: var(--color-brand-primary);
  color: var(--color-brand-on-primary);
}

button:disabled {
  opacity: 0.6;
  cursor: default;
}

.person {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}

.person button {
  flex: none;
}

/* A name of any length and any script stays in its place. */
h2 {
  min-width: 0;
  margin: 0;
  font-size: 1.25rem;
  overflow-wrap: anywhere;
}
</style>
