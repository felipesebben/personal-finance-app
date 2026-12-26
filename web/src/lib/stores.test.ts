import { describe, expect, it } from 'vitest'
import { renames, type Store } from './stores'

const store = (store_id: number, friendly_name: string | null): Store =>
  ({ store_id, friendly_name, cnpj: '', name: 'LEGAL', address: '', city: '' })

describe('renames', () => {
  it('sends only what changed, trimmed, and null to drop a name', () => {
    const stores = [store(1, null), store(2, 'Old'), store(3, 'Same'), store(4, null)]
    expect(renames(stores, { 1: ' New ', 2: '  ', 3: 'Same', 4: '' })).toEqual([[1, 'New'], [2, null]])
  })
})
