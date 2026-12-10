<template>
  <AppAvatar
    :name="name"
    :src="src"
    :size="size"
    variant="soft"
    :class="external && 'border border-dashed border-muted-foreground/60'"
  />
</template>

<script setup lang="ts">
import type { AppAvatarSize } from '~/shared/ui/app/AppAvatar.vue'

/** Avatar or initials of a meeting participant; an external one (not from the organization) gets a dashed edge. */
withDefaults(defineProps<{ name: string; src?: string | null; external?: boolean; size?: AppAvatarSize }>(), {
  src: null,
  external: false,
  size: 'normal',
})
</script>
