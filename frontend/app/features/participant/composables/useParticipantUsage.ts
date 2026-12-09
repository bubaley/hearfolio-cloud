import { useQuery } from '@pinia/colada'
import type { MaybeRefOrGetter } from 'vue'
import { participantsUsage } from '~/shared/api/generated'
import { useApiClient } from '~/shared/api/useResource'

/** Prefix of the counts query: attaching or detaching people on a recording invalidates it. */
export const participantUsageKey = ['participants', 'usage'] as const

/**
 * Recordings per participant (only the ones the caller can see). Keyed under `participants`, so every participant
 * write (rename, merge, delete) refreshes the counts with the list. `enabled` holds the request back until a screen
 * shows the counts (a closed card).
 */
export const useParticipantUsage = ({ enabled = true }: { enabled?: MaybeRefOrGetter<boolean> } = {}) => {
  const client = useApiClient()
  const setupStore = useSetupStore()
  const query = useQuery({
    key: () => [...participantUsageKey, setupStore.state.organization?.id ?? null],
    query: async ({ signal }) => (await participantsUsage({ client, throwOnError: true, signal })).data,
    enabled: () => Boolean(setupStore.state.organization) && toValue(enabled),
  })
  const counts = computed(
    () => new Map((query.data.value ?? []).map((row) => [row.participant_id, row.recordings_count] as const)),
  )
  // Undefined while loading, so rows do not flash «0».
  const countOf = (participantId: string) => (query.data.value ? (counts.value.get(participantId) ?? 0) : undefined)
  return { countOf, isLoading: query.isLoading }
}
