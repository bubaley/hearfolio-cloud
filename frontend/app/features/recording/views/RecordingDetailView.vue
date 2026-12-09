<template>
  <AppDocumentPage ref="page">
    <template
      v-if="!recording"
      #state
    >
      <div
        v-if="error"
        class="flex min-h-[60vh] items-center justify-center"
      >
        <div class="w-full max-w-sm">
          <AppResultState
            v-if="isApiError(error, 404)"
            :icon="SearchX"
            title="Запись не найдена"
            description="Её удалили, сделали личной или перенесли в проект, к которому у вас нет доступа"
          >
            <template #actions>
              <AppButton
                variant="outline"
                label="Ко всем записям"
                :to="{ name: 'recordings' }"
              />
            </template>
          </AppResultState>
          <AppResultState
            v-else
            :icon="CircleAlert"
            tone="destructive"
            title="Не удалось открыть запись"
            description="Проверьте подключение и попробуйте ещё раз"
          >
            <template #actions>
              <AppButton
                variant="outline"
                label="Повторить"
                :icon="RotateCcw"
                @click="refetch()"
              />
            </template>
          </AppResultState>
        </div>
      </div>
      <div
        v-else
        class="flex flex-col gap-6"
        aria-busy="true"
        aria-label="Загрузка записи"
      >
        <AppSkeleton class="h-9 w-32" />
        <AppSkeleton class="h-9 w-3/4" />
        <div class="flex flex-col gap-3">
          <div
            v-for="row in 4"
            :key="row"
            class="flex gap-6"
          >
            <AppSkeleton class="h-4 w-24" />
            <AppSkeleton class="h-4 w-40" />
          </div>
        </div>
        <AppSkeleton :lines="6" />
      </div>
    </template>

    <!-- Top bar: the way back and the recording's name on the left, its actions on the right. -->
    <template #lead>
      <AppButton
        variant="ghost"
        size="sm"
        text-variant="muted"
        :icon="ArrowLeft"
        :label="backLabel"
        class="max-w-48 shrink-0 max-md:h-11 [&>span]:truncate"
        @click="goBack"
      />
      <template v-if="recording">
        <AppIcon
          :icon="ChevronRight"
          size="xs"
          class="shrink-0 opacity-60 max-md:hidden"
        />
        <span class="truncate px-1 text-foreground max-md:hidden">{{ title }}</span>
      </template>
    </template>
    <template
      v-if="recording"
      #actions
    >
      <SharePopover
        v-model:open="shareOpen"
        :recording-id="recording.id"
        :results="resultsState.results.value"
      />
      <AppMenu
        :actions="menuActions"
        align="end"
      >
        <template #trigger>
          <AppButton
            variant="ghost"
            size="icon"
            text-variant="muted"
            class="size-11 md:size-control-md"
            :icon="Ellipsis"
            aria-label="Действия с записью"
          />
        </template>
      </AppMenu>
    </template>

    <template
      v-if="recording"
      #heading
    >
      <RecordingTitle
        :title="recording.title"
        :placeholder="title"
        @save="(value) => save({ title: value })"
      />
    </template>

    <template v-if="recording">
      <RecordingProperties
        :recording="recording"
        :is-author="isAuthor"
        @project="moveTo"
        @tags="setTags"
        @participants="setParticipants"
        @visibility="(value) => save({ visibility: value })"
      />
      <RecordingNotices
        :recording="recording"
        :retry="() => mutations.retry(recording!.id)"
        :can-delete="canDelete"
        @delete="deleteOpen = true"
        @suggestion="(accept) => mutations.answerSuggestion(recording!.id, accept)"
      />

      <AppTabs
        v-model="tab"
        query-key="tab"
        :tabs="tabs"
        aria-label="Разделы записи"
        content-class="pt-6"
      >
        <AppTabPanel tab-value="transcript">
          <TranscriptView
            v-if="recording.transcript_segments.length || recording.transcript_text"
            :segments="paragraphs"
            :text="recording.transcript_text"
            :player="player"
            :scroller="scroller ?? null"
            :highlight="highlight"
            :focus-ms="focusMs"
            :speaker-names="recording.speaker_names"
            editable-speakers
            @rename-speaker="renameSpeaker"
          />
          <DetailEmptyState
            v-else
            :icon="processing ? Sparkles : FileAudio"
            :title="processing ? 'Текст появится здесь' : 'Расшифровки нет'"
            :description="
              processing
                ? 'Расшифровка идёт по частям — первые фразы покажутся, как только будет готова первая часть'
                : recording.status === 'failed'
                  ? 'Расшифровка не удалась — нажмите «Повторить» выше'
                  : 'Запустите расшифровку из меню «…» → «Расшифровать заново»'
            "
          />
        </AppTabPanel>
        <AppTabPanel tab-value="summary">
          <ResultsPanel
            :recording="recording"
            :state="resultsState"
            :user-id="userId"
            :is-admin="isAdmin"
          />
        </AppTabPanel>
        <AppTabPanel tab-value="history">
          <div class="flex flex-col gap-8">
            <RecordingUsagePanel
              v-if="isAdmin"
              :recording-id="recording.id"
            />
            <EventsList
              :state="eventsState"
              :model="recording.transcription_model"
            />
          </div>
        </AppTabPanel>
      </AppTabs>
    </template>

    <template
      v-if="recording && recording.upload_state === 'uploaded'"
      #footer
    >
      <AudioPlayer
        :player="player"
        class="shrink-0"
      />
    </template>

    <RetranscribeModal
      v-model="retranscribeOpen"
      :submit="(model) => mutations.retranscribe(recordingId, model)"
    />
    <AppConfirmModal
      v-model="deleteOpen"
      title="Удалить запись?"
      :subtitle="`«${title}» пропадёт у всех и переместится в корзину. Автор или администратор сможет восстановить её в течение ${daysLabel(trashDays)}, потом запись удалится навсегда вместе с аудио`"
      confirm-text="Удалить"
      :confirm-props="{ variant: 'destructive' }"
      :confirm="confirmDelete"
    />
  </AppDocumentPage>
</template>

<script setup lang="ts">
import { useClipboard } from '@vueuse/core'
import {
  ArrowLeft,
  AudioLines,
  ChevronRight,
  CircleAlert,
  Copy,
  Download,
  Ellipsis,
  FileAudio,
  FileText,
  Lock,
  RotateCcw,
  SearchX,
  Share2,
  Sparkles,
  Trash2,
  Users,
} from '@lucide/vue'
import { recordingsAudio } from '~/shared/api/generated'
import DetailEmptyState from '../components/detail/DetailEmptyState.vue'
import RecordingUsagePanel from '~/features/ai/components/RecordingUsagePanel.vue'
import { transcriptParagraphs } from '../utils/transcriptParagraphs'
import { isApiError } from '~/shared/api/client'
import { useApiClient, useResourceItem } from '~/shared/api/useResource'
import type { AppMenuAction } from '~/shared/ui/app/AppMenu.vue'
import { useOrganizationRole } from '~/features/organization/composables/useOrganizationRole'
import {
  recordingResource,
  type ParticipantBrief,
  type RecordingDetail,
  type RecordingPatch,
  type TagBrief,
} from '../resources/recording'
import type { ProjectBrief } from '~/features/project/resources/project'
import { useAudioPlayer } from '../composables/useAudioPlayer'
import { useRecordingAudio, useRecordingEvents, useRecordingResults } from '../composables/useRecordingDetail'
import { isProcessing, recordingTitle } from '../composables/useRecordingLabels'
import {
  daysLabel,
  recordingErrorMessage,
  useRecordingMutations,
  useTrashDays,
} from '../composables/useRecordingMutations'
import { useRecordingBulk } from '../composables/useRecordingBulk'
import { usePageCommands, useRecentRecordings } from '../composables/useQuickSearch'
import { downloadText, recordingToMarkdown, recordingToText, safeFilename } from '../utils/recordingExport'
import AudioPlayer from '../components/detail/AudioPlayer.vue'
import EventsList from '../components/detail/EventsList.vue'
import RecordingNotices from '../components/detail/RecordingNotices.vue'
import RecordingProperties from '../components/detail/RecordingProperties.vue'
import RecordingTitle from '../components/detail/RecordingTitle.vue'
import ResultsPanel from '../components/detail/ResultsPanel.vue'
import RetranscribeModal from '../components/detail/RetranscribeModal.vue'
import SharePopover from '../components/detail/SharePopover.vue'
import TranscriptView from '../components/detail/TranscriptView.vue'

const route = useRoute()
const router = useRouter()
const client = useApiClient()
const toast = useToast()
const { user } = useSession()
const { isAdmin } = useOrganizationRole()
const { formatDate } = useDate()
const mutations = useRecordingMutations()
const trashDays = useTrashDays()

const recordingId = computed(() => String(route.params.id))
const { data, error, refetch } = useResourceItem(recordingResource, recordingId)
// Retrieve returns the detail schema (with the transcript); the descriptor is typed by the list rows.
const recording = computed(() => data.value as RecordingDetail | undefined)
// Older recordings stored single sentences; show one speaker's continuous speech as one paragraph.
const paragraphs = computed(() => transcriptParagraphs(recording.value?.transcript_segments ?? []))

const userId = computed(() => user.value?.id ?? null)
const isAuthor = computed(() => Boolean(recording.value && recording.value.created_by_id === userId.value))
const canDelete = computed(() => isAuthor.value || isAdmin.value)
const title = computed(() => (recording.value ? recordingTitle(recording.value) : 'Запись'))
const processing = computed(() => Boolean(recording.value && isProcessing(recording.value.status)))

useHead({ title: () => title.value })

const resultsState = useRecordingResults(recordingId)
const tab = ref('transcript')
const eventsState = useRecordingEvents(recordingId, () => tab.value === 'history')
const tabs = computed(() => {
  const count = resultsState.results.value.length
  return [
    { label: 'Расшифровка', value: 'transcript' },
    { label: count ? `Саммари · ${count}` : 'Саммари', value: 'summary' },
    { label: 'История', value: 'history' },
  ]
})

const audio = useRecordingAudio(recordingId, () => recording.value?.upload_state === 'uploaded')
const player = useAudioPlayer({
  url: () => audio.data.value,
  refresh: async () => (await audio.refetch()).data,
  title: () => title.value,
  durationMs: () => recording.value?.duration_ms ?? 0,
})
const page = ref<{ scroller?: HTMLElement }>()
const scroller = computed(() => page.value?.scroller)

// Back returns to the list the user came from (with its filters); a direct link goes to «Все записи».
const previous = String((import.meta.client && router.options.history.state.back) || '')
const fromProject = /^\/projects\/[^/?]+(\?|$)/.test(previous)
const cameFromList = fromProject || /^\/recordings(\?|$)/.test(previous)
const backLabel = fromProject ? 'Проект' : cameFromList && previous.includes('personal=1') ? 'Личные' : 'Все записи'
const goBack = () => {
  if (cameFromList) router.back()
  else void navigateTo({ name: 'recordings' })
}

const save = (body: RecordingPatch, optimistic: Partial<RecordingDetail> = {}) =>
  mutations.patch(recordingId.value, body, optimistic).catch(() => undefined)

// A speaker's name applies to every paragraph of that speaker; null goes back to «Спикер N».
const renameSpeaker = (label: string, name: string | null) => {
  const names = { ...recording.value?.speaker_names }
  if (name) names[label] = name
  else delete names[label]
  void save({ speaker_names: { [label]: name } }, { speaker_names: names })
}

const bulk = useRecordingBulk()
const moveTo = (project: ProjectBrief | null) => {
  if (recording.value) void bulk.moveToProject([recording.value], project)
}

// A search hit opens with `?q=` (highlight and cue the first matching segment); a link may carry `?t=` (ms).
const highlight = computed(() => (typeof route.query.q === 'string' ? route.query.q : ''))
const focusMs = computed(() => {
  const value = Number(route.query.t)
  return typeof route.query.t === 'string' && Number.isFinite(value) ? value : null
})

// «Недавние» in ⌘K: what was actually opened; a recording that is gone leaves the list.
const recents = useRecentRecordings()
watch(
  () => recording.value && ([recording.value.id, title.value] as const),
  (value) => {
    if (value) recents.remember({ id: value[0], title: value[1] })
  },
  { immediate: true },
)
watch(error, (value) => {
  if (isApiError(value, 404)) recents.forget(recordingId.value)
})

const shareOpen = ref(false)
usePageCommands(() => {
  const current = recording.value
  if (!current) return null
  return {
    title: 'Эта запись',
    commands: [
      {
        id: 'share',
        label: 'Поделиться',
        icon: Share2,
        keywords: 'ссылка публичная',
        run: () => {
          // Let the palette close and return focus first, or the popover closes on that focus change.
          setTimeout(() => (shareOpen.value = true), 50)
        },
      },
      ...(hasText.value
        ? [{ id: 'copy', label: 'Копировать текст', icon: Copy, keywords: 'расшифровка', run: () => void copyText() }]
        : []),
      ...(canDelete.value
        ? [
            {
              id: 'delete',
              label: 'Удалить запись',
              icon: Trash2,
              destructive: true,
              run: () => {
                deleteOpen.value = true
              },
            },
          ]
        : []),
    ],
  }
})
const setTags = (tags: TagBrief[]) => save({ tag_ids: tags.map((tag) => tag.id) }, { tags })
const setParticipants = (participants: ParticipantBrief[]) =>
  save({ participant_ids: participants.map((item) => item.id) }, { participants })

const { copy } = useClipboard({ legacy: true })
const hasText = computed(() => Boolean(recording.value?.transcript_text.trim()))
const copyText = async () => {
  await copy(recording.value?.transcript_text ?? '')
  toast.default('Текст скопирован')
}

const exportText = (kind: 'txt' | 'md') => {
  const current = recording.value
  if (!current) return
  const name = safeFilename(title.value)
  if (kind === 'txt') downloadText(`${name}.txt`, recordingToText(current, title.value), 'text/plain')
  else
    downloadText(
      `${name}.md`,
      recordingToMarkdown(
        current,
        title.value,
        formatDate(current.recorded_at, { format: 'D MMMM YYYY, HH:mm' }) ?? '',
        resultsState.results.value,
      ),
      'text/markdown',
    )
}

const downloadAudio = async () => {
  try {
    const { data: link } = await recordingsAudio({
      client,
      throwOnError: true,
      path: { item_id: recordingId.value },
      query: { download: true },
    })
    window.location.assign(link.url)
  } catch (failure) {
    toast.error(recordingErrorMessage(failure, 'Не удалось скачать аудио'))
  }
}

const retranscribeOpen = ref(false)
const deleteOpen = ref(false)

const menuActions = computed<AppMenuAction[]>(() => {
  const current = recording.value
  const uploaded = current?.upload_state === 'uploaded'
  return [
    {
      label: 'Копировать текст',
      icon: Copy,
      disabled: !hasText.value,
      action: copyText,
    },
    { label: 'Скачать аудио', icon: Download, disabled: !uploaded, action: downloadAudio },
    { label: 'Скачать .txt', icon: FileText, disabled: !hasText.value, action: () => exportText('txt') },
    { label: 'Скачать .md', icon: FileText, disabled: !hasText.value, action: () => exportText('md') },
    {
      label: 'Расшифровать заново',
      icon: AudioLines,
      separatorBefore: true,
      disabled: !uploaded || current?.status === 'transcribing',
      action: () => {
        retranscribeOpen.value = true
      },
    },
    {
      label: current?.visibility === 'personal' ? 'Сделать общей' : 'Сделать личной',
      icon: current?.visibility === 'personal' ? Users : Lock,
      hidden: !isAuthor.value,
      action: () => void save({ visibility: current?.visibility === 'personal' ? 'organization' : 'personal' }),
    },
    {
      label: 'Удалить',
      icon: Trash2,
      destructive: true,
      separatorBefore: true,
      hidden: !canDelete.value,
      action: () => {
        deleteOpen.value = true
      },
    },
  ]
})

const confirmDelete = async () => {
  const current = recording.value
  if (!current) return
  await mutations.remove(current.id, title.value)
  await navigateTo({ name: 'recordings' })
}
</script>
