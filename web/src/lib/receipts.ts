/**
 * Import receipt: reading the pasted link, and turning the API's answers into
 * sentences. Pure; tests in receipts.test.ts.
 */
import { cents, formatBrl } from './money'

/** POST /receipts/nfce */
export interface Imported {
  receipt_id: number
  expenditure_id: number
  store_name: string
  amount_paid: string
  item_count: number
  already_imported: boolean
  expense_removed: boolean
}

/** One row of GET /receipts/ */
export interface ReceiptSummary {
  receipt_id: number
  store_name: string
  purchased_at: string
  amount_paid: string
  item_count: number
}

export interface ReceiptLine {
  line_no: number
  description: string
  quantity: string
  unit: string
  unit_price: string
  line_total: string
}

/** GET /receipts/{id} */
export interface Receipt extends ReceiptSummary {
  gross_total: string
  discount: string
  freight: string
  items: ReceiptLine[]
}

const SEFAZ_HOSTS = ['dfe-portal.svrs.rs.gov.br', 'www.sefaz.rs.gov.br']

/**
 * The receipt link inside what was pasted (a QR reader may add words around it).
 * @throws Error with a message fit to show the person.
 */
export function receiptLink(text: string): string {
  const trimmed = text.trim()
  if (!trimmed) throw new Error('Paste the link from the receipt’s QR code.')
  const found = trimmed.match(/https?:\/\/\S+/i)?.[0]
  let url: URL | null = null
  try {
    url = found ? new URL(found) : null
  } catch {
    url = null
  }
  if (!found || !url || !SEFAZ_HOSTS.includes(url.hostname)) {
    throw new Error('That isn’t a SEFAZ-RS receipt link. Scan the QR code on the receipt and paste its link.')
  }
  const chave = (url.searchParams.get('p') ?? '').split('|')[0]
  if (!/^\d{44}$/.test(chave)) {
    throw new Error('The link is incomplete: it should carry the receipt’s 44-digit key. Copy it again.')
  }
  return found
}

/** What to say when an import fails (409, a likely duplicate, is shown as a choice instead). */
export function importError(status: number, message: string): string {
  if (status === 422 && /layout|XSLT/i.test(message)) {
    return 'Couldn’t read this page. If the receipt is very new, SEFAZ may not have published it yet: '
      + `try again later. (${message})`
  }
  return message
}

export function importedMessage(r: Imported): string {
  const what = `${r.store_name}, ${formatBrl(cents(r.amount_paid))}, ${r.item_count} ${r.item_count === 1 ? 'item' : 'items'}`
  if (r.already_imported && r.expense_removed) {
    return `Already imported (${what}), but its expense was removed. Restore it on Entries to count it again.`
  }
  if (r.already_imported) return `Already imported: ${what}. Nothing changed.`
  return `Imported: ${what}.`
}

const number = (value: string, maximumFractionDigits: number, minimumFractionDigits = 0) =>
  new Intl.NumberFormat('pt-BR', { minimumFractionDigits, maximumFractionDigits }).format(Number(value))

/** "1,234 KG × R$ 6,99" — weights keep three decimals, unit prices up to four. */
export function lineDetail(line: ReceiptLine): string {
  return `${number(line.quantity, 3)} ${line.unit} × R$ ${number(line.unit_price, 4, 2)}`
}

/** "Discount R$ 20,00 · Delivery R$ 5,00", or '' when the lines add up to what was paid. */
export function adjustments(r: Receipt): string {
  return [
    cents(r.discount) ? `Discount ${formatBrl(cents(r.discount))}` : '',
    cents(r.freight) ? `Delivery ${formatBrl(cents(r.freight))}` : '',
  ].filter(Boolean).join(' · ')
}
