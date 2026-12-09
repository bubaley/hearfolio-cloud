<template>
  <li>
    <NuxtLink
      :to="{ name: 'projects-id', params: { id: project.id } }"
      class="flex min-h-14 items-center gap-3 rounded-md px-2 py-2 transition-colors outline-none hover:bg-row-hover focus-visible:ring-2 focus-visible:ring-ring"
    >
      <ProjectIcon :emoji="project.emoji" />
      <div class="min-w-0 flex-1">
        <p class="truncate text-sm font-medium">{{ project.name }}</p>
        <p
          v-if="project.description"
          class="truncate text-xs text-muted-foreground"
        >
          {{ project.description }}
        </p>
      </div>
      <span
        v-if="project.is_private"
        class="inline-flex shrink-0 items-center gap-1 text-xs text-muted-foreground"
      >
        <AppIcon
          :icon="Lock"
          size="xs"
        />
        <span>Приватный</span>
        <span
          class="hidden sm:inline"
          aria-hidden="true"
          >·</span
        >
        <span class="hidden sm:inline">{{ membersLabel }}</span>
      </span>
    </NuxtLink>
  </li>
</template>

<script setup lang="ts">
import { Lock } from '@lucide/vue'
import type { Project } from '../resources/project'
import { pluralize } from '../composables/projectLabels'
import ProjectIcon from './ProjectIcon.vue'

const props = defineProps<{ project: Project }>()

const membersLabel = computed(() => pluralize(props.project.members.length, ['участник', 'участника', 'участников']))
</script>
