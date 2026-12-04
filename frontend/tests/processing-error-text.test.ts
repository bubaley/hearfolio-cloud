import { describe, expect, it } from 'vite-plus/test'
import { processingErrorText } from '../app/features/recording/composables/useRecordingLabels'

describe('processingErrorText', () => {
  it('shows the server message with the failed fragment and the provider reason', () => {
    const message =
      'OpenRouter не принял запрос: проверьте выбранную модель. Ответ провайдера: «Model does not support audio» (фрагмент 41:47–1:23:05)'
    expect(processingErrorText('bad_request', message)).toBe(message)
  })

  it('falls back to the text for the code when the message is empty', () => {
    expect(processingErrorText('timeout', '')).toBe('Провайдер не ответил вовремя')
    expect(processingErrorText('timeout', '  ')).toBe('Провайдер не ответил вовремя')
    expect(processingErrorText(null, null)).toBe('')
  })
})
