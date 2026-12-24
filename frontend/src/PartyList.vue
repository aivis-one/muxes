<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { clockInWords, zoneLabel } from './clock'
import { allParties, type Party } from './parties'
import type { Texts } from './texts'

// The parties of the person: what is not over first, the nearest above.
const props = defineProps<{ apiOrigin: string; texts: Texts; person: string }>()
const emit = defineEmits<{ out: [] }>()

const parties = ref<Party[] | null>(null)
const failed = ref(false)

async function look(): Promise<void> {
  const found = await allParties(props.apiOrigin)
  if (found.said === 'done') {
    parties.value = found.value
    failed.value = false
  } else if (found.said === 'out') {
    emit('out')
  } else if (parties.value === null) {
    // a list already shown is not taken away by a network that blinked
    failed.value = true
  }
}

async function retry(): Promise<void> {
  failed.value = false
  await look()
}

// Changed in another tab, begun or ended meanwhile.
function returned(): void {
  if (document.visibilityState === 'visible') {
    void look()
  }
}

onMounted(() => {
  document.addEventListener('visibilitychange', returned)
  void look()
})
onBeforeUnmount(() => document.removeEventListener('visibilitychange', returned))
</script>

<template>
  <section data-test="parties">
    <div v-if="failed" data-test="parties-failed">
      <p role="alert">{{ texts.parties_failed }}</p>
      <button type="button" data-test="retry-parties" @click="retry">{{ texts.retry }}</button>
    </div>
    <p v-else-if="parties === null" role="status">{{ texts.loading }}</p>
    <template v-else>
      <p v-if="parties.length === 0" data-test="no-parties">{{ texts.no_parties }}</p>
      <ul v-else>
        <li v-for="party in parties" :key="party.id" data-test="party">
          <RouterLink :to="`/parties/${party.id}`">
            <bdi>{{ party.name }}</bdi>
          </RouterLink>
          <span>{{ texts[party.state] }}</span>
          <span>{{ clockInWords(party.starts) }} — {{ clockInWords(party.ends) }}</span>
          <span>{{ zoneLabel(party.zone, texts) }}</span>
        </li>
      </ul>
      <RouterLink class="main" to="/parties/new" data-test="new-party">
        {{ texts.new_party }}
      </RouterLink>
    </template>
  </section>
</template>

<style scoped>
ul {
  margin: 1rem 0;
  padding: 0;
  list-style: none;
}

li {
  display: grid;
  gap: 0.25rem;
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--color-brand-primary);
}

li a {
  font-size: 1.125rem;
  font-weight: var(--font-weight-heading);
}
</style>
