import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from uuid import UUID

from loguru import logger

from app.core.services.s3_service import get_s3_service
from app.domains.ai.models import (
    AIUsageKind,
    OrganizationSettings,
    RecordingProcessing,
    RecordingResult,
    ResultStatus,
)
from app.domains.ai.services.audio_segmenter import AudioProcessingError, AudioSegmenter, Pause, SegmentRange
from app.domains.ai.services.model_catalog_service import ModelCatalogService
from app.domains.ai.services.openrouter_client import AIErrorCode, AIProviderError
from app.domains.ai.services.organization_settings_service import OrganizationSettingsService
from app.domains.ai.services.processing_lock import LockUnavailableError, ProcessingLock
from app.domains.ai.services.result_service import ResultRequest, ResultService
from app.domains.ai.services.summary_template_service import SummaryTemplateService
from app.domains.ai.services.task_kicker import GENERATE_RESULT_TASK, PROCESS_RECORDING_TASK, AITaskKicker
from app.domains.ai.services.text_task_service import TextTaskService
from app.domains.ai.services.transcription_engine import (
    NoSpeechError,
    SegmentSink,
    TranscribedSegment,
    TranscriptionEngine,
    TranscriptionError,
    long_chunk_seconds,
)
from app.domains.ai.services.usage_service import UsageRecorder
from app.domains.ai.utils.transcript_phrases import speaker_labels, speaker_transcript
from app.domains.library.models import Recording, RecordingStatus, Tag, TitleSource, UploadState
from app.domains.library.schemas import TranscriptSegmentSchema
from app.domains.library.services.participant_service import ParticipantService
from app.domains.library.services.recording_service import RecordingService, transcript_end_ms
from app.domains.library.services.visibility import LibraryVisibility
from app.domains.organization.models import Organization
from app.domains.user.models import User

# (recording, target file) -> the audio is written to `target`
AudioDownloader = Callable[[Recording, Path], Awaitable[None]]

# A transcript shorter than this (ms of audio left) is treated as complete.
RESUME_TOLERANCE_MS = 1000
CLASSIFY_TAG_CONTEXT = 300
# Redis unavailable for the lock: retry after 30 s, 60 s, 120 s, ...
LOCK_RETRY_ATTEMPTS = 5
LOCK_RETRY_DELAY_SECONDS = 30
# Which spending a post-processing step is (automatic summaries are accounted by their own generation task).
STEP_USAGE_KINDS = {
    'titled': AIUsageKind.TITLE,
    'classified': AIUsageKind.TAGS,
    'speakers_named': AIUsageKind.SPEAKERS,
}


class ProcessingFailure(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


async def download_from_s3(recording: Recording, target: Path) -> None:
    service = get_s3_service()
    try:
        await asyncio.to_thread(service.client.download_file, service.bucket, recording.audio_key, str(target))
    except Exception as e:
        logger.warning('Download of {} failed: {}', recording.audio_key, e)
        raise ProcessingFailure(AIErrorCode.STORAGE, 'Не удалось получить аудио из хранилища') from e


def clock(ms: int) -> str:
    """`41:47`, `1:23:05`: a position in the recording as users see it in the player."""
    minutes, seconds = divmod(max(ms, 0) // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes}:{seconds:02d}'


def with_fragment(message: str, segment: SegmentRange) -> str:
    """The failure message with the part of the audio it happened on; finished parts before it are kept."""
    return f'{message} (фрагмент {clock(segment.start_ms)}–{clock(segment.end_ms)})'


def _segment_dicts(segments: list[Any]) -> list[dict[str, Any]]:
    return [segment for segment in segments or [] if isinstance(segment, dict)]


def _last_end(segments: list[dict[str, Any]]) -> int:
    """Where the saved transcript's audio ends: the end of the last saved chunk, not of its last phrase."""
    return max((transcript_end_ms(segment) for segment in segments), default=0)


def _saved_chunks(segments: list[dict[str, Any]]) -> int:
    """
    How many chunks the saved segments came from: phrases of one chunk share its `chunk_end_ms`; a segment without
    it (saved before chunks had several phrases) is a chunk of its own.
    """
    marked = {segment['chunk_end_ms'] for segment in segments if 'chunk_end_ms' in segment}
    return len(marked) + sum(1 for segment in segments if 'chunk_end_ms' not in segment)


def _chunk_segments(segment: TranscribedSegment) -> list[TranscriptSegmentSchema]:
    """
    The phrases of a finished chunk, unrecognized gaps included; a silent chunk keeps one empty segment so resuming
    skips it.
    """
    if not segment.phrases:
        return [TranscriptSegmentSchema(start_ms=segment.start_ms, end_ms=segment.end_ms, text=segment.text)]
    return [
        TranscriptSegmentSchema(
            start_ms=phrase.start_ms,
            end_ms=phrase.end_ms,
            text=phrase.text,
            speaker=phrase.speaker,
            unrecognized=phrase.unrecognized or None,
        )
        for phrase in segment.phrases
    ]


def _has_text(segments: list[dict[str, Any]]) -> bool:
    return any(str(segment.get('text', '')).strip() for segment in segments)


class _PauseCache:
    """Pauses of the source, detected once and only when a plan needs them."""

    def __init__(self, segmenter: AudioSegmenter, source: Path, duration_ms: int):
        self._segmenter, self._source, self._duration_ms = segmenter, source, duration_ms
        self._pauses: list[Pause] | None = None

    async def get(self) -> list[Pause]:
        if self._pauses is None:
            self._pauses = await self._segmenter.detect_pauses(self._source, self._duration_ms)
        return self._pauses


class RecordingProcessor:
    """
    The `ai.process_recording` pipeline: transcribe (resuming after the last saved chunk), then title, tags +
    project suggestion and automatic summaries, each step at most once (`RecordingProcessing` flags). A requested
    re-transcription collects its chunks in `RecordingProcessing` and replaces the transcript only on success.
    Writes go through `RecordingService` (docs/pipeline-seam.md).
    """

    def __init__(self, *, segmenter: AudioSegmenter | None = None, download: AudioDownloader = download_from_s3):
        self.segmenter = segmenter or AudioSegmenter()
        self.download = download

    async def process(self, recording_id: UUID, *, force: bool = False, attempt: int = 0) -> None:
        """
        Run the pipeline under the per-recording lock. A request that finds the lock busy leaves a pending marker
        and returns; the holder re-checks the marker after releasing and runs again, so a «Повторить» or a
        re-transcription asked for during post-processing is never lost. Without Redis nothing runs (fail closed):
        the task is rescheduled with a growing delay, up to LOCK_RETRY_ATTEMPTS times.
        """
        name = f'recording:{recording_id}'
        try:
            while True:
                lock = ProcessingLock(name)
                if not await lock.acquire():
                    await lock.mark_pending(force)
                    # The holder may have released between the two calls; then nobody would read the marker.
                    if not await lock.acquire():
                        logger.info('Recording {} is being processed; the request runs after it', recording_id)
                        return
                # Requests that arrived before this run started are served by it.
                force = bool(await lock.take_pending()) or force
                try:
                    await self._process(recording_id, force=force, lock=lock)
                finally:
                    await self._release(lock)
                pending = await lock.take_pending()
                if pending is None:
                    return
                force = pending
        except LockUnavailableError as e:
            logger.warning('Processing lock for recording {} unavailable: {}', recording_id, e)
            if attempt >= LOCK_RETRY_ATTEMPTS:
                logger.error('Giving up on recording {} after {} lock retries', recording_id, attempt)
                return
            await AITaskKicker.kick_later(
                PROCESS_RECORDING_TASK,
                LOCK_RETRY_DELAY_SECONDS * 2**attempt,
                str(recording_id),
                force=force,
                attempt=attempt + 1,
            )

    @staticmethod
    async def _release(lock: ProcessingLock) -> None:
        try:
            await lock.release()
        except Exception as e:
            logger.warning('Processing lock release failed, it expires by itself: {}', e)

    async def _process(self, recording_id: UUID, *, force: bool, lock: ProcessingLock) -> None:
        recording = await Recording.get_or_none(id=recording_id)
        if recording is None or recording.deleted_at is not None or recording.upload_state != UploadState.UPLOADED:
            return
        settings = await OrganizationSettingsService.ensure(await Organization.get(id=recording.organization_id))
        processing, _ = await RecordingProcessing.get_or_create(recording_id=recording.id)
        try:
            if processing.retranscribe_model:
                await self._retranscribe(recording, settings, processing, lock)
            elif recording.status != RecordingStatus.TRANSCRIBED:
                if not settings.auto_transcribe and not force:
                    return
                await self._transcribe(recording, settings, lock)
        except ProcessingFailure as failure:
            await RecordingService.set_failed(recording, code=failure.code, message=failure.message)
            return
        except Exception:
            logger.exception('Processing of recording {} failed', recording.id)
            await RecordingService.set_failed(
                recording, code=AIErrorCode.INTERNAL, message='Не удалось обработать запись, попробуйте ещё раз'
            )
            return
        if recording.status == RecordingStatus.TRANSCRIBED:
            await self._post_process(recording, settings, processing)
        await self._kick_queued_results(recording)

    # TRANSCRIPTION

    def _transcription_model(self, settings: OrganizationSettings, model: str | None) -> str:
        if not settings.openrouter_api_key_encrypted:
            raise ProcessingFailure(
                AIErrorCode.NOT_CONFIGURED, 'AI не настроен: администратор не добавил ключ OpenRouter'
            )
        if not model:
            raise ProcessingFailure(AIErrorCode.NOT_CONFIGURED, 'AI не настроен: не выбрана модель для расшифровки')
        return model

    async def _transcribe(self, recording: Recording, settings: OrganizationSettings, lock: ProcessingLock) -> None:
        saved = _segment_dicts(recording.transcript_segments)
        # A resumed run keeps the model that produced the saved chunks.
        model = self._transcription_model(
            settings, recording.transcription_model if saved else settings.transcription_default_model
        )

        async def save(segment: TranscribedSegment, done: int, total: int) -> None:
            await RecordingService.save_segments(
                recording,
                _chunk_segments(segment),
                segments_done=done,
                segments_total=total,
                chunk_end_ms=segment.end_ms,
            )
            await lock.extend()

        async def discard() -> None:
            await RecordingService.discard_transcript(recording)

        await self._run(recording, settings, model, saved, save, discard)
        await RecordingService.mark_transcribed(recording, model=model)

    async def _retranscribe(
        self,
        recording: Recording,
        settings: OrganizationSettings,
        processing: RecordingProcessing,
        lock: ProcessingLock,
    ) -> None:
        model = self._transcription_model(settings, processing.retranscribe_model)
        saved = _segment_dicts(processing.retranscribe_segments)

        async def save(segment: TranscribedSegment, done: int, total: int) -> None:
            processing.retranscribe_segments = [
                *_segment_dicts(processing.retranscribe_segments),
                *(
                    {**item.model_dump(exclude_none=True), 'chunk_end_ms': segment.end_ms}
                    for item in _chunk_segments(segment)
                ),
            ]
            await processing.save(update_fields=['retranscribe_segments', 'updated_at'])
            await RecordingService.update_progress(recording, segments_done=done, segments_total=total)
            await lock.extend()

        async def discard() -> None:
            if not _has_text(_segment_dicts(processing.retranscribe_segments)):
                processing.retranscribe_segments = []
                await processing.save(update_fields=['retranscribe_segments', 'updated_at'])

        await self._run(recording, settings, model, saved, save, discard)
        segments = [TranscriptSegmentSchema(**segment) for segment in _segment_dicts(processing.retranscribe_segments)]
        await RecordingService.set_transcript(recording, segments=segments, model=model)
        processing.retranscribe_model = None
        processing.retranscribe_segments = []
        # The new transcript gets a fresh title (unless renamed by a user) and speaker names; tags and summaries stay.
        processing.titled = False
        # New speaker labels: their names are looked for again.
        processing.speakers_named = False
        await processing.save(
            update_fields=['retranscribe_model', 'retranscribe_segments', 'titled', 'speakers_named', 'updated_at']
        )

    async def _run(
        self,
        recording: Recording,
        settings: OrganizationSettings,
        model: str,
        saved: list[dict[str, Any]],
        save: SegmentSink,
        discard: Callable[[], Awaitable[None]],
    ) -> None:
        """
        Transcribe the audio after the end of `saved` chunk by chunk; `save` persists each finished chunk. When the
        model recognized nothing, `discard` drops the saved empty chunks so the next attempt asks for them again.
        """
        language = None if settings.language == 'auto' else settings.language
        saved_chunks = _saved_chunks(saved)

        async def counted(segment: TranscribedSegment, done: int, total: int) -> None:
            # Progress counts chunks over the whole recording, saved ones included, not only this run's share.
            await save(segment, saved_chunks + done, saved_chunks + total)

        with AudioSegmenter.workspace() as work_dir:
            source = work_dir / 'source'
            await self.download(recording, source)
            try:
                duration_ms = await self.segmenter.probe_duration_ms(source)
                mode = await ModelCatalogService.transcription_mode(settings, model)
                long_seconds = long_chunk_seconds(model, mode)
                pauses = _PauseCache(self.segmenter, source, duration_ms)
                segments = await self._plan(
                    pauses, duration_ms, _last_end(saved), max(long_seconds or 0, settings.segment_seconds)
                )
                segments = [SegmentRange(saved_chunks + item.index, item.start_ms, item.end_ms) for item in segments]
                await RecordingService.start_transcription(
                    recording, model=model, segments_total=saved_chunks + len(segments), language=language
                )
                if not segments:
                    return

                async def normal_chunks(segment: SegmentRange) -> list[SegmentRange]:
                    return AudioSegmenter.plan(
                        segment.end_ms, settings.segment_seconds, await pauses.get(), start_ms=segment.start_ms
                    )

                usage = UsageRecorder(
                    recording.organization_id,
                    AIUsageKind.TRANSCRIPTION,
                    recording_id=recording.id,
                    user_id=recording.created_by_id,
                )
                async with OrganizationSettingsService.build_client(settings, max_attempts=2, on_usage=usage) as client:
                    engine = TranscriptionEngine(
                        client,
                        self.segmenter,
                        model=model,
                        language=language,
                        mode=mode,
                        fallback_plan=normal_chunks if long_seconds else None,
                    )
                    await engine.transcribe(
                        source, work_dir, segments=segments, on_segment=counted, heard=_has_text(saved)
                    )
            except NoSpeechError as error:
                await discard()
                raise ProcessingFailure(error.code, error.message) from error
            except TranscriptionError as error:
                raise ProcessingFailure(error.code, with_fragment(error.message, error.segment)) from error
            except AIProviderError as error:
                raise ProcessingFailure(error.code, error.public_message) from error
            except AudioProcessingError as error:
                logger.warning('Audio processing of {} failed: {}', recording.id, error.detail)
                raise ProcessingFailure(AIErrorCode.AUDIO, error.message) from error

    @staticmethod
    async def _plan(
        pauses: _PauseCache, duration_ms: int, resume_from: int, segment_seconds: int
    ) -> list[SegmentRange]:
        """
        Chunks for the audio after `resume_from` (the end of the saved transcript), cut at pauses. Resuming never
        depends on an earlier plan: saved chunks stay as they are, whatever boundaries produced them, and only the
        rest is planned, so a run interrupted under the old fixed offsets continues seamlessly.
        """
        remaining = duration_ms - resume_from
        if remaining < RESUME_TOLERANCE_MS:
            return []
        found: list[Pause] = []
        if AudioSegmenter.needs_split(remaining, segment_seconds):
            found = await pauses.get()
        return AudioSegmenter.plan(duration_ms, segment_seconds, found, start_ms=resume_from)

    # AFTER TRANSCRIPTION

    async def _post_process(
        self, recording: Recording, settings: OrganizationSettings, processing: RecordingProcessing
    ) -> None:
        """
        Title, tags + project, speaker names, automatic summaries (which then see the names). A failed step is logged
        and left for the next run.
        """
        transcript = recording.transcript_text.strip()
        model = settings.summary_default_model
        if not transcript or not model or not settings.openrouter_api_key_encrypted:
            return
        steps = []
        if not processing.titled:
            steps.append(('titled', self._title))
        if not processing.classified:
            steps.append(('classified', self._classify))
        if not processing.speakers_named:
            steps.append(('speakers_named', self._name_speakers))
        if not processing.summarized:
            steps.append(('summarized', self._auto_summaries))
        if not steps:
            return
        usage = UsageRecorder(
            recording.organization_id, AIUsageKind.TITLE, recording_id=recording.id, user_id=recording.created_by_id
        )
        async with OrganizationSettingsService.build_client(settings, max_attempts=2, on_usage=usage) as client:
            tasks = TextTaskService(client, model)
            for flag, step in steps:
                usage.kind = STEP_USAGE_KINDS.get(flag, AIUsageKind.TITLE)
                try:
                    await step(recording, settings, tasks)
                except AIProviderError as error:
                    logger.warning(
                        'Step {} of recording {} failed: {} {}', flag, recording.id, error.code, error.detail
                    )
                    continue
                except Exception:
                    logger.exception('Step {} of recording {} failed', flag, recording.id)
                    continue
                setattr(processing, flag, True)
                await processing.save(update_fields=[flag, 'updated_at'])

    async def _title(self, recording: Recording, settings: OrganizationSettings, tasks: TextTaskService) -> None:
        if not settings.auto_title or recording.title_source == TitleSource.USER:
            return
        title = await tasks.generate_title(recording.transcript_text)
        if title:
            await RecordingService.set_title_from_ai(recording, title)

    async def _classify(self, recording: Recording, settings: OrganizationSettings, tasks: TextTaskService) -> None:
        if not settings.auto_tags and not settings.auto_project:
            return
        tag_names = (
            await Tag.filter(organization_id=recording.organization_id)
            .limit(CLASSIFY_TAG_CONTEXT)
            .values_list('name', flat=True)
        )
        author = await User.get_or_none(id=recording.created_by_id) if recording.created_by_id else None
        projects = []
        if settings.auto_project and author is not None and recording.project_id is None:
            projects = await LibraryVisibility.projects(author, recording.organization_id).filter(
                archived_at__isnull=True
            )
        result = await tasks.classify(
            recording.transcript_text, [str(name) for name in tag_names], [project.name for project in projects]
        )
        if settings.auto_tags and result.tags:
            await RecordingService.apply_ai_tags(recording, result.tags)
        if settings.auto_project and result.project:
            project = next((project for project in projects if project.name == result.project), None)
            if project is not None:
                await RecordingService.suggest_project(recording, project)

    async def _name_speakers(
        self, recording: Recording, settings: OrganizationSettings, tasks: TextTaskService
    ) -> None:
        if not settings.auto_speaker_names:
            return
        labels = speaker_labels(recording.transcript_segments)
        transcript = speaker_transcript(recording.transcript_segments)
        if not labels or not transcript:
            return
        if len(labels) < 2:
            return
        participants = await ParticipantService.context(recording)
        names = await tasks.name_speakers(transcript, labels, participants)
        if names:
            await RecordingService.add_speaker_names(recording, names)

    async def _auto_summaries(
        self, recording: Recording, settings: OrganizationSettings, tasks: TextTaskService
    ) -> None:
        templates = await SummaryTemplateService.auto_templates(recording.organization_id)
        model = settings.summary_default_model
        # A crash after creating them but before the `summarized` flag must not duplicate them on the next run.
        existing = set(
            await RecordingResult.filter(
                recording_id=recording.id, created_by_id=None, template_id__in=[template.id for template in templates]
            ).values_list('template_id', flat=True)
        )
        templates = [template for template in templates if template.id not in existing]
        if not templates or not model:
            return
        await ResultService.create(
            ResultRequest(recording=recording, templates=templates, custom_prompt=None, model=model), actor=None
        )

    async def _kick_queued_results(self, recording: Recording) -> None:
        """Results whose task was lost (a crash between creating and enqueueing) get another chance."""
        for result_id in await RecordingResult.filter(
            recording_id=recording.id, status=ResultStatus.QUEUED
        ).values_list('id', flat=True):
            await AITaskKicker.kick(GENERATE_RESULT_TASK, str(result_id))
