<script setup lang="ts">
import { ref } from 'vue'
import { useClosed } from './closed'
import { changeCode } from './parties'
import type { Texts } from './texts'

// The guests of the party. The code that brings them stands on the screen, and there it
// changes by itself; here it may be changed when strangers came by it.
const props = defineProps<{ apiOrigin: string; texts: Texts; party: string }>()
const emit = defineEmits<{ over: []; missing: []; out: [] }>()

const closed = useClosed()
const busy = ref(false)
const asking = ref(false)
const said = ref<'guests_code_changed' | 'guests_code_failed' | null>(null)

function ask(): void {
  said.value = null
  asking.value = true
}

async function change(): Promise<void> {
  busy.value = true
  const done = await changeCode(props.apiOrigin, props.party)
  if (closed()) return
  busy.value = false
  asking.value = false
  if (done.said === 'missing') emit('missing')
  else if (done.said === 'out') emit('out')
  else if (done.said === 'conflict') emit('over')
  else said.value = done.said === 'done' ? 'guests_code_changed' : 'guests_code_failed'
}
</script>

<template>
  <section class="guests" data-test="guests">
    <h3>{{ texts.guests }}</h3>
    <p>{{ texts.guests_hint }}</p>
    <button v-if="!asking" type="button" data-test="code" @click="ask">
      {{ texts.guests_code }}
    </button>
    <div v-else role="group" data-test="code-asking">
      <p role="alert">{{ texts.guests_code_ask }}</p>
      <button type="button" :disabled="busy" data-test="code-yes" @click="change">
        {{ texts.guests_code_yes }}
      </button>
      <button type="button" :disabled="busy" data-test="code-no" @click="asking = false">
        {{ texts.remove_no }}
      </button>
    </div>
    <p v-if="said" :role="said === 'guests_code_failed' ? 'alert' : 'status'" data-test="code-said">
      {{ texts[said] }}
    </p>
  </section>
</template>

<style scoped>
.guests {
  margin-top: 2rem;
}

.guests button {
  margin: 0 0.75rem 0.75rem 0;
}
</style>
