<template>
  <li class="flex min-h-14 items-center gap-2 border-b border-border py-1.5 last:border-b-0">
    <button
      type="button"
      class="group/row -mx-1 flex min-h-11 min-w-0 flex-1 items-center gap-3 rounded-md px-1 py-1 text-left outline-none hover:bg-field-hover focus-visible:ring-2 focus-visible:ring-ring"
      :aria-label="`Открыть карточку: ${participant.name}`"
      @click="emit('open')"
    >
      <ParticipantAvatar
        :name="participant.name"
        :src="participant.user?.avatar_url"
        :external="participant.is_external"
      />
      <span class="flex min-w-0 flex-1 flex-col">
        <span class="truncate text-sm font-medium">{{ participant.name }}</span>
        <span
          class="truncate text-sm"
          :class="participant.description ? 'text-muted-foreground' : 'text-muted-foreground/70 italic'"
          >{{ participant.description || 'Кто это? — добавьте описание' }}</span
        >
        <span
          v-if="createdBy"
          class="truncate text-xs text-muted-foreground @2xl:hidden"
          >Добавил(а) {{ createdBy }}</span
        >
      </span>
      <span
        v-if="createdBy"
        class="hidden w-40 shrink-0 truncate text-xs text-muted-foreground @2xl:block"
        :title="`Добавил(а) ${createdBy}`"
        >{{ createdBy }}</span
      >
      <span
        v-if="count !== undefined"
        class="w-24 shrink-0 text-right text-sm whitespace-nowrap text-muted-foreground tabular-nums"
        >{{ count ? recordingsCountLabel(count) : 'нет записей' }}</span
      >
    </button>
    <AppMenu
      v-if="canManage"
      :actions="actions"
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
          :aria-label="`Действия: ${participant.name}`"
        />
      </template>
    </AppMenu>
  </li>
</template>

<script setup lang="ts">
import { recordingsCountLabel } from '~/features/tag/composables/useTagUsage'
import { Ellipsis, Link2, Trash2 } from '@lucide/vue'
import type { AppMenuAction } from '~/shared/ui/app/AppMenu.vue'
import type { Participant } from '../resources/participant'
import ParticipantAvatar from './ParticipantAvatar.vue'

defineProps<{
  participant: Participant
  /** Delete and merge (org admins). */
  canManage: boolean
  /** Recordings with the participant; undefined while loading. */
  count?: number
  /** Display name of whoever added it; null when unknown. */
  createdBy?: string | null
}>()
const emit = defineEmits<{ open: []; merge: []; delete: [] }>()

const actions: AppMenuAction[] = [
  { label: 'Связать с участником…', icon: Link2, action: () => emit('merge') },
  { label: 'Удалить', icon: Trash2, destructive: true, separatorBefore: true, action: () => emit('delete') },
]
</script>
