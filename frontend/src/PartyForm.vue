<script setup lang="ts">
import { nextTick, reactive, ref, useId, watch } from 'vue'
import { zones } from './clock'
import { FIELDS, type Faults, type Field, type Form } from './parties'
import type { Texts } from './texts'

// The fields of a party. It judges nothing: what is wrong the API says, and the
// sentence stands at its field. What is entered stays, whatever comes back.
const props = defineProps<{
  texts: Texts
  start: Form
  faults: Faults
  busy: boolean
  submit: string
}>()
const emit = defineEmits<{ change: [form: Form]; submit: [form: Form] }>()

const form = reactive<Form>({ ...props.start })
const offered = zones(form.zone, props.texts)
const id = useId()
const root = ref<HTMLFormElement | null>(null)

const said = (field: Field) => {
  const key = props.faults[field]
  return key === undefined ? null : props.texts[key]
}
// What ties a field to its sentence for whoever does not see the page.
const tied = (field: Field) => ({
  id: `${id}-${field}`,
  name: field,
  'aria-invalid': said(field) !== null,
  'aria-describedby': said(field) === null ? undefined : `${id}-${field}-fault`,
})

watch(form, () => emit('change', { ...form }))

// To the first field at fault: on a phone it may be off the screen.
watch(
  () => props.faults,
  async (faults) => {
    const first = FIELDS.find((field) => faults[field] !== undefined)
    if (first !== undefined) {
      await nextTick()
      root.value?.querySelector<HTMLElement>(`[name="${first}"]`)?.focus()
    }
  },
)
</script>

<template>
  <form ref="root" novalidate @submit.prevent="emit('submit', { ...form })">
    <fieldset :disabled="busy">
      <div class="field">
        <label :for="`${id}-name`">{{ texts.name }}</label>
        <input v-model="form.name" type="text" autocomplete="off" v-bind="tied('name')" />
        <p v-if="said('name')" :id="`${id}-name-fault`" role="alert" data-test="fault-name">
          {{ said('name') }}
        </p>
      </div>
      <div class="field">
        <label :for="`${id}-zone`">{{ texts.zone }}</label>
        <select v-model="form.zone" v-bind="tied('zone')">
          <optgroup :label="texts.zones_russia">
            <option v-for="each in offered.russia" :key="each.id" :value="each.id">
              {{ each.label }}
            </option>
          </optgroup>
          <optgroup :label="texts.zones_other">
            <option v-for="each in offered.other" :key="each.id" :value="each.id">
              {{ each.label }}
            </option>
          </optgroup>
        </select>
        <p v-if="said('zone')" :id="`${id}-zone-fault`" role="alert" data-test="fault-zone">
          {{ said('zone') }}
        </p>
      </div>
      <p class="hint">{{ texts.time_hint }}</p>
      <div v-for="field in ['starts', 'ends'] as const" :key="field" class="field">
        <label :for="`${id}-${field}`">{{ texts[field] }}</label>
        <input v-model="form[field]" type="datetime-local" v-bind="tied(field)" />
        <p
          v-if="said(field)"
          :id="`${id}-${field}-fault`"
          role="alert"
          :data-test="`fault-${field}`"
        >
          {{ said(field) }}
        </p>
      </div>
      <button type="submit" class="main" data-test="submit">{{ submit }}</button>
    </fieldset>
  </form>
</template>

<style scoped>
/* Closed while a request is on its way: what is entered then would be lost.
   A fieldset is by itself as wide as its widest field, with large letters wider than a
   telephone. */
fieldset {
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
}

.field {
  margin: 1rem 0;
}

label {
  display: block;
  margin-bottom: 0.25rem;
  font-weight: var(--font-weight-heading);
}

.field p {
  margin: 0.25rem 0 0;
}

[aria-invalid='true'] {
  border-width: 2px;
}

.hint {
  margin: 1rem 0 0;
}
</style>
