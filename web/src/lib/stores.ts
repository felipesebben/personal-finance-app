/** Settings → Stores: which friendly names were changed. Pure; tests in stores.test.ts. */
export interface Store {
  store_id: number
  cnpj: string
  name: string
  friendly_name: string | null
  address: string
  city: string
}

/** [store_id, new name or null to drop it], only for stores whose typed name differs. */
export function renames(stores: Store[], typed: Record<number, string>): [number, string | null][] {
  return stores.flatMap((s): [number, string | null][] => {
    const next = (typed[s.store_id] ?? '').trim() || null
    return next === s.friendly_name ? [] : [[s.store_id, next]]
  })
}
