<template>
  <AppModal
    v-model="open"
    title="Имя и фамилия"
    description="Обновятся в профиле сотрудника, списке участников и записях"
    width="28rem"
  >
    <form
      :id="formId"
      class="flex flex-col gap-3"
      @submit.prevent="saveState.execute"
    >
      <AppInput
        v-model="firstName"
        label="Имя"
        autocomplete="given-name"
        :maxlength="PARTICIPANT_NAME_MAX_LENGTH"
        autofocus
      />
      <AppInput
        v-model="lastName"
        label="Фамилия"
        autocomplete="family-name"
        :maxlength="PARTICIPANT_NAME_MAX_LENGTH"
      />
    </form>
    <template #footer>
      <AppButton
        label="Отмена"
        variant="secondary"
        class="w-full sm:w-auto"
        @click="open = false"
      />
      <AppButton
        type="submit"
        :form="formId"
        label="Сохранить"
        class="w-full sm:w-auto"
        :loading="saveState.loading.value"
        :disabled="!canSubmit"
      />
    </template>
  </AppModal>
</template>

<script setup lang="ts">
import { useQueryCache } from '@pinia/colada'
import { participantsUpdateMemberName } from '~/shared/api/generated'
import { useApiClient } from '~/shared/api/useResource'
import { SESSION_KEY } from '~/shared/composables/useSession'
import { organizationUserResource } from '~/features/organization/resources/organizationUser'
import { participantResource, type Participant } from '../resources/participant'
import { PARTICIPANT_NAME_MAX_LENGTH, participantErrorMessage } from '../composables/participantLabels'

/** Admin modal to edit an internal participant's first and last name (updates their user profile). */
const props = defineProps<{ participant: Participant | null }>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ updated: [participant: Participant] }>()

const client = useApiClient()
const queryCache = useQueryCache()
const { user } = useSession()
const toast = useToast()

const formId = useId()
const firstName = ref('')
const lastName = ref('')

watch(
  open,
  (value) => {
    if (!value) return
    firstName.value = props.participant?.user?.first_name ?? ''
    lastName.value = props.participant?.user?.last_name ?? ''
  },
  { immediate: true },
)

const normalize = (value: string) => value.replace(/\s+/g, ' ').trim()
const trimmedFirst = computed(() => normalize(firstName.value))
const trimmedLast = computed(() => normalize(lastName.value))
const dirty = computed(
  () =>
    trimmedFirst.value !== normalize(props.participant?.user?.first_name ?? '') ||
    trimmedLast.value !== normalize(props.participant?.user?.last_name ?? ''),
)
const canSubmit = computed(
  () => Boolean(props.participant) && dirty.value && Boolean(trimmedFirst.value || trimmedLast.value),
)

const saveState = useActionState(async () => {
  const current = props.participant
  if (!current || !canSubmit.value) return
  try {
    const { data: updated } = await participantsUpdateMemberName({
      client,
      throwOnError: true,
      path: { item_id: current.id },
      body: { first_name: trimmedFirst.value, last_name: trimmedLast.value },
    })
    await Promise.all([
      queryCache.invalidateQueries({ key: [participantResource.key] }),
      queryCache.invalidateQueries({ key: [organizationUserResource.key] }),
      queryCache.invalidateQueries({ key: ['recordings'] }),
      queryCache.invalidateQueries({ key: ['projects'] }),
      ...(current.user_id === user.value?.id ? [queryCache.invalidateQueries({ key: [...SESSION_KEY] })] : []),
    ])
    toast.default('Имя и фамилия сохранены')
    emit('updated', updated)
    open.value = false
  } catch (reason) {
    toast.error(participantErrorMessage(reason, 'Не удалось сохранить имя и фамилию'))
    throw reason
  }
})
</script>
