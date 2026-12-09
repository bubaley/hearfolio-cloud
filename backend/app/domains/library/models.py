from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, cast
from uuid import UUID

from loguru import logger
from tortoise import fields
from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.contrib.postgres.fields import TSVectorField
from tortoise.expressions import Q, Subquery
from tortoise.signals import post_delete, post_save, pre_delete
from tortoise.transactions import in_transaction

from app.core.models import BaseModel
from app.core.scope import Scope
from app.core.settings import settings
from app.core.utils.date_utils import as_utc, utcnow
from app.domains.organization.models import Organization, OrganizationUser
from app.domains.user.models import User


def _member_organizations(user_id: UUID) -> Q:
    # A subquery instead of 'organization__org_users__user_id': one EXISTS-like filter, no row multiplication.
    return Q(organization_id__in=Subquery(OrganizationUser.filter(user_id=user_id).values('organization_id')))


def _member_organizations_of_recording(user_id: UUID) -> Q:
    member_org_ids = OrganizationUser.filter(user_id=user_id).values('organization_id')
    return Q(recording__organization_id__in=Subquery(member_org_ids))


def _member_organizations_of_project(user_id: UUID) -> Q:
    member_org_ids = OrganizationUser.filter(user_id=user_id).values('organization_id')
    return Q(project__organization_id__in=Subquery(member_org_ids))


# The tenant scopes below only keep rows inside the caller's organizations. Who sees which project or
# recording inside an organization is decided by ProjectService.visible_projects / RecordingAccess.visible.


class Project(BaseModel):
    organization = fields.ForeignKeyField('models.Organization', related_name='projects', on_delete=fields.CASCADE)
    organization_id: UUID
    name = fields.CharField(max_length=255)
    emoji = fields.CharField(max_length=32, null=True)
    description = fields.TextField(default='')
    is_private = fields.BooleanField(default=False)
    created_by = fields.ForeignKeyField(
        'models.User', related_name='created_projects', null=True, on_delete=fields.SET_NULL
    )
    created_by_id: UUID | None
    archived_at = fields.DatetimeField(null=True)

    members: fields.ReverseRelation[ProjectMember]

    tenant_scope = Scope(user=_member_organizations, organization='organization_id')

    class Meta:
        table = 'project'
        ordering = ('name',)


class ProjectMember(BaseModel):
    project = fields.ForeignKeyField('models.Project', related_name='members', on_delete=fields.CASCADE)
    project_id: UUID
    user = fields.ForeignKeyField('models.User', related_name='project_memberships', on_delete=fields.CASCADE)
    user_id: UUID

    tenant_scope = Scope(user=_member_organizations_of_project, organization='project__organization_id')

    class Meta:
        table = 'project_member'
        unique_together = (('project', 'user'),)
        ordering = ('created_at',)


class TagColor(StrEnum):
    GRAY = 'gray'
    BROWN = 'brown'
    ORANGE = 'orange'
    YELLOW = 'yellow'
    GREEN = 'green'
    BLUE = 'blue'
    PURPLE = 'purple'
    PINK = 'pink'
    RED = 'red'


class Tag(BaseModel):
    organization = fields.ForeignKeyField('models.Organization', related_name='tags', on_delete=fields.CASCADE)
    organization_id: UUID
    name = fields.CharField(max_length=64)
    # casefold(name): uniqueness per organization is case-insensitive
    name_key = fields.CharField(max_length=64)
    color = fields.CharEnumField(TagColor, max_length=16, default=TagColor.GRAY)

    recordings: fields.ManyToManyRelation[Recording]

    tenant_scope = Scope(user=_member_organizations, organization='organization_id')

    class Meta:
        table = 'tag'
        unique_together = (('organization', 'name_key'),)
        ordering = ('name',)


class Participant(BaseModel):
    """
    A person who took part in recorded meetings. Internal: linked to a member (`user`), one per member, created and
    renamed by ParticipantService.reconcile. External: anyone else (`user` null); a member who leaves becomes one.
    """

    organization = fields.ForeignKeyField('models.Organization', related_name='participants', on_delete=fields.CASCADE)
    organization_id: UUID
    user = fields.ForeignKeyField('models.User', related_name='participants', null=True, on_delete=fields.SET_NULL)
    user_id: UUID | None
    name = fields.CharField(max_length=128)
    # casefold(name) with whitespace collapsed: duplicate check for external participants and lookups by name
    name_key = fields.CharField(max_length=128)
    # Who this is (role, company): context for the AI
    description = fields.TextField(default='')
    created_by = fields.ForeignKeyField(
        'models.User', related_name='created_participants', null=True, on_delete=fields.SET_NULL
    )
    created_by_id: UUID | None

    recordings: fields.ManyToManyRelation[Recording]

    tenant_scope = Scope(user=_member_organizations, organization='organization_id')

    class Meta:
        table = 'participant'
        # Not unique on name_key: members may share a name
        unique_together = (('organization', 'user'),)
        indexes = (('organization_id', 'name_key'),)
        ordering = ('name',)


class RecordingVisibility(StrEnum):
    ORGANIZATION = 'organization'
    PERSONAL = 'personal'


class ProjectSuggestionState(StrEnum):
    NONE = 'none'
    PENDING = 'pending'
    ACCEPTED = 'accepted'
    DISMISSED = 'dismissed'


class TitleSource(StrEnum):
    AUTO = 'auto'
    USER = 'user'


class RecordingSource(StrEnum):
    DESKTOP = 'desktop'
    ANDROID = 'android'
    WEB = 'web'
    IMPORT = 'import'


class UploadState(StrEnum):
    PENDING = 'pending'
    UPLOADING = 'uploading'
    UPLOADED = 'uploaded'
    FAILED = 'failed'


class RecordingStatus(StrEnum):
    AWAITING_UPLOAD = 'awaiting_upload'
    QUEUED = 'queued'
    TRANSCRIBING = 'transcribing'
    TRANSCRIBED = 'transcribed'
    FAILED = 'failed'


class RecordingErrorCode(StrEnum):
    """
    Library-owned values of `Recording.error_code`. The pipeline adds its own (`AIErrorCode` in the ai domain);
    the full list for clients is in docs/product.md. Codes are stable; `error_message` is a Russian fallback.
    """

    UPLOAD_SIZE_MISMATCH = 'upload_size_mismatch'


class Recording(BaseModel):
    organization = fields.ForeignKeyField('models.Organization', related_name='recordings', on_delete=fields.CASCADE)
    organization_id: UUID
    # Idempotency key from the app
    client_id = fields.UUIDField()
    created_by = fields.ForeignKeyField('models.User', related_name='recordings', null=True, on_delete=fields.SET_NULL)
    created_by_id: UUID | None
    visibility = fields.CharEnumField(RecordingVisibility, max_length=16, default=RecordingVisibility.ORGANIZATION)
    project = fields.ForeignKeyField('models.Project', related_name='recordings', null=True, on_delete=fields.SET_NULL)
    project_id: UUID | None
    suggested_project = fields.ForeignKeyField(
        'models.Project', related_name='suggested_recordings', null=True, on_delete=fields.SET_NULL
    )
    suggested_project_id: UUID | None
    project_suggestion_state = fields.CharEnumField(
        ProjectSuggestionState, max_length=16, default=ProjectSuggestionState.NONE
    )
    tags: fields.ManyToManyRelation[Tag] = fields.ManyToManyField(
        'models.Tag', related_name='recordings', through='recording_tag'
    )
    participants: fields.ManyToManyRelation[Participant] = fields.ManyToManyField(
        'models.Participant', related_name='recordings', through='recording_participant'
    )

    title = fields.CharField(max_length=255, default='')
    title_source = fields.CharEnumField(TitleSource, max_length=8, default=TitleSource.AUTO)
    recorded_at = fields.DatetimeField(db_index=True)
    duration_ms = fields.BigIntField(default=0)
    source = fields.CharEnumField(RecordingSource, max_length=16, default=RecordingSource.DESKTOP)

    audio_key = fields.CharField(max_length=512)
    audio_size = fields.BigIntField()
    audio_mime = fields.CharField(max_length=128)
    original_filename = fields.CharField(max_length=255, default='')
    upload_state = fields.CharEnumField(UploadState, max_length=16, default=UploadState.PENDING)
    # S3 multipart upload in progress (null for a single PUT)
    upload_id = fields.CharField(max_length=1024, null=True)
    upload_part_size = fields.BigIntField(null=True)

    status = fields.CharEnumField(RecordingStatus, max_length=16, default=RecordingStatus.AWAITING_UPLOAD)
    progress = fields.SmallIntField(default=0)
    segments_done = fields.IntField(default=0)
    segments_total = fields.IntField(default=0)
    transcript_text = fields.TextField(default='')
    # [{start_ms, end_ms, text}]
    transcript_segments: Any = fields.JSONField(default=list)
    # Display names by stored speaker label (`<request start ms>:<id>`): found by the AI or set by a user
    speaker_names: Any = fields.JSONField(default=dict, db_default='{}')
    transcription_model = fields.CharField(max_length=255, null=True)
    language = fields.CharField(max_length=32, null=True)
    error_code = fields.CharField(max_length=64, null=True)
    error_message = fields.CharField(max_length=2000, null=True)

    # Generated column on PostgreSQL (GIN-indexed full-text search); a plain unused column on SQLite.
    search_vector = TSVectorField(source_fields=('title', 'transcript_text'), config='simple', null=True)

    deleted_at = fields.DatetimeField(null=True, db_index=True)

    tenant_scope = Scope(user=_member_organizations, organization='organization_id')

    class Meta:
        table = 'recording'
        ordering = ('-recorded_at',)
        unique_together = (('organization', 'client_id'),)


# A stalled upload: still waiting for its audio (single PUT or multipart, not failed) and unchanged for
# UPLOAD_STALLED_AFTER_HOURS. Any change (a refreshed plan, `complete`) bumps `updated_at` and revives it.
STALLABLE_UPLOAD_STATES = (UploadState.PENDING, UploadState.UPLOADING)


def stalled_upload_cutoff() -> datetime:
    return utcnow() - timedelta(hours=settings.upload_stalled_after_hours)


def stalled_upload_q() -> Q:
    return Q(
        status=RecordingStatus.AWAITING_UPLOAD,
        upload_state__in=list(STALLABLE_UPLOAD_STATES),
        updated_at__lt=stalled_upload_cutoff(),
    )


def is_stalled_upload(status: str, upload_state: str, updated_at: datetime) -> bool:
    return (
        status == RecordingStatus.AWAITING_UPLOAD
        and upload_state in STALLABLE_UPLOAD_STATES
        and as_utc(updated_at) < stalled_upload_cutoff()
    )


class ShareLink(BaseModel):
    recording = fields.ForeignKeyField('models.Recording', related_name='share_links', on_delete=fields.CASCADE)
    recording_id: UUID
    token = fields.CharField(max_length=64, unique=True)
    include_audio = fields.BooleanField(default=True)
    include_transcript = fields.BooleanField(default=True)
    # RecordingResult ids (ai domain) exposed by the link
    result_ids: Any = fields.JSONField(default=list)
    expires_at = fields.DatetimeField(null=True)
    revoked_at = fields.DatetimeField(null=True)
    created_by = fields.ForeignKeyField('models.User', related_name='share_links', null=True, on_delete=fields.SET_NULL)
    created_by_id: UUID | None
    views = fields.IntField(default=0)

    tenant_scope = Scope(user=_member_organizations_of_recording, organization='recording__organization_id')

    class Meta:
        table = 'share_link'
        ordering = ('-created_at',)


class RecordingEventKind(StrEnum):
    CREATED = 'created'
    UPLOADED = 'uploaded'
    TRANSCRIBED = 'transcribed'
    FAILED = 'failed'
    RENAMED = 'renamed'
    MOVED = 'moved'
    TAGGED = 'tagged'
    PARTICIPANTS = 'participants'
    SHARED = 'shared'
    UNSHARED = 'unshared'
    RESULT_CREATED = 'result_created'
    RESTORED = 'restored'
    DELETED = 'deleted'


class RecordingEvent(BaseModel):
    recording = fields.ForeignKeyField('models.Recording', related_name='events', on_delete=fields.CASCADE)
    recording_id: UUID
    # null: AI / system
    actor = fields.ForeignKeyField('models.User', related_name='recording_events', null=True, on_delete=fields.SET_NULL)
    actor_id: UUID | None
    kind = fields.CharEnumField(RecordingEventKind, max_length=32)
    data: Any = fields.JSONField(default=dict)

    tenant_scope = Scope(user=_member_organizations_of_recording, organization='recording__organization_id')

    class Meta:
        table = 'recording_event'
        ordering = ('-created_at',)


# SIGNALS: the organization domain does not know the library; the library reacts to its changes here.


@pre_delete(Organization)
async def collect_organization_audio(
    sender: type[Organization], instance: Organization, using_db: BaseDBAsyncClient | None
) -> None:
    """Remember the audio of every recording before the cascade removes the rows (deleted after the delete)."""
    from app.domains.library.services.storage_cleanup import StorageCleanup

    instance.__dict__['_library_audio'] = await StorageCleanup.collect(instance.id)


@post_delete(Organization)
async def delete_organization_audio(
    sender: type[Organization], instance: Organization, using_db: BaseDBAsyncClient | None
) -> None:
    from app.domains.library.services.storage_cleanup import StorageCleanup

    keys, uploads = instance.__dict__.pop('_library_audio', ([], []))
    if keys or uploads:
        await StorageCleanup.enqueue(keys, uploads)


@post_delete(OrganizationUser)
async def drop_project_memberships(
    sender: type[OrganizationUser], instance: OrganizationUser, using_db: BaseDBAsyncClient | None
) -> None:
    """A user who leaves (or is removed from) an organization leaves its private projects too."""
    await (
        ProjectMember.filter(
            user_id=instance.user_id,
            project_id__in=Subquery(Project.filter(organization_id=instance.organization_id).values('id')),
        )
        .using_db(using_db)
        .delete()
    )


# Internal participants follow memberships and member names. ParticipantService.reconcile is idempotent; a failure
# here must not break the membership or profile change, so it is logged (the participants list reconciles again).


async def _reconcile_participants(organization_id: UUID) -> None:
    from app.domains.library.services.participant_service import ParticipantService

    try:
        # Its own transaction (a savepoint inside the caller's): a failed statement must not abort the caller's
        # PostgreSQL transaction, only roll back the reconcile.
        async with in_transaction():
            await ParticipantService.reconcile(organization_id)
    except Exception as e:
        logger.warning('Could not reconcile participants of organization {}: {}', organization_id, e)


@post_save(OrganizationUser)
async def reconcile_participants_on_join(
    sender: type[OrganizationUser],
    instance: OrganizationUser,
    created: bool,
    using_db: BaseDBAsyncClient | None,
    update_fields: list[str] | None,
) -> None:
    if created:
        await _reconcile_participants(instance.organization_id)


@post_delete(OrganizationUser)
async def reconcile_participants_on_leave(
    sender: type[OrganizationUser], instance: OrganizationUser, using_db: BaseDBAsyncClient | None
) -> None:
    """The departed member's participant becomes external and keeps its recordings."""
    await _reconcile_participants(instance.organization_id)


PARTICIPANT_NAME_FIELDS = {'first_name', 'last_name', 'email'}


@post_save(User)
async def reconcile_participant_names(
    sender: type[User],
    instance: User,
    created: bool,
    using_db: BaseDBAsyncClient | None,
    update_fields: list[str] | None,
) -> None:
    if created or (update_fields is not None and not PARTICIPANT_NAME_FIELDS.intersection(update_fields)):
        return
    organization_ids = await OrganizationUser.filter(user_id=instance.id).values_list('organization_id', flat=True)
    for organization_id in cast(list[UUID], organization_ids):
        await _reconcile_participants(organization_id)


@pre_delete(User)
async def collect_account_participants(sender: type[User], instance: User, using_db: BaseDBAsyncClient | None) -> None:
    """The database detaches a deleted account's participants (SET NULL); remember them to bump their recordings."""
    instance.__dict__['_library_participants'] = await Participant.filter(user_id=instance.id).values_list(
        'id', flat=True
    )


@post_delete(User)
async def touch_account_participants(sender: type[User], instance: User, using_db: BaseDBAsyncClient | None) -> None:
    from app.domains.library.services.participant_service import ParticipantService
    from app.domains.library.services.realtime import LibraryRealtime

    participant_ids = instance.__dict__.pop('_library_participants', [])
    if participant_ids:
        await LibraryRealtime.touch(ParticipantService.recordings_of(participant_ids))
