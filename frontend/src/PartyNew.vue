<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { browserZone } from './clock'
import { useClosed } from './closed'
import { draftOf, dropDraft, keepDraft } from './kept'
import { createParty, FIELDS, type Faults, type Form } from './parties'
import PartyForm from './PartyForm.vue'
import type { Texts } from './texts'

// A new party. A press of "Create" has a name of its own, `attempt`: an answer lost
// on the way, the same press sent again finds the party made already. The form
// changed after a press is another party's: it gets another name, for under the old
// one the change would be lost.
const props = defineProps<{ apiOrigin: string; texts: Texts; person: string }>()
const emit = defineEmits<{ out: [] }>()

const path = useRoute().path
const router = useRouter()
const closed = useClosed()

const draft = draftOf(props.person, path)
const start: Form = { name: '', zone: browserZone(), starts: '', ends: '' }
for (const field of FIELDS) {
  const kept = draft?.[field]
  if (typeof kept === 'string') {
    start[field] = kept
  }
}
let form: Form = start
let pressed = typeof draft?.pressed === 'string' ? draft.pressed : null

const faults = ref<Faults>({})
const wrong = ref<keyof Texts | null>(null)
const busy = ref(false)

function changed(now: Form): void {
  form = now
  pressed = null
  keepDraft(props.person, path, form)
}

async function create(): Promise<void> {
  if (busy.value) {
    return
  }
  busy.value = true
  wrong.value = null
  pressed ??= crypto.randomUUID()
  keepDraft(props.person, path, { ...form, pressed })
  const made = await createParty(props.apiOrigin, form, pressed)
  if (closed()) {
    return
  }
  busy.value = false
  faults.value = made.said === 'faults' ? made.faults : {}
  if (made.said === 'done') {
    dropDraft(props.person, path)
    await router.replace(`/parties/${made.value.id}`)
  } else if (made.said === 'out') {
    emit('out')
  } else if (made.said !== 'faults') {
    wrong.value = made.said === 'conflict' ? 'too_many' : 'save_failed'
  }
}
</script>

<template>
  <section data-test="new">
    <RouterLink to="/">{{ texts.all_parties }}</RouterLink>
    <h2>{{ texts.new_party_title }}</h2>
    <p v-if="wrong" role="alert" data-test="wrong">{{ texts[wrong] }}</p>
    <PartyForm
      :texts="texts"
      :start="start"
      :faults="faults"
      :busy="busy"
      :submit="texts.create"
      @change="changed"
      @submit="create"
    />
  </section>
</template>
