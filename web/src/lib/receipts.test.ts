import { describe, expect, it } from 'vitest'
import { adjustments, importError, importedMessage, lineDetail, receiptLink, type Imported, type Receipt } from './receipts'

const CHAVE = '43261193015006000890651030009072711979053620'
const LINK = `https://dfe-portal.svrs.rs.gov.br/Dfe/QrCodeNFce?p=${CHAVE}|2|1|1|ABC`
const plain = (s: string) => s.replace(/ /g, ' ')

describe('receiptLink', () => {
  it('takes the link out of what was pasted', () => {
    expect(receiptLink(`  Scanned: ${LINK}  `)).toBe(LINK)
  })
  it('accepts an encoded separator', () => {
    const encoded = LINK.replace(/\|/g, '%7C')
    expect(receiptLink(encoded)).toBe(encoded)
  })
  it('rejects nothing, another site and a cut-off link', () => {
    expect(() => receiptLink(' ')).toThrow(/Paste/)
    expect(() => receiptLink(`https://example.com/?p=${CHAVE}`)).toThrow(/SEFAZ-RS/)
    expect(() => receiptLink(LINK.slice(0, 80))).toThrow(/44-digit/)
  })
})

describe('messages', () => {
  const imported: Imported = {
    receipt_id: 1, expenditure_id: 2, store_name: 'Store', amount_paid: '375.43', item_count: 22,
    already_imported: false, expense_removed: false,
  }
  it('says what happened', () => {
    expect(plain(importedMessage(imported))).toBe('Imported: Store, R$ 375,43, 22 items.')
    expect(importedMessage({ ...imported, already_imported: true })).toContain('Nothing changed')
    expect(importedMessage({ ...imported, already_imported: true, expense_removed: true })).toContain('Restore')
  })
  it('explains an unreadable page, and leaves other errors alone', () => {
    expect(importError(422, "No 'Versão XSLT' on this page: has the layout changed?")).toContain('not have published')
    expect(importError(502, "Couldn't reach SEFAZ.")).toBe("Couldn't reach SEFAZ.")
  })
  it('formats a line and the adjustments', () => {
    const line = { line_no: 1, description: 'BANANA', quantity: '1.234', unit: 'KG', unit_price: '6.9900', line_total: '8.63' }
    expect(lineDetail(line)).toBe('1,234 KG × R$ 6,99')
    const receipt = { discount: '20.00', freight: '0.00' } as Receipt
    expect(plain(adjustments(receipt))).toBe('Discount R$ 20,00')
  })
})
