<template>
  <div class="@container flex flex-col gap-3">
    <AppInput
      v-if="items.length > 6 || search"
      v-model="search"
      is-search
      clearable
      placeholder="Найти по имени"
      class="sm:max-w-xs"
      aria-label="Поиск внешних участников"
    />
    <AppAlert
      v-if="error && !items.length"
      tone="destructive"
      title="Не удалось загрузить участников"
    >
      <AppTextButton
        label="Повторить"
        weight="medium"
        @click="refetch()"
      />
    </AppAlert>
    <ul
      v-else-if="isLoading && !items.length"
      aria-label="Загрузка"
    >
      <li
        v-for="row in 3"
        :key="row"
        class="flex h-14 items-center gap-3 border-b border-border last:border-b-0"
      >
        <AppSkeleton circle />
        <AppSkeleton
          :lines="2"
          class="max-w-xs"
        />
      </li>
    </ul>
    <ul v-else-if="items.length">
      <ParticipantRow
        v-for="participant in items"
        :key="participant.id"
        :participant="participant"
        :can-manage="isAdmin"
        :count="countOf(participant.id)"
        :created-by="creatorName(participant)"
        @open="emit('open', participant.id)"
        @merge="openMerge(participant)"
        @delete="pendingDelete = participant"
      />
    </ul>
    <div
      v-else
      class="py-10"
    >
      <AppResultState
        :icon="UserRound"
        :title="search ? 'Никого не нашли' : 'Внешних участников пока нет'"
        :description="
          search
            ? `По запросу «${search}» никого нет`
            : 'Клиенты, кандидаты, партнёры — все, кто бывает на встречах, но не состоит в организации'
        "
      />
    </div>
    <AppButton
      v-if="hasNextPage"
      variant="ghost"
      label="Показать ещё"
      :loading="isLoading"
      class="self-start"
      @click="loadNextPage()"
    />

    <ParticipantMergeModal
      v-model:open="mergeOpen"
      :source="mergeSource"
      :count="mergeSource ? countOf(mergeSource.id) : undefined"
    />
    <ParticipantDeleteModal
      :open="Boolean(pendingDelete)"
      :participant="pendingDelete"
      :count="pendingDelete ? countOf(pendingDelete.id) : undefined"
      @update:open="(value) => !value && (pendingDelete = null)"
    />
  </div>
</template>

<script setup lang="ts">
import { UserRound } from '@lucide/vue'
import { refDebounced } from '@vueuse/core'
import { useResourceList } from '~/shared/api/useResource'
import { participantResource, type Participant } from '../resources/participant'
import { useParticipantPermissions } from '../composables/useParticipantPermissions'
import { useParticipantUsage } from '../composables/useParticipantUsage'
import ParticipantDeleteModal from './ParticipantDeleteModal.vue'
import ParticipantMergeModal from './ParticipantMergeModal.vue'
import ParticipantRow from './ParticipantRow.vue'

/** «Внешние» in settings: people from outside the organization; a row opens the card. */
const emit = defineEmits<{ open: [participantId: string] }>()

const setupStore = useSetupStore()
const { isAdmin } = useParticipantPermissions()
const { countOf } = useParticipantUsage()

const search = ref('')
const query = refDebounced(
  computed(() => search.value.trim()),
  300,
)
const enabled = () => Boolean(setupStore.state.organization)
const { items, isLoading, error, refetch, hasNextPage, loadNextPage } = useResourceList(participantResource, {
  params: () => ({ kind: 'external', ...(query.value ? { name: query.value } : {}) }),
  pageSize: 50,
  enabled,
})

const creatorName = (participant: Participant) => userDisplayName(participant.created_by) || null

const mergeOpen = ref(false)
const mergeSource = ref<Participant | null>(null)
const openMerge = (participant: Participant) => {
  mergeSource.value = participant
  mergeOpen.value = true
}

const pendingDelete = ref<Participant | null>(null)
</script>
