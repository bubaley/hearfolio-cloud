<template>
  <AppConfirmModal
    v-model="open"
    title="Удалить участника?"
    :subtitle="subtitle"
    confirm-text="Удалить"
    :confirm-props="{ variant: 'destructive' }"
    :confirm="deleteParticipant"
  />
</template>

<script setup lang="ts">
import { pluralize } from '~/features/project/composables/projectLabels'
import { useResourceMutations } from '~/shared/api/useResource'
import { participantResource, type Participant } from '../resources/participant'
import { participantErrorMessage } from '../composables/participantLabels'

const props = defineProps<{
  participant: Pick<Participant, 'id' | 'name'> | null
  /** Recordings with the participant; undefined while loading. */
  count?: number
}>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ deleted: [participantId: string] }>()

const toast = useToast()
const { remove } = useResourceMutations(participantResource)

const subtitle = computed(() => {
  const name = props.participant?.name ?? ''
  // The count covers only recordings the caller can see; the participant leaves the others too.
  const visible = props.count
    ? ` (среди доступных вам — из ${pluralize(props.count, ['записи', 'записей', 'записей'])})`
    : ''
  return `«${name}» пропадёт из всех записей, где отмечен участник${visible}. Сами записи останутся.`
})

const deleteParticipant = async () => {
  const participant = props.participant
  if (!participant) return
  try {
    await remove.mutateAsync(participant.id)
  } catch (reason) {
    toast.error(participantErrorMessage(reason, 'Не удалось удалить участника'))
    throw reason
  }
  toast.default('Участник удалён')
  emit('deleted', participant.id)
}
</script>
