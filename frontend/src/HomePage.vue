<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import { refusal, signInAddress, signOut, whoIsIn, type Who } from './access'
import { dropDraftsBut, keepAddress, takeAddress } from './kept'
import type { Texts } from './texts'

// The cabinet, or the way into it, whatever the address: signed out, a person sees
// the door where they are, and comes back there from Telegram. The word of a refused
// sign-in is read once: a page loaded again does not repeat it.
const props = defineProps<{ apiOrigin: string; texts: Texts }>()

const route = useRoute()
const router = useRouter()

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
    if (found.state === 'in') {
      await entered(found.id)
    }
    who.value = found
  }
}

// In: another's drafts go, and the address kept before the way to Telegram is
// opened. The API brings everybody to `/`; an address the page does not know leads
// there again.
async function entered(id: string): Promise<void> {
  dropDraftsBut(id)
  const back = route.path === '/' ? takeAddress() : null
  if (back !== null) {
    await router.replace(back)
  }
}

function toTelegram(): void {
  if (route.path !== '/') {
    keepAddress(route.path)
  }
}

// The API told a page that nobody is in: out of term, or signed out elsewhere.
function out(): void {
  asked += 1
  who.value = { state: 'out' }
}

async function retry(): Promise<void> {
  who.value = null
  await look()
}

async function leave(): Promise<void> {
  leaving.value = true
  stayed.value = false
  if (await signOut(props.apiOrigin)) {
    dropDraftsBut(null)
    refused.value = null
    out() // the page is closed first: it would ask about its uploads
    await router.replace('/')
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
  if (route.hash !== '') {
    void router.replace(route.path)
  }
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
    <a class="main" :href="signInAddress(apiOrigin)" data-test="sign-in" @click="toTelegram">
      {{ texts.sign_in }}
    </a>
  </section>

  <section v-else data-test="cabinet">
    <div class="person">
      <p class="name" data-test="name">
        <bdi>{{ who.firstName ?? texts.cabinet }}</bdi>
      </p>
      <button type="button" :disabled="leaving" data-test="sign-out" @click="leave">
        {{ texts.sign_out }}
      </button>
    </div>
    <p v-if="stayed" role="alert" data-test="stayed">{{ texts.sign_out_failed }}</p>
    <RouterView v-slot="{ Component }">
      <component
        :is="Component"
        :key="route.path"
        :api-origin="apiOrigin"
        :texts="texts"
        :person="who.id"
        @out="out"
      />
    </RouterView>
  </section>
</template>

<style scoped>
/* Colors and fonts come only from the theme's custom properties. */
.person {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}

.person button {
  flex: none;
}

.name {
  min-width: 0;
  font-weight: var(--font-weight-heading);
}
</style>
