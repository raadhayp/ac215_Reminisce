import { describe, expect, it } from 'vitest'
import { familyLabels } from './familyLabels'

describe('familyLabels', () => {
  it('keeps unique names and tells shared names apart', () => {
    const labels = familyLabels([
      { id: 'a', name: 'The Russo family', focal_person: 'Rosa Russo' },
      { id: 'b', name: 'The Doyle family', focal_person: 'Ann Doyle' },
      { id: 'c', name: 'The Doyle family', focal_person: 'Tom Doyle' },
      { id: 'd', name: 'The Doyle family', focal_person: 'Tom Doyle' },
    ])
    expect(labels.a).toBe('The Russo family')
    expect(labels.b).toBe('The Doyle family (Ann Doyle)')
    expect(labels.c).toBe('The Doyle family (Tom Doyle) · c')
    expect(new Set(Object.values(labels)).size).toBe(4)
  })
})
