<script setup lang="ts">
import { computed } from 'vue'
import { EDGES, PACES, type Fly } from './remote'
import type { Texts } from './texts'

// How the fly that leads the party speaks: a part of the remote. Both choices are good for
// her ready phrases too, so they are here with no model behind her; what it has written is
// counted only when there is one.
const props = defineProps<{ texts: Texts; fly: Fly; busy: boolean }>()
const emit = defineEmits<{ edge: [name: string]; pace: [name: string] }>()

const hint = computed(() => EDGES.find(([name]) => name === props.fly.edge)?.[2])
const count = computed(() => {
  const { shown, most } = props.fly
  const text = shown < most ? props.texts.mc_count : props.texts.mc_full
  return text.replace('{count}', String(shown)).replace('{most}', String(most))
})
</script>

<template>
  <div data-test="fly">
    <h4>{{ texts.mc }}</h4>
    <fieldset data-test="edges">
      <legend>{{ texts.mc_edge }}</legend>
      <button
        v-for="[name, key] in EDGES"
        :key="name"
        type="button"
        :aria-pressed="fly.edge === name"
        :disabled="busy"
        @click="emit('edge', name)"
      >
        {{ texts[key] }}
      </button>
      <p v-if="hint" class="hint" data-test="edge-hint">{{ texts[hint] }}</p>
    </fieldset>
    <fieldset data-test="paces">
      <legend>{{ texts.mc_pace }}</legend>
      <button
        v-for="[name, key] in PACES"
        :key="name"
        type="button"
        :aria-pressed="fly.pace === name"
        :disabled="busy"
        @click="emit('pace', name)"
      >
        {{ texts[key] }}
      </button>
    </fieldset>
    <p v-if="fly.model" class="hint" data-test="fly-count">{{ count }}</p>
  </div>
</template>

<style scoped>
div {
  margin-top: 2rem;
}

h4 {
  margin: 0;
}

fieldset {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  min-width: 0;
  margin: 1rem 0 0;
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
  margin: 0.5rem 0 0;
}
</style>
