import { beforeAll, describe, expect, it, vi } from 'vite-plus/test'
import { mount } from '@vue/test-utils'
import { computed } from 'vue'
import { formatClock } from '../app/shared/utils/duration'

describe('ShareTranscript', () => {
  let ShareTranscript: unknown
  beforeAll(async () => {
    // Nuxt auto-imports the component uses.
    vi.stubGlobal('computed', computed)
    vi.stubGlobal('formatClock', formatClock)
    ShareTranscript = (await import('../app/features/share/components/ShareTranscript.vue')).default
  })

  it('shows an unrecognized gap with its time range between the speech around it', () => {
    const wrapper = mount(ShareTranscript as never, {
      global: { mocks: { formatClock } },
      props: {
        text: 'До перерыва\nИ после',
        seekable: true,
        segments: [
          { start_ms: 0, end_ms: 5_000, text: 'До перерыва' },
          { start_ms: 2_507_000, end_ms: 5_000_000, text: '', unrecognized: true },
          { start_ms: 5_000_000, end_ms: 5_004_000, text: 'И после' },
        ],
      },
    })
    const rows = wrapper.findAll('li').map((row) => row.text())
    expect(rows).toHaveLength(3)
    expect(rows[1]).toContain('Не распознано 41:47–1:23:20')
    expect(rows[2]).toContain('И после')
  })
})
