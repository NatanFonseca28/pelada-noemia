import { describe, expect, it } from 'vitest'
import { compressRanges } from './ranges'

describe('compressRanges', () => {
  it('junta sequências e separa buracos', () => {
    expect(compressRanges([15, 16, 17, 18])).toBe('15–18')
    expect(compressRanges([14])).toBe('14')
    expect(compressRanges([12, 10])).toBe('10, 12')
    expect(compressRanges([10, 11, 13, 14, 15])).toBe('10–11, 13–15')
    expect(compressRanges([])).toBe('')
  })
})
