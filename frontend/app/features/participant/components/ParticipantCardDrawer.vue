<template>
  <AppDrawer
    v-model="open"
    overlay
    side="right"
    :width="440"
    :title="participant?.name ?? 'Участник'"
    description="Карточка участника встреч"
    content-class="flex flex-col gap-0 bg-background p-0"
    @open-auto-focus="onOpenAutoFocus"
  >
    <div
      v-if="error && !participant"
      class="p-6 pt-14"
    >
      <AppAlert
        tone="destructive"
        title="Не удалось загрузить участника"
      >
        <AppTextButton
          label="Повторить"
          weight="medium"
          @click="refetch()"
        />
      </AppAlert>
    </div>
    <div
      v-else-if="!participant"
      class="flex flex-col gap-4 p-6 pt-14"
      aria-label="Загрузка"
    >
      <AppSkeleton circle />
      <AppSkeleton :lines="3" />
    </div>
    <!-- One form for the name and «Кто это?»: Enter in the name saves, and so does closing the card. -->
    <form
      v-else
      class="flex flex-col"
      @submit.prevent="saveState.execute"
    >
      <header class="flex flex-col gap-3 px-6 pt-14 pb-4">
        <div class="flex items-start gap-3">
          <ParticipantAvatar
            :name="participant.name"
            :src="participant.user?.avatar_url"
            :external="participant.is_external"
            size="large"
          />
          <div class="flex min-w-0 flex-1 flex-col gap-1">
            <AppInput
              v-if="nameEditable"
              v-model="form.name"
              variant="ghost"
              :maxlength="PARTICIPANT_NAME_MAX_LENGTH"
              aria-label="Имя участника"
              class="-ml-3 [&_input]:text-lg [&_input]:font-semibold [&_input]:hover:border-border"
            />
            <h2
              v-else
              class="text-lg leading-tight font-semibold break-words"
            >
              {{ participant.name }}
            </h2>
            <div class="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
              <AppBadge
                :label="participantKindLabel(participant.is_external)"
                :tone="participant.is_external ? 'muted' : 'info'"
                variant="soft"
              />
              <AppBadge
                v-if="participant.user && participant.user.is_active === false"
                label="Заблокирован"
                tone="destructive"
                variant="soft"
              />
              <span
                v-if="participant.user"
                class="min-w-0 truncate"
                >{{ participant.user.email }}</span
              >
            </div>
          </div>
          <AppButton
            v-if="memberNameEditable"
            variant="ghost"
            size="icon"
            text-variant="muted"
            class="size-11 shrink-0 md:size-control-sm"
            :icon="Pencil"
            aria-label="Изменить имя и фамилию"
            title="Изменить имя и фамилию"
            @click="memberNameOpen = true"
          />
          <AppMenu
            v-if="manageActions.length"
            :actions="manageActions"
            align="end"
            content-class="w-60"
          >
            <template #trigger>
              <AppButton
                variant="ghost"
                size="icon"
                text-variant="muted"
                class="size-11 shrink-0 md:size-control-sm"
                :icon="Ellipsis"
                aria-label="Действия с участником"
              />
            </template>
          </AppMenu>
        </div>
        <p
          v-if="!participant.is_external"
          class="text-xs text-muted-foreground"
        >
          Имя сотрудника берётся из его профиля
        </p>
      </header>

      <div class="flex flex-col gap-3 px-6 pb-6">
        <AppTextarea
          v-if="descriptionEditable"
          :id="descriptionId"
          v-model="form.description"
          label="Кто это?"
          placeholder="Роль, компания, чем полезен контекст для заметок"
          hint="AI учитывает описание, когда разбирает встречи с этим человеком"
          :rows="5"
          auto-grow
          :maxlength="PARTICIPANT_DESCRIPTION_MAX_LENGTH"
          @keydown.meta.enter.prevent="saveState.execute"
          @keydown.ctrl.enter.prevent="saveState.execute"
        />
        <AppField
          v-else
          label="Кто это?"
        >
          <p
            class="text-sm whitespace-pre-line"
            :class="!participant.description && 'text-muted-foreground'"
          >
            {{ participant.description || 'Описания пока нет' }}
          </p>
        </AppField>
        <div
          v-if="nameEditable || descriptionEditable"
          class="flex justify-end"
        >
          <AppButton
            type="submit"
            label="Сохранить"
            :loading="saveState.loading.value"
            :disabled="!dirty || !form.name.trim()"
          />
        </div>
      </div>

      <div class="border-t border-border px-6 py-4">
        <NuxtLink
          v-if="count"
          :to="{ name: 'recordings', query: { participant: participant.id } }"
          class="-mx-2 flex min-h-11 items-center justify-between gap-2 rounded-md px-2 text-sm outline-none hover:bg-field-hover focus-visible:ring-2 focus-visible:ring-ring md:min-h-9"
          @click="open = false"
        >
          <span>{{ recordingsCountLabel(count) }} с участием</span>
          <AppIcon
            :icon="ArrowRight"
            size="xs"
            class="text-muted-foreground"
          />
        </NuxtLink>
        <p
          v-else
          class="text-sm text-muted-foreground"
        >
          {{ count === undefined ? 'Считаем записи…' : 'Пока ни в одной записи' }}
        </p>
      </div>
    </form>
  </AppDrawer>

  <ParticipantMemberNameModal
    v-model:open="memberNameOpen"
    :participant="participant ?? null"
    @updated="onMemberNameUpdated"
  />
  <ParticipantMergeModal
    v-model:open="mergeOpen"
    :source="participant ?? null"
    :count="count"
    @merged="closeDiscarding"
  />
  <ParticipantDeleteModal
    v-model:open="deleteOpen"
    :participant="participant ?? null"
    :count="count"
    @deleted="closeDiscarding"
  />
  <AppConfirmModal
    v-model="blockOpen"
    title="Заблокировать пользователя?"
    subtitle="Все активные сеансы, SSO-сессии и токены будут немедленно сброшены. Пользователь больше не сможет войти в Hearfolio."
    confirm-text="Заблокировать"
    :confirm-props="{ variant: 'destructive' }"
    :confirm="() => setMemberActive(false)"
  />
</template>

<script setup lang="ts">
import { recordingsCountLabel } from '~/features/tag/composables/useTagUsage'
import { ArrowRight, Ban, Ellipsis, Link2, Pencil, ShieldCheck, Trash2 } from '@lucide/vue'
import { useQueryCache } from '@pinia/colada'
import { usersPartialUpdate } from '~/shared/api/generated'
import type { AppMenuAction } from '~/shared/ui/app/AppMenu.vue'
import { useApiClient, useResourceItem, useResourceMutations } from '~/shared/api/useResource'
import { useOrganizationRole } from '~/features/organization/composables/useOrganizationRole'
import { participantResource, type Participant, type ParticipantForm } from '../resources/participant'
import {
  PARTICIPANT_DESCRIPTION_MAX_LENGTH,
  PARTICIPANT_NAME_MAX_LENGTH,
  participantErrorMessage,
  participantKindLabel,
} from '../composables/participantLabels'
import { useParticipantPermissions } from '../composables/useParticipantPermissions'
import { useParticipantUsage } from '../composables/useParticipantUsage'
import ParticipantAvatar from './ParticipantAvatar.vue'
import ParticipantDeleteModal from './ParticipantDeleteModal.vue'
import ParticipantMemberNameModal from './ParticipantMemberNameModal.vue'
import ParticipantMergeModal from './ParticipantMergeModal.vue'

/** Side card of one participant: name, kind, «Кто это?» for the AI, recordings, admin actions for externals. */
const props = defineProps<{
  participantId: string | null
  /** Put the cursor into «Кто это?» once the card opens (right after creating a participant). */
  focusDescription?: boolean
}>()
const open = defineModel<boolean>('open', { default: false })

const toast = useToast()
const client = useApiClient()
const queryCache = useQueryCache()
const { user: currentUser } = useSession()
const { isSuperuser } = useOrganizationRole()
const { data, error, refetch } = useResourceItem(participantResource, () => props.participantId)
const participant = computed<Participant | undefined>(() =>
  data.value && data.value.id === props.participantId ? data.value : undefined,
)
const { save } = useResourceMutations(participantResource)
// Counted only while the card is open: every recording page mounts it closed.
const { countOf } = useParticipantUsage({ enabled: open })
const count = computed(() => (participant.value ? countOf(participant.value.id) : undefined))
const { canEditName, canEditDescription, canEditMemberName, canManage } = useParticipantPermissions()

const nameEditable = computed(() => Boolean(participant.value && canEditName(participant.value)))
const descriptionEditable = computed(() => Boolean(participant.value && canEditDescription(participant.value)))
const memberNameEditable = computed(() => Boolean(participant.value && canEditMemberName(participant.value)))

// The form is copied once per record (and after each save) together with a baseline: «dirty» compares the edits with
// what was copied, so a background refetch neither marks the card dirty nor gets overwritten by a stale draft.
const form = ref(participantResource.toForm())
const baseline = ref(participantResource.toForm())
const formFor = ref<string | null>(null)
const copy = (value: Participant) => {
  form.value = participantResource.toForm(value)
  baseline.value = participantResource.toForm(value)
  formFor.value = value.id
}
watch(
  participant,
  (value) => {
    if (value && formFor.value !== value.id) copy(value)
  },
  { immediate: true },
)
const dirty = computed(
  () =>
    Boolean(formFor.value) &&
    (form.value.name.trim() !== baseline.value.name.trim() ||
      form.value.description.trim() !== baseline.value.description.trim()),
)

const persist = async (draft: ParticipantForm) => {
  try {
    const { item } = await save.mutateAsync(draft)
    return item
  } catch (reason) {
    toast.error(participantErrorMessage(reason, 'Не удалось сохранить участника'))
    throw reason
  }
}

const saveState = useActionState(async () => {
  if (!dirty.value || !form.value.name.trim()) return
  const item = await persist({ ...form.value })
  if (open.value && formFor.value === item.id) copy(item)
  toast.default('Сохранено')
})

// Closing (Escape, the backdrop, the corner button) keeps what was typed: right after creating a participant the
// card is where the user says who this is, and losing that silently would hurt.
watch(open, (value) => {
  if (value) {
    // Reopening shows the stored record, not an abandoned draft.
    formFor.value = null
    if (participant.value) copy(participant.value)
    return
  }
  if (dirty.value && form.value.name.trim() && !saveState.loading.value) {
    void persist({ ...form.value })
      .then(() => toast.default('Изменения сохранены'))
      .catch(() => undefined)
  }
})

// The record is gone (merged or deleted): a draft has nowhere to go.
const closeDiscarding = () => {
  formFor.value = null
  open.value = false
}

// «Кто это?» gets the cursor right after creating a participant: when the drawer opens if the record is there, else
// as soon as it arrives. Once per opening, so a later refetch never steals focus.
const descriptionId = useId()
const descriptionFocusPending = ref(false)
const focusDescriptionField = () => {
  const element = document.getElementById(descriptionId)
  if (!(element instanceof HTMLTextAreaElement)) return false
  element.focus()
  element.setSelectionRange(element.value.length, element.value.length)
  descriptionFocusPending.value = false
  return true
}
watch(open, (value) => (descriptionFocusPending.value = value && Boolean(props.focusDescription)), {
  immediate: true,
})
const onOpenAutoFocus = (event: Event) => {
  if (!descriptionFocusPending.value) return
  event.preventDefault()
  focusDescriptionField()
}
watch(
  () => descriptionFocusPending.value && descriptionEditable.value,
  (ready) => {
    if (ready) void nextTick(focusDescriptionField)
  },
)

const memberNameOpen = ref(false)
const onMemberNameUpdated = (updated: Participant) => {
  if (formFor.value !== updated.id) return
  form.value.name = updated.name
  baseline.value.name = updated.name
}
const mergeOpen = ref(false)
const deleteOpen = ref(false)
const blockOpen = ref(false)
const setMemberActive = async (active: boolean) => {
  const userId = participant.value?.user?.id
  if (!userId) return
  try {
    await usersPartialUpdate({ client, throwOnError: true, path: { item_id: userId }, body: { is_active: active } })
    await Promise.all([
      queryCache.invalidateQueries({ key: [participantResource.key] }),
      queryCache.invalidateQueries({ key: ['organization-users'] }),
      queryCache.invalidateQueries({ key: ['users'] }),
    ])
    toast.default(active ? 'Пользователь разблокирован' : 'Пользователь заблокирован')
    blockOpen.value = false
  } catch {
    toast.error(active ? 'Не удалось разблокировать пользователя' : 'Не удалось заблокировать пользователя')
  }
}
const canToggleBlock = computed(() =>
  Boolean(
    isSuperuser.value &&
    participant.value &&
    !participant.value.is_external &&
    participant.value.user &&
    participant.value.user.id !== currentUser.value?.id,
  ),
)
const manageActions = computed<AppMenuAction[]>(() => {
  const current = participant.value
  if (!current) return []
  if (canManage(current)) {
    return [
      { label: 'Связать с участником…', icon: Link2, action: () => void (mergeOpen.value = true) },
      {
        label: 'Удалить',
        icon: Trash2,
        destructive: true,
        separatorBefore: true,
        action: () => void (deleteOpen.value = true),
      },
    ]
  }
  if (canToggleBlock.value) {
    const active = current.user?.is_active !== false
    return [
      active
        ? {
            label: 'Заблокировать пользователя',
            icon: Ban,
            destructive: true,
            action: () => void (blockOpen.value = true),
          }
        : {
            label: 'Разблокировать пользователя',
            icon: ShieldCheck,
            action: () => void setMemberActive(true),
          },
    ]
  }
  return []
})
</script>
