<template>
  <div class="flex min-h-9 w-full min-w-0 flex-wrap items-center gap-1 px-1 py-1 max-md:min-h-11">
    <!-- Each attached participant opens their card: who this person is matters to readers and to the AI. -->
    <button
      v-for="participant in participants"
      :key="participant.id"
      type="button"
      class="inline-flex h-7 max-w-48 min-w-0 items-center gap-1.5 rounded-full bg-muted pr-2.5 pl-0.5 text-sm transition-colors outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring max-md:h-9"
      :title="participant.is_external ? `${participant.name} · внешний участник` : participant.name"
      :aria-label="`${participant.name}${participant.is_external ? ', внешний участник' : ''}. Открыть карточку`"
      @click="openCard(participant.id)"
    >
      <ParticipantAvatar
        :name="participant.name"
        :src="participant.avatar_url"
        :external="participant.is_external"
        size="xsmall"
        class="shrink-0"
      />
      <span
        class="truncate"
        :class="participant.is_external && 'text-muted-foreground'"
        >{{ participant.name }}</span
      >
    </button>
    <AppPopover
      v-model:open="open"
      label="Выбор участников"
      :align="align"
      content-class="w-80 p-0"
    >
      <template #trigger>
        <button
          v-if="!participants.length"
          type="button"
          class="flex min-h-7 min-w-0 flex-1 items-center rounded-md px-1 text-left text-sm text-muted-foreground transition-colors outline-none hover:bg-field-hover focus-visible:ring-2 focus-visible:ring-ring max-md:min-h-9"
          aria-label="Добавить участников"
        >
          Добавить участников
        </button>
        <AppButton
          v-else
          variant="ghost"
          size="icon-xs"
          text-variant="muted"
          :icon="Plus"
          aria-label="Изменить участников"
          title="Изменить участников"
          class="max-md:size-9"
        />
      </template>
      <div class="flex flex-col">
        <div class="border-b border-border p-1.5">
          <AppInput
            v-model="search"
            is-search
            size="sm"
            variant="ghost"
            placeholder="Найти или добавить человека"
            aria-label="Найти или добавить человека"
            role="combobox"
            aria-expanded="true"
            aria-autocomplete="list"
            :aria-controls="listId"
            :aria-activedescendant="options[active] ? optionId(options[active]!.key) : undefined"
            autofocus
            @keydown="onKeydown"
          />
        </div>
        <div
          :id="listId"
          role="listbox"
          aria-label="Участники"
          aria-multiselectable="true"
          class="max-h-72 overflow-y-auto p-1.5"
        >
          <div
            v-for="(option, index) in options"
            :id="optionId(option.key)"
            :key="option.key"
            role="option"
            :aria-selected="option.participant ? selectedIds.has(option.participant.id) : false"
            class="flex min-h-9 w-full min-w-0 cursor-pointer items-center gap-2 rounded-md px-2 text-left text-sm max-md:min-h-11"
            :class="index === active && 'bg-accent'"
            @mousemove="active = index"
            @click="choose(option)"
          >
            <template v-if="option.participant">
              <ParticipantAvatar
                :name="option.participant.name"
                :src="option.participant.avatar_url"
                :external="option.participant.is_external"
                size="xsmall"
                class="shrink-0"
              />
              <span class="min-w-0 flex-1 truncate">{{ option.participant.name }}</span>
              <AppBadge
                v-if="option.participant.is_external"
                label="внешний"
                class="shrink-0"
              />
              <AppIcon
                v-if="selectedIds.has(option.participant.id)"
                :icon="Check"
                size="sm"
                class="shrink-0"
                label="Добавлен"
              />
            </template>
            <template v-else>
              <AppIcon
                :icon="UserPlus"
                size="sm"
                class="shrink-0 text-muted-foreground"
              />
              <span class="truncate">Создать «{{ normalized }}»</span>
            </template>
          </div>
          <AppLoadingIndicator
            v-if="pending && !options.length"
            fluid
            size="md"
            class="p-3"
          />
          <p
            v-else-if="error && !options.length"
            class="px-2 py-4 text-center text-xs text-muted-foreground"
          >
            Не удалось загрузить участников
          </p>
          <p
            v-else-if="!options.length"
            class="px-2 py-4 text-center text-xs text-muted-foreground"
          >
            Участников пока нет — введите имя, чтобы добавить человека
          </p>
        </div>
      </div>
    </AppPopover>
    <ParticipantCreateModal
      v-model:open="createOpen"
      :name="createName"
      @created="onCreated"
      @existing="onExisting"
    />
    <!-- Mounted on first use: most recording pages never open a card. -->
    <ParticipantCardDrawer
      v-if="cardId"
      v-model:open="cardOpen"
      :participant-id="cardId"
      :focus-description="cardFocusDescription"
    />
  </div>
</template>

<script setup lang="ts">
import { useQuery } from '@pinia/colada'
import { refDebounced } from '@vueuse/core'
import { Check, Plus, UserPlus } from '@lucide/vue'
import { participantsList, participantsRetrieve } from '~/shared/api/generated'
import { useApiClient } from '~/shared/api/useResource'
import ParticipantAvatar from '~/features/participant/components/ParticipantAvatar.vue'
import ParticipantCardDrawer from '~/features/participant/components/ParticipantCardDrawer.vue'
import ParticipantCreateModal from '~/features/participant/components/ParticipantCreateModal.vue'
import {
  participantResource,
  type Participant,
  type ParticipantBrief,
} from '~/features/participant/resources/participant'

/**
 * Who took part in the recording. A combobox searching on the server (members first, then externals), ↑↓ and Enter
 * tick people without closing; a name nobody has becomes «Создать «X»» — the create modal confirms it, the new
 * external participant is attached and their card opens so the user says who this is. Attached people are chips
 * that open their card.
 */
const props = withDefaults(defineProps<{ participants: ParticipantBrief[]; align?: 'start' | 'center' | 'end' }>(), {
  align: 'start',
})
const emit = defineEmits<{ change: [participants: ParticipantBrief[]] }>()

const client = useApiClient()
const toast = useToast()
const open = ref(false)
const search = ref('')
const normalized = computed(() => search.value.trim().replace(/\s+/g, ' ').slice(0, 128))
const debounced = refDebounced(normalized, 200)
// Mirrors the server's name key (collapsed spaces, case-folded), so «exists already» means the same on both sides.
const key = (name: string) => name.trim().replace(/\s+/g, ' ').toLocaleLowerCase('ru')

const { data, isLoading, isPlaceholderData, error } = useQuery({
  // Under the resource's prefix, so creating, renaming or merging a participant refreshes it.
  key: () => [participantResource.key, 'picker', debounced.value],
  query: async ({ signal }) =>
    (
      await participantsList({
        client,
        throwOnError: true,
        signal,
        query: { name: debounced.value || undefined, page_size: 50 },
      })
    ).data.data,
  enabled: () => open.value,
  // The previous results stay while the next query loads: the list does not jump on every keystroke.
  placeholderData: (previous) => previous,
})

const selectedIds = computed(() => new Set(props.participants.map((item) => item.id)))
const brief = (item: Participant | ParticipantBrief): ParticipantBrief => ({
  id: item.id,
  name: item.name,
  user_id: item.user_id,
  avatar_url: 'user' in item ? (item.user?.avatar_url ?? null) : (item.avatar_url ?? null),
  is_external: item.is_external,
})

const results = computed<ParticipantBrief[]>(() => {
  // A failed search shows its error, not the answer to an older query.
  const found = error.value && isPlaceholderData.value ? [] : (data.value ?? []).map(brief)
  if (normalized.value) return found
  // Without a query the attached people come first, so they can be unticked even past the first page.
  const ids = new Set(found.map((item) => item.id))
  return [...props.participants.filter((item) => !ids.has(item.id)), ...found].sort(
    (a, b) => Number(selectedIds.value.has(b.id)) - Number(selectedIds.value.has(a.id)),
  )
})
// The shown list belongs to an older query while the input is debouncing or the new answer is loading
// (placeholderData). Until it settles, Enter does nothing and «Создать «X»» is hidden: the list may still be about
// to show the very person being typed.
const pending = computed(
  () => debounced.value !== normalized.value || isLoading.value || (isPlaceholderData.value && !error.value),
)
// Any exact match blocks creating, a member included: an employee needs no external twin with the same name. Not
// after a failed search either: nobody knows whether the person exists.
const canCreate = computed(
  () =>
    Boolean(normalized.value) &&
    !pending.value &&
    !error.value &&
    !results.value.some((item) => key(item.name) === key(normalized.value)),
)

type Option = { key: string; participant: ParticipantBrief | null }
const options = computed<Option[]>(() => [
  ...results.value.map((participant) => ({ key: participant.id, participant })),
  ...(canCreate.value ? [{ key: 'create', participant: null }] : []),
])

const active = ref(0)
watch(normalized, () => (active.value = 0))
watch(open, (value) => {
  if (!value) search.value = ''
  active.value = 0
})

const uid = useId()
const listId = `participant-picker-${uid}`
const optionId = (key: string) => `${listId}-${key}`

const toggle = (participant: ParticipantBrief) => {
  emit(
    'change',
    selectedIds.value.has(participant.id)
      ? props.participants.filter((item) => item.id !== participant.id)
      : [...props.participants, participant],
  )
}

const attach = (participant: ParticipantBrief) => {
  if (!selectedIds.value.has(participant.id)) emit('change', [...props.participants, participant])
}

const createOpen = ref(false)
const createName = ref('')
const cardOpen = ref(false)
const cardId = ref<string | null>(null)
const cardFocusDescription = ref(false)

const openCard = (id: string, focusDescription = false) => {
  cardId.value = id
  cardFocusDescription.value = focusDescription
  cardOpen.value = true
}

const choose = (option: Option) => {
  if (option.participant) {
    toggle(option.participant)
    return
  }
  createName.value = normalized.value
  open.value = false
  createOpen.value = true
}

const onCreated = (participant: Participant) => {
  attach(brief(participant))
  openCard(participant.id, true)
}

// The name is taken by an external participant already (409 on create): attach that one instead.
const onExisting = async (id: string) => {
  try {
    const { data: participant } = await participantsRetrieve({ client, throwOnError: true, path: { item_id: id } })
    attach(brief(participant))
  } catch {
    toast.error('Не удалось добавить участника')
  }
}

const onKeydown = (event: KeyboardEvent) => {
  const count = options.value.length
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    if (!count) return
    active.value = (active.value + (event.key === 'ArrowDown' ? 1 : count - 1)) % count
    void nextTick(() =>
      document.getElementById(optionId(options.value[active.value]!.key))?.scrollIntoView({ block: 'nearest' }),
    )
  } else if (event.key === 'Enter') {
    event.preventDefault()
    if (pending.value || event.isComposing) return
    const option = options.value[active.value]
    if (option) choose(option)
  }
}
</script>
