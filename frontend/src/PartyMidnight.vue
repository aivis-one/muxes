<script setup lang="ts">
import { ref } from 'vue'
import { useClosed } from './closed'
import { switchMidnight } from './remote'
import type { Texts } from './texts'

// The scene of midnight, wanted or not. Nothing is asked before a press: it is undone by
// another. What is so now the remote says (`on`); a press only sends the wish and has the
// remote look again.
const props = defineProps<{ apiOrigin: string; texts: Texts; party: string; on: boolean }>()
const emit = defineEmits<{ changed: []; over: []; missing: []; out: [] }>()

const closed = useClosed()
const busy = ref(false)
const word = ref<'midnight_scene' | 'midnight_failed' | null>(null)

async function press(on: boolean): Promise<void> {
  busy.value = true
  word.value = null
  const { said, ...rest } = await switchMidnight(props.apiOrigin, props.party, on)
  if (closed()) {
    return
  }
  busy.value = false
  if (said === 'conflict') {
    emit('over')
  } else if (said === 'missing') {
    emit('missing')
  } else if (said === 'out') {
    emit('out')
  } else {
    if (said === 'failed') {
      word.value = 'midnight_failed'
    } else if ('value' in rest && rest.value.came === 'scene') {
      word.value = 'midnight_scene'
    }
    emit('changed')
  }
}
</script>

<template>
  <fieldset data-test="midnight">
    <legend>{{ texts.midnight }}</legend>
    <button
      type="button"
      :aria-pressed="on"
      :disabled="busy"
      data-test="midnight-on"
      @click="press(true)"
    >
      {{ texts.midnight_on }}
    </button>
    <button
      type="button"
      :aria-pressed="!on"
      :disabled="busy"
      data-test="midnight-off"
      @click="press(false)"
    >
      {{ texts.midnight_off }}
    </button>
    <p class="hint">{{ texts.midnight_hint }}</p>
    <p v-if="word" role="alert" data-test="midnight-word">{{ texts[word] }}</p>
  </fieldset>
</template>

<style scoped>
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

button {
  flex: 1 1 8rem;
}

button[aria-pressed='true'] {
  background: var(--color-brand-primary);
  color: var(--color-brand-on-primary);
}

p {
  flex-basis: 100%;
  margin: 0;
}
</style>
