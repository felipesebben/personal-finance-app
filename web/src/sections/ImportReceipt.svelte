<!--
  Import a receipt: paste its QR link, say how it was paid and under which
  category, and the API logs the expense with the receipt's lines. A likely
  duplicate (409) becomes a choice: link the receipt to the typed-in expense,
  log it as a second purchase, or don't import. Sentences in lib/receipts.ts.
-->
<script lang="ts">
  import { onMount } from 'svelte'
  import { ApiError, get, post, session, showToast } from '../lib/session.svelte'
  import { NO_INSTITUTION, longDay, type CategoryRef, type MethodRef } from '../lib/entries'
  import { duplicateLines, type Duplicate } from '../lib/entryChecks'
  import { findCategory, findMethod, type Payload } from '../lib/entryPayload'
  import { cents, formatBrl } from '../lib/money'
  import { dayOf } from '../lib/dates'
  import { importError, importedMessage, receiptLink, type Imported, type ReceiptSummary } from '../lib/receipts'
  import Card from '../lib/ui/Card.svelte'
  import Loading from '../lib/ui/Loading.svelte'
  import Message from '../lib/ui/Message.svelte'
  import ReceiptLines from './ReceiptLines.svelte'

  let categories = $state<CategoryRef[]>([])
  let methods = $state<MethodRef[]>([])
  let loaded = $state(false)
  let loadError = $state('')

  let link = $state('')
  let method = $state('')
  let institution = $state('')
  let primary = $state('')
  let sub = $state('')
  let shared = $state(true)

  let busy = $state(false)
  let error = $state('')
  let result = $state<Imported | null>(null)
  let pending = $state<{ payload: Payload; duplicates: Duplicate[] } | null>(null)

  let receipts = $state<ReceiptSummary[]>([])
  let opened = $state<number | null>(null)

  onMount(async () => {
    try {
      ;[categories, methods] = await Promise.all([
        get<CategoryRef[]>('categories/'), get<MethodRef[]>('payment_methods/'),
      ])
    } catch (e) {
      loadError = e instanceof Error ? e.message : 'Could not load the form.'
    } finally {
      loaded = true
    }
  })

  $effect(() => {
    void session.version
    // The list is a convenience: without it the form still works.
    get<ReceiptSummary[]>('receipts/').then((r) => (receipts = r), () => (receipts = []))
  })

  const methodNames = $derived([...new Set(methods.map((m) => m.method_name))].sort((a, b) => a.localeCompare(b)))
  const institutions = $derived([...new Set(methods.filter((m) => m.method_name === method)
    .map((m) => m.institution || NO_INSTITUTION))].sort())
  const primaries = $derived([...new Set(categories.map((c) => c.primary_category))].sort((a, b) => a.localeCompare(b)))
  const subs = $derived(categories.filter((c) => c.primary_category === primary).map((c) => c.sub_category).sort())
  const isJoint = $derived(!!findMethod(methods, method, institution)?.is_joint)

  function pickMethod(value: string) {
    method = value
    const options = [...new Set(methods.filter((m) => m.method_name === value).map((m) => m.institution || NO_INSTITUTION))]
    institution = options.length === 1 ? options[0] : ''
  }
  function pickPrimary(value: string) {
    primary = value
    const options = categories.filter((c) => c.primary_category === value)
    sub = options.length === 1 ? options[0].sub_category : ''
  }

  async function send(payload: Payload) {
    busy = true
    error = ''
    try {
      result = await post<Imported>('receipts/nfce', payload)
      pending = null
      link = ''
      opened = null
      showToast(importedMessage(result))
    } catch (e) {
      const duplicates = e instanceof ApiError && e.status === 409
        ? (e.detail as { duplicates?: Duplicate[] } | null)?.duplicates : undefined
      if (duplicates) {
        pending = { payload, duplicates }
      } else {
        error = e instanceof ApiError ? importError(e.status, e.message) : 'Could not import.'
      }
    } finally {
      busy = false
    }
  }

  function submit(event: SubmitEvent) {
    event.preventDefault()
    result = null
    pending = null
    let url: string
    try {
      url = receiptLink(link)
    } catch (e) {
      error = (e as Error).message
      return
    }
    const category = findCategory(categories, primary, sub)
    const paidWith = findMethod(methods, method, institution)
    if (!category || !paidWith) {
      error = 'Pick the payment method, institution, category and sub-category.'
      return
    }
    void send({
      url, category_id: category.category_id, payment_method_id: paidWith.payment_method_id,
      is_shared: isJoint || shared,
    })
  }
</script>

{#if !loaded}
  <Loading />
{:else if loadError}
  <Message tone="error">{loadError}</Message>
{:else}
  <Card>
    <form onsubmit={submit} novalidate>
      <label class="field">
        <span>Receipt link</span>
        <textarea rows="3" bind:value={link} autocomplete="off" spellcheck="false"
          placeholder="https://dfe-portal.svrs.rs.gov.br/…"></textarea>
        <span class="hint">Scan the QR code at the bottom of the receipt and paste the link it opens.</span>
      </label>

      <div class="pair">
        <label class="field">
          <span>Payment method</span>
          <select value={method} onchange={(e) => pickMethod(e.currentTarget.value)}>
            <option value="" disabled>Select…</option>
            {#each methodNames as m}<option value={m}>{m}</option>{/each}
          </select>
        </label>
        <label class="field">
          <span>Institution</span>
          <select bind:value={institution} disabled={!method}>
            <option value="" disabled>Select…</option>
            {#each institutions as i}<option value={i}>{i}</option>{/each}
          </select>
        </label>
      </div>

      <div class="pair">
        <label class="field">
          <span>Category</span>
          <select value={primary} onchange={(e) => pickPrimary(e.currentTarget.value)}>
            <option value="" disabled>Select…</option>
            {#each primaries as p}<option value={p}>{p}</option>{/each}
          </select>
        </label>
        <label class="field">
          <span>Sub-category</span>
          <select bind:value={sub} disabled={!primary}>
            <option value="" disabled>Select…</option>
            {#each subs as s}<option value={s}>{s}</option>{/each}
          </select>
        </label>
      </div>

      {#if isJoint}
        <label class="check"><input type="checkbox" checked disabled /> Shared household expense</label>
      {:else}
        <label class="check"><input type="checkbox" bind:checked={shared} /> Shared household expense</label>
      {/if}

      {#if error}<Message tone="error">{error}</Message>{/if}

      {#if pending}
        <div class="duplicate">
          <Message tone="warn">This purchase looks like it's already logged.</Message>
          {#each duplicateLines(pending.duplicates) as line, i}
            <div class="match">
              <span>{line}</span>
              <button type="button" class="btn small primary" disabled={busy}
                onclick={() => pending && send({ ...pending.payload, expenditure_id: pending.duplicates[i].expenditure_id })}>
                Link the receipt to it
              </button>
            </div>
          {/each}
          <div class="choices">
            <button type="button" class="btn" disabled={busy}
              onclick={() => pending && send({ ...pending.payload, allow_duplicate: true })}>It's a second purchase</button>
            <button type="button" class="btn" disabled={busy} onclick={() => (pending = null)}>Don't import</button>
          </div>
        </div>
      {:else}
        <button type="submit" class="btn primary submit" disabled={busy}>{busy ? 'Reading the receipt…' : 'Import receipt'}</button>
      {/if}
    </form>
  </Card>

  {#if result}
    <Card title={importedMessage(result)}>
      {#if !result.expense_removed}
        {#key result.receipt_id}<ReceiptLines id={result.receipt_id} />{/key}
      {/if}
    </Card>
  {/if}

  {#if receipts.length}
    <Card title="Which receipts are already in?">
      <div class="list">
        {#each receipts as r (r.receipt_id)}
          <button type="button" class="receipt" aria-expanded={opened === r.receipt_id}
            onclick={() => (opened = opened === r.receipt_id ? null : r.receipt_id)}>
            <span>{r.store_name}<span class="caption">{longDay(dayOf(r.purchased_at))} · {r.item_count} items</span></span>
            <span class="amount">{formatBrl(cents(r.amount_paid))}</span>
          </button>
          {#if opened === r.receipt_id}<ReceiptLines id={r.receipt_id} />{/if}
        {/each}
      </div>
    </Card>
  {/if}
{/if}

<style>
  form, .duplicate { display: flex; flex-direction: column; gap: 1rem; }
  textarea { resize: vertical; overflow-wrap: anywhere; }
  .pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.75rem; }
  .hint { font-size: var(--t-footnote); color: var(--muted); }
  .match { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0.5rem;
    font-size: var(--t-subhead); }
  .choices { display: flex; flex-wrap: wrap; gap: 0.5rem; }
  .submit { min-height: 3rem; align-self: flex-start; min-width: 12rem; }
  .list { display: flex; flex-direction: column; }
  .receipt { display: flex; justify-content: space-between; gap: 1rem; align-items: center; text-align: left;
    background: none; border: none; border-bottom: 0.5px solid var(--line); padding: 0.55rem 0; cursor: pointer;
    color: var(--ink); font: inherit; }
  .receipt > span:first-child { display: flex; flex-direction: column; min-width: 0; }
  .amount { flex: none; font-variant-numeric: tabular-nums; }
  @media (max-width: 560px) {
    .pair { grid-template-columns: minmax(0, 1fr); }
    .submit { align-self: stretch; }
  }
</style>
