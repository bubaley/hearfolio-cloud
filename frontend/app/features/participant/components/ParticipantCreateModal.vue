<template>
  <AppModal
    v-model="open"
    title="Новый внешний участник"
    :description="
      fromSearch
        ? 'Его можно будет отмечать на встречах. Если это сотрудник, выберите его из списка — сотрудники добавляются сами'
        : 'Человек не из организации: клиент, кандидат, партнёр. Сотрудники появляются в списке сами'
    "
    width="28rem"
  >
    <!-- The name field is always there and focused, so Enter creates (never the first footer button, «Отмена»). -->
    <form
      :id="formId"
      @submit.prevent="createState.execute"
    >
      <AppInput
        v-model="draft"
        label="Имя"
        placeholder="Например, Анна Смирнова"
        :maxlength="PARTICIPANT_NAME_MAX_LENGTH"
        autofocus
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
        label="Создать"
        class="w-full sm:w-auto"
        :loading="createState.loading.value"
        :disabled="!trimmedName"
      />
    </template>
  </AppModal>
</template>

<script setup lang="ts">
import { useResourceMutations } from '~/shared/api/useResource'
import { participantResource, type Participant } from '../resources/participant'
import {
  PARTICIPANT_NAME_MAX_LENGTH,
  existingParticipantId,
  participantErrorMessage,
} from '../composables/participantLabels'

/**
 * Creates an external participant. A `name` typed into a picker comes prefilled, so Enter confirms it; without one
 * («Добавить» in settings) the field starts empty.
 */
const props = withDefaults(defineProps<{ name?: string }>(), { name: '' })
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{
  created: [participant: Participant]
  /** 409: an external participant with this name already exists. */
  existing: [participantId: string]
}>()

const toast = useToast()
const { save } = useResourceMutations(participantResource)

const formId = useId()
const fromSearch = ref(false)
const draft = ref('')
watch(
  open,
  (value) => {
    if (!value) return
    draft.value = props.name
    fromSearch.value = Boolean(props.name.trim())
  },
  { immediate: true },
)
const trimmedName = computed(() => draft.value.replace(/\s+/g, ' ').trim())

const createState = useActionState(async () => {
  if (!trimmedName.value) return
  try {
    const { item } = await save.mutateAsync({ id: null, name: trimmedName.value, description: '', isExternal: true })
    toast.default(`Участник «${item.name}» создан`)
    emit('created', item)
    open.value = false
  } catch (reason) {
    const existingId = existingParticipantId(reason)
    if (existingId) {
      toast.default(`«${trimmedName.value}» уже есть среди внешних участников`)
      emit('existing', existingId)
      open.value = false
      return
    }
    toast.error(participantErrorMessage(reason, 'Не удалось создать участника'))
    throw reason
  }
})
</script>
