<template>
  <AppAvatar
    :name="name"
    :size="size"
    variant="soft"
    :class="external && 'border border-dashed border-muted-foreground/60'"
  />
</template>

<script setup lang="ts">
import type { AppAvatarSize } from '~/shared/ui/app/AppAvatar.vue'

/** Initials of a meeting participant; an external one (not from the organization) gets a dashed edge. */
withDefaults(defineProps<{ name: string; external?: boolean; size?: AppAvatarSize }>(), {
  external: false,
  size: 'normal',
})
</script>
