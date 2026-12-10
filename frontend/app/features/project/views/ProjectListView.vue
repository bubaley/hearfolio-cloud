<template>
  <AppDocumentPage
    wide
    title="Проекты"
    description="Проекты организации, которые вам доступны. Архивные — в настройках, раздел «Проекты»"
    :icon="Folder"
  >
    <template #actions>
      <AppButton
        variant="ghost"
        :icon="Plus"
        label="Новый проект"
        text-variant="muted"
        @click="createOpen = true"
      />
    </template>
    <div class="flex flex-col gap-3">
      <AppInput
        v-if="items.length"
        v-model="search"
        is-search
        clearable
        placeholder="Найти проект"
        aria-label="Поиск проектов"
        class="sm:max-w-xs"
      />
      <AppAlert
        v-if="error && !items.length"
        tone="destructive"
        title="Не удалось загрузить проекты"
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
          v-for="row in 4"
          :key="row"
          class="flex h-14 items-center gap-3 px-2"
        >
          <AppSkeleton class="size-5" />
          <AppSkeleton
            :lines="2"
            class="max-w-xs"
          />
        </li>
      </ul>
      <!-- Rows bring their own hover padding; pull them to the column edges. -->
      <ul
        v-else-if="visible.length"
        class="-mx-2"
      >
        <ProjectListRow
          v-for="project in visible"
          :key="project.id"
          :project="project"
        />
      </ul>
      <div
        v-else
        class="py-10"
      >
        <AppResultState
          :icon="FolderOpen"
          :title="search ? 'Ничего не нашли' : 'Проектов пока нет'"
          :description="
            search ? 'Попробуйте другое название' : 'Соберите в проект записи одной команды, клиента или темы'
          "
        >
          <template
            v-if="!search"
            #actions
          >
            <AppButton
              label="Новый проект"
              :icon="Plus"
              @click="createOpen = true"
            />
          </template>
        </AppResultState>
      </div>
    </div>
  </AppDocumentPage>
</template>

<script setup lang="ts">
import { Folder, FolderOpen, Plus } from '@lucide/vue'
import { useSidebarProjects } from '../composables/useProjects'
import { useProjectCreate } from '../composables/useProjectsSidebar'
import ProjectListRow from '../components/ProjectListRow.vue'

// The sidebar's list (visible, not archived); «Новый проект» opens the modal the default layout mounts.
const { items, isLoading, error, refetch } = useSidebarProjects()
const createOpen = useProjectCreate()
const search = ref('')

const visible = computed(() => {
  const query = search.value.trim().toLocaleLowerCase('ru')
  return items.value
    .filter((project) => !query || project.name.toLocaleLowerCase('ru').includes(query))
    .sort((a, b) => a.name.localeCompare(b.name, 'ru'))
})

useHead({ title: 'Проекты' })
</script>
