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

// In: another's drafts go, another's page is opened anew (its `key`), and the address kept before the way to Telegram is
// opened. The API brings everybody to `/`; an address the page does not know leads
// there again. Whoever came in by another way, in another tab, is where they want to be: the
// address has served, and so has the word of a refusal.
async function entered(id: string): Promise<void> {
  dropDraftsBut(id)
  refused.value = null
  const back = takeAddress()
  if (back !== null && route.path === '/') {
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

// Signed out in another tab, out of term, or another person is in: seen when somebody
// comes back to the tab, or to its window that stood beside another one.
//
// KNOWN CEILING: until the API has answered who is in, the page is of the one before.
// 1. Mechanism: the cookie is the browser's, not the tab's. A form of Anna's sent after
//    Boris has signed in elsewhere, and before `look` is answered, makes a party of his
//    with her words. What is of a party already there is safe: it is hers, he gets 404.
// 2. Status: acknowledged by design.
// 3. Card: none yet, told in the report of MX-19.
// 4. Trigger: a party somebody did not make is found in their list, or two people are to
//    use one browser as a matter of course (a remote on a shared tablet).
// 5. Fix: every request that writes says whose page it is (the id of `/me` in a header),
//    and the API refuses another's.
// 6. Rejected: a question to `/me` before every press: it only makes the moment shorter.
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
  window.addEventListener('focus', returned)
  window.addEventListener('pageshow', shown)
  void look()
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', returned)
  window.removeEventListener('focus', returned)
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
        :key="`${who.id} ${route.path}`"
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
