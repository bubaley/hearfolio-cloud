<template>
  <AppModal
    v-model="open"
    :title="source ? `Связать «${source.name}» с участником` : 'Связать с участником'"
    description="Если внешний участник оказался сотрудником или дублем — перенесите его записи на нужного человека"
    width="28rem"
  >
    <div class="flex flex-col gap-4">
      <AppRadioGroup
        v-model="kind"
        :items="kindItems"
        orientation="horizontal"
        aria-label="Среди кого искать"
      />
      <AppSelect
        :key="kind"
        v-model="target"
        label="Участник"
        placeholder="Выберите участника"
        :resource="participantResource"
        :extra-params="{ kind }"
        search-param="name"
        option-label="name"
        :item-disabled="(item: Participant) => item.id === source?.id"
      />
      <AppAlert
        v-if="source && target"
        tone="warning"
        :title="`Во всех записях «${source.name}» заменится на «${target.name}», внешний участник будет удалён`"
      >
        {{ consequenceDetails }}
      </AppAlert>
    </div>
    <template #footer>
      <AppTemplateActions
        :actions="[
          { label: 'Отмена', variant: 'secondary', action: () => void (open = false) },
          {
            label: 'Связать',
            loading: mergeState.loading.value,
            disabled: !target,
            action: mergeState.execute,
          },
        ]"
      />
    </template>
  </AppModal>
</template>

<script setup lang="ts">
import { recordingsCountLabel } from '~/features/tag/composables/useTagUsage'
import { useQueryCache } from '@pinia/colada'
import { participantsMerge } from '~/shared/api/generated'
import { invalidateResource, useApiClient } from '~/shared/api/useResource'
import { participantResource, type Participant, type ParticipantKind } from '../resources/participant'
import { participantErrorMessage } from '../composables/participantLabels'

/** Merge an external participant into another one (usually a member who joined later). Org admins only. */
const props = defineProps<{
  source: Participant | null
  /** Recordings with the source; undefined while loading. */
  count?: number
}>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ merged: [target: Participant] }>()

const client = useApiClient()
const queryCache = useQueryCache()
const toast = useToast()

const kindItems: { label: string; value: ParticipantKind }[] = [
  { label: 'Сотрудники', value: 'internal' },
  { label: 'Внешние', value: 'external' },
]
const kind = ref<ParticipantKind>('internal')
const target = ref<Participant | null>(null)
watch(open, (value) => {
  if (!value) return
  kind.value = 'internal'
  target.value = null
})
watch(kind, () => {
  target.value = null
})

const consequenceDetails = computed(() => {
  const source = props.source
  const chosen = target.value
  if (!source || !chosen) return ''
  const parts = [props.count ? `Затронет ${recordingsCountLabel(props.count)} среди доступных вам.` : '']
  if (source.description && !chosen.description) parts.push(`Описание перейдёт к «${chosen.name}».`)
  parts.push('Отменить это нельзя.')
  return parts.filter(Boolean).join(' ')
})

const mergeState = useActionState(async () => {
  const source = props.source
  const chosen = target.value
  if (!source || !chosen) return
  try {
    const { data } = await participantsMerge({
      client,
      throwOnError: true,
      path: { item_id: source.id },
      body: { target_id: chosen.id },
    })
    toast.default(`Готово: «${source.name}» теперь «${data.name}»`)
    emit('merged', data)
    open.value = false
  } catch (reason) {
    toast.error(participantErrorMessage(reason, 'Не удалось связать участников'))
    throw reason
  } finally {
    await invalidateResource(queryCache, participantResource, source.id)
  }
})
</script>
