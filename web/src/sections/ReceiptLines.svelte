<!-- One receipt's lines, as printed, fetched when shown. -->
<script lang="ts">
  import { get, session } from '../lib/session.svelte'
  import { cents, formatBrl } from '../lib/money'
  import { adjustments, lineDetail, type Receipt } from '../lib/receipts'
  import Loading from '../lib/ui/Loading.svelte'
  import Message from '../lib/ui/Message.svelte'

  let { id }: { id: number } = $props()

  let receipt = $state<Receipt | null>(null)
  let error = $state('')

  $effect(() => {
    void session.version
    error = ''
    get<Receipt>(`receipts/${id}`).then((r) => (receipt = r))
      .catch((e) => (error = e instanceof Error ? e.message : 'Could not load the receipt.'))
  })
</script>

{#if error}
  <Message tone="error">{error}</Message>
{:else if !receipt}
  <Loading />
{:else}
  <ul>
    {#each receipt.items as line (line.line_no)}
      <li>
        <span class="what">{line.description}<span class="caption">{lineDetail(line)}</span></span>
        <span class="amount">{formatBrl(cents(line.line_total))}</span>
      </li>
    {/each}
  </ul>
  {#if adjustments(receipt)}<p class="caption">{adjustments(receipt)}</p>{/if}
  <p class="total"><span>Paid</span><span>{formatBrl(cents(receipt.amount_paid))}</span></p>
{/if}

<style>
  ul { list-style: none; margin: 0; padding: 0; }
  li, .total { display: flex; justify-content: space-between; gap: 1rem; align-items: baseline; }
  li { padding: 0.45rem 0; border-bottom: 0.5px solid var(--line); font-size: var(--t-subhead); }
  .what { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
  .amount { flex: none; font-variant-numeric: tabular-nums; }
  .total { font-weight: 600; margin-top: 0.5rem; }
</style>
