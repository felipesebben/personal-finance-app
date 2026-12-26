<!--
  What we call each store receipts came from. Stores are created by importing,
  so this list only renames: blank shows the registered name again.
-->
<script lang="ts">
  import { patch, showToast } from '../../lib/session.svelte'
  import { renames, type Store } from '../../lib/stores'
  import Message from '../../lib/ui/Message.svelte'

  let { stores }: { stores: Store[] } = $props()

  let typed = $state<Record<number, string>>({})
  let busy = $state(false)
  let error = $state('')
  $effect(() => {
    typed = Object.fromEntries(stores.map((s) => [s.store_id, s.friendly_name ?? '']))
  })
  const changes = $derived(renames(stores, typed))

  async function save() {
    busy = true
    error = ''
    const count = changes.length
    try {
      for (const [id, friendly_name] of changes) await patch(`stores/${id}`, { friendly_name })
      showToast(`Saved ${count} store name${count !== 1 ? 's' : ''}.`)
    } catch (e) {
      error = (e as Error).message
    } finally {
      busy = false
    }
  }
</script>

{#if !stores.length}
  <p class="caption">Stores appear here once you import a receipt.</p>
{:else}
  <ul>
    {#each stores as s (s.store_id)}
      <li>
        <div class="registered">
          <b>{s.name}</b>
          <span class="caption">{s.address}</span>
        </div>
        <input type="text" maxlength="255" placeholder="e.g. Zaffari Ipiranga" aria-label="Name for {s.name}, {s.address}"
          bind:value={typed[s.store_id]} />
      </li>
    {/each}
  </ul>
  {#if error}<Message tone="error">{error}</Message>{/if}
  <div><button type="button" class="btn primary" disabled={busy || !changes.length} onclick={save}>Save names</button></div>
{/if}

<style>
  ul { list-style: none; margin: 0; padding: 0; }
  li { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 18rem); gap: 0.75rem; align-items: center;
    padding: 0.5rem 0; border-bottom: 0.5px solid var(--line); }
  .registered { display: flex; flex-direction: column; min-width: 0; font-size: var(--t-subhead); overflow-wrap: anywhere; }
  .registered b { font-weight: 400; }
  @media (max-width: 560px) {
    li { grid-template-columns: minmax(0, 1fr); gap: 0.35rem; }
  }
</style>
