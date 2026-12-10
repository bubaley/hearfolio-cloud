<template>
  <AppTooltip
    v-if="participants.length"
    :text="names"
  >
    <template #trigger>
      <span
        role="img"
        :aria-label="`Участники: ${names}`"
        class="inline-flex shrink-0 items-center -space-x-1.5"
      >
        <ParticipantAvatar
          v-for="participant in shown"
          :key="participant.id"
          :name="participant.name"
          :src="participant.avatar_url"
          :external="participant.is_external"
          :size="size"
          class="ring-2 ring-background"
        />
        <span
          v-if="rest > 0"
          class="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-muted px-1 text-xs font-medium text-muted-foreground tabular-nums ring-2 ring-background"
          >+{{ rest }}</span
        >
      </span>
    </template>
  </AppTooltip>
</template>

<script setup lang="ts">
import type { AppAvatarSize } from '~/shared/ui/app/AppAvatar.vue'
import type { ParticipantBrief } from '../resources/participant'
import ParticipantAvatar from './ParticipantAvatar.vue'

/** Overlapping initials of a meeting's participants; external ones get a dashed edge. Names are in the tooltip. */
const props = withDefaults(
  defineProps<{
    participants: ParticipantBrief[]
    /** Avatars before «+N». */
    max?: number
    size?: AppAvatarSize
  }>(),
  { max: 3, size: 'xsmall' },
)

const shown = computed(() => props.participants.slice(0, props.max))
const rest = computed(() => props.participants.length - shown.value.length)
const names = computed(() =>
  props.participants
    .map((participant) => `${participant.name}${participant.is_external ? ' (внешний)' : ''}`)
    .join(', '),
)
</script>
