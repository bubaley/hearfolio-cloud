import time
from dataclasses import dataclass
from typing import Any, cast
from uuid import UUID

from tortoise.exceptions import IntegrityError
from tortoise.expressions import Case, Subquery, When
from tortoise.queryset import QuerySet
from tortoise.transactions import in_transaction

from app.core.exceptions import AppException
from app.core.schemas import ErrorCode
from app.core.utils.date_utils import utcnow
from app.domains.library.models import Participant, Recording
from app.domains.library.services.realtime import LibraryRealtime
from app.domains.library.services.visibility import LibraryVisibility
from app.domains.organization.models import OrganizationUser
from app.domains.organization.services.organization_service import OrganizationService
from app.domains.user.models import User

PARTICIPANT_NAME_MAX_LENGTH = 128
CONTEXT_LIMIT = 30
CONTEXT_DESCRIPTION_MAX_LENGTH = 500
# How often a list call re-runs reconcile per organization (per process; reconcile is idempotent across workers)
RECONCILE_INTERVAL_SECONDS = 30.0
_reconciled_at: dict[UUID, float] = {}


@dataclass(frozen=True)
class ParticipantContext:
    """What the AI pipeline is told about one participant of a recording."""

    name: str
    description: str
    is_external: bool


class ParticipantService:
    """
    Meeting participants of the organization. Internal ones mirror members (one per member, name synced from the
    profile, kept by `reconcile`); external ones are created by any member. Edit an external: org admins and its
    creator; an internal's description: org admins and that member. Delete and merge: org admins, externals only.
    """

    # NAMES

    @staticmethod
    def normalize_name(name: str) -> str:
        return ' '.join(name.split())[:PARTICIPANT_NAME_MAX_LENGTH]

    @classmethod
    def name_key(cls, name: str) -> str:
        return cls.normalize_name(name).casefold()

    @classmethod
    def member_name(cls, first_name: str, last_name: str, email: str) -> str:
        return cls.normalize_name(f'{first_name} {last_name}') or cls.normalize_name(email)

    # QUERIES

    @staticmethod
    def ordered(queryset: QuerySet[Participant]) -> QuerySet[Participant]:
        """Internal participants first, then by name."""
        return queryset.annotate(external_rank=Case(When(user_id__isnull=True, then='1'), default='0')).order_by(
            'external_rank', 'name_key', 'name'
        )

    @staticmethod
    async def usage(user: User, organization_id: UUID) -> dict[UUID, int]:
        """Recordings per participant among the ones the user can see (participants without any are absent)."""
        rows = await (
            LibraryVisibility.recordings(user, organization_id)
            .filter(participants__id__isnull=False)
            .values_list('id', 'participants__id')
        )
        counts: dict[UUID, set[UUID]] = {}
        for recording_id, participant_id in rows:
            counts.setdefault(participant_id, set()).add(recording_id)
        return {participant_id: len(recordings) for participant_id, recordings in counts.items()}

    @staticmethod
    def recordings_of(participant_ids: list[UUID]) -> QuerySet[Recording]:
        return Recording.filter(id__in=Subquery(Recording.filter(participants__id__in=participant_ids).values('id')))

    @classmethod
    async def recording_ids(cls, participant_ids: list[UUID]) -> list[UUID]:
        return cast(list[UUID], await cls.recordings_of(participant_ids).values_list('id', flat=True))

    @staticmethod
    async def validate_ids(participant_ids: list[UUID], organization_id: UUID) -> list[Participant]:
        unique_ids = list(dict.fromkeys(participant_ids))
        participants = await Participant.filter(organization_id=organization_id, id__in=unique_ids)
        if len(participants) != len(unique_ids):
            raise AppException.from_attrs(ErrorCode.VALIDATION_ERROR, 'Participant not found')
        return participants

    @staticmethod
    async def set_for_recording(recording: Recording, participants: list[Participant]) -> dict[str, Any] | None:
        """Replace the recording's participants; returns the journal data (`added`/`removed` names) or None."""
        current = {participant.id: participant for participant in await recording.participants.all()}
        wanted = {participant.id: participant for participant in participants}
        added = [participant for participant_id, participant in wanted.items() if participant_id not in current]
        removed = [participant for participant_id, participant in current.items() if participant_id not in wanted]
        if removed:
            await recording.participants.remove(*removed)
        if added:
            await recording.participants.add(*added)
        if not added and not removed:
            return None
        return {'added': [p.name for p in added], 'removed': [p.name for p in removed]}

    @staticmethod
    async def context(recording: Recording) -> list[ParticipantContext]:
        """Participants of a recording for AI prompts: internal first, then by name; at most 30."""
        participants = await recording.participants.all()
        participants.sort(key=lambda p: (p.user_id is None, p.name_key, p.name))
        return [
            ParticipantContext(
                name=participant.name,
                description=participant.description.strip()[:CONTEXT_DESCRIPTION_MAX_LENGTH],
                is_external=participant.user_id is None,
            )
            for participant in participants[:CONTEXT_LIMIT]
        ]

    # RECONCILE

    @staticmethod
    async def _members(organization_id: UUID) -> list[tuple[UUID, str, str, str]]:
        return await OrganizationUser.filter(organization_id=organization_id).values_list(
            'user_id', 'user__first_name', 'user__last_name', 'user__email'
        )

    @classmethod
    async def ensure_reconciled(cls, organization_id: UUID) -> None:
        """
        Reconcile at most once per RECONCILE_INTERVAL_SECONDS per organization: makes internal participants exist
        for organizations that predate them and repairs drift the membership/profile signals missed.
        """
        now = time.monotonic()
        last = _reconciled_at.get(organization_id)
        if last is not None and now - last < RECONCILE_INTERVAL_SECONDS:
            return
        await cls.reconcile(organization_id)
        _reconciled_at[organization_id] = now

    @classmethod
    async def reconcile(cls, organization_id: UUID) -> None:
        """
        Make internal participants match the memberships, idempotently: a member without one gets one, a member's
        name follows the profile (first + last name, else email), a participant whose member left becomes external
        and keeps its recordings. Recordings of renamed or departed participants are touched for sync.
        """
        # Linked participants are read before the members: a member who joins in between already has a membership,
        # so the insert below hits the unique constraint instead of creating a second participant.
        linked = {
            participant.user_id: participant
            for participant in await Participant.filter(organization_id=organization_id, user_id__isnull=False)
        }
        members = await cls._members(organization_id)
        names = {user_id: cls.member_name(first, last, email) for user_id, first, last, email in members}
        changed: list[UUID] = []

        # Departure is decided by the database at UPDATE time, not by the snapshot above: a member who joins between
        # the reads is never detached (that would leave a permanent external duplicate).
        current_members = Subquery(OrganizationUser.filter(organization_id=organization_id).values('user_id'))
        departed = [participant.id for user_id, participant in linked.items() if user_id not in names]
        if departed:
            detached = (
                await Participant.filter(id__in=departed, user_id__isnull=False)
                .exclude(user_id__in=current_members)
                .values_list('id', flat=True)
            )
            if detached:
                await (
                    Participant.filter(id__in=detached)
                    .exclude(user_id__in=current_members)
                    .update(user_id=None, updated_at=utcnow())
                )
                changed += cast(list[UUID], detached)

        for user_id, name in names.items():
            participant = linked.get(user_id)
            if participant is None:
                try:
                    # A savepoint inside an outer transaction (membership signals): a concurrent insert of the same
                    # member only rolls this back.
                    async with in_transaction():
                        await Participant.create(
                            organization_id=organization_id, user_id=user_id, name=name, name_key=name.casefold()
                        )
                except IntegrityError:
                    pass
            elif participant.name != name:
                await Participant.filter(id=participant.id).update(
                    name=name, name_key=name.casefold(), updated_at=utcnow()
                )
                changed.append(participant.id)

        if changed:
            await LibraryRealtime.touch(cls.recordings_of(changed))

    # USER WORKFLOWS

    @classmethod
    async def _find_external_duplicate(cls, participant: Participant) -> Participant | None:
        queryset = Participant.filter(
            organization_id=participant.organization_id, user_id__isnull=True, name_key=participant.name_key
        )
        if participant.id is not None and participant._saved_in_db:
            queryset = queryset.exclude(id=participant.id)
        return await queryset.first()

    @classmethod
    async def _prepare_external(cls, participant: Participant) -> None:
        participant.name = cls.normalize_name(participant.name)
        if not participant.name:
            raise AppException.from_attrs(ErrorCode.VALIDATION_ERROR, 'Participant name is empty')
        participant.name_key = participant.name.casefold()
        duplicate = await cls._find_external_duplicate(participant)
        if duplicate is not None:
            raise AppException.from_attrs(
                ErrorCode.CONFLICT,
                'An external participant with this name already exists',
                details={'participant_id': str(duplicate.id)},
            )

    @classmethod
    async def create(cls, participant: Participant, actor: User) -> Participant:
        """Always external; any member may create one."""
        participant.user_id = None
        participant.created_by_id = actor.id
        participant.description = (participant.description or '').strip()
        await cls._prepare_external(participant)
        await participant.save()
        return participant

    @staticmethod
    async def is_admin(actor: User, participant: Participant) -> bool:
        return await OrganizationService.is_admin(actor, participant.organization_id)

    @classmethod
    async def validate_update(cls, participant: Participant, changes: dict[str, Any], actor: User) -> None:
        if participant.user_id is None:
            if participant.created_by_id != actor.id and not await cls.is_admin(actor, participant):
                raise AppException.from_attrs(
                    ErrorCode.FORBIDDEN, 'Only organization admins and its creator can change this participant'
                )
            return
        name = changes.get('name')
        if name is not None and cls.normalize_name(name) != participant.name:
            raise AppException.from_attrs(
                ErrorCode.VALIDATION_ERROR, "A member's participant name follows their profile"
            )
        if participant.user_id != actor.id and not await cls.is_admin(actor, participant):
            raise AppException.from_attrs(
                ErrorCode.FORBIDDEN, 'Only organization admins and the member can change this participant'
            )

    @classmethod
    async def update(cls, participant: Participant, changes: dict[str, Any], actor: User) -> Participant:
        await cls.validate_update(participant, changes, actor)
        fields: list[str] = []
        name_changed = False
        if participant.user_id is None and changes.get('name') is not None:
            name = cls.normalize_name(changes['name'])
            # An unchanged name is not checked for duplicates: two externals may already share one (a departed
            # member next to an external of the same name) and must stay editable.
            if name != participant.name:
                participant.name = name
                if name.casefold() != participant.name_key:
                    await cls._prepare_external(participant)
                fields += ['name', 'name_key']
                name_changed = True
        if changes.get('description') is not None:
            description = changes['description'].strip()
            if description != participant.description:
                participant.description = description
                fields.append('description')
        if fields:
            participant.updated_at = utcnow()
            await participant.save(update_fields=[*fields, 'updated_at'])
        if name_changed:
            await LibraryRealtime.touch(cls.recordings_of([participant.id]))
        return participant

    @classmethod
    async def update_member_name(
        cls, participant: Participant, first_name: str, last_name: str, actor: User
    ) -> Participant:
        """Change an internal participant's first and last name (updates their user profile). Org admins only."""
        if not await cls.is_admin(actor, participant):
            raise AppException.from_attrs(ErrorCode.FORBIDDEN, 'Only organization admins can do this')
        if participant.user_id is None:
            raise AppException.from_attrs(ErrorCode.VALIDATION_ERROR, 'Only member participants have a profile name')
        normalized_first = cls.normalize_name(first_name)
        normalized_last = cls.normalize_name(last_name)
        if not normalized_first and not normalized_last:
            raise AppException.from_attrs(ErrorCode.VALIDATION_ERROR, 'First name or last name is required')
        user = await User.get_or_none(id=participant.user_id)
        if user is None:
            raise AppException.from_attrs(ErrorCode.NOT_FOUND, 'User not found')
        if user.first_name != normalized_first or user.last_name != normalized_last:
            user.first_name = normalized_first
            user.last_name = normalized_last
            user.updated_at = utcnow()
            await user.save(update_fields=['first_name', 'last_name', 'updated_at'])
        return await Participant.get(id=participant.id)

    @classmethod
    async def validate_manage(cls, participant: Participant, actor: User) -> None:
        if not await cls.is_admin(actor, participant):
            raise AppException.from_attrs(ErrorCode.FORBIDDEN, 'Only organization admins can do this')
        if participant.user_id is not None:
            raise AppException.from_attrs(
                ErrorCode.VALIDATION_ERROR, "A member's participant cannot be deleted or merged"
            )

    @classmethod
    async def delete(cls, participant: Participant, actor: User) -> None:
        await cls.validate_manage(participant, actor)
        async with in_transaction():
            recording_ids = await cls.recording_ids([participant.id])
            await participant.delete()
        await LibraryRealtime.touch(Recording.filter(id__in=recording_ids))

    @classmethod
    async def merge(cls, source: Participant, target: Participant, actor: User) -> Participant:
        """
        An external participant turns out to be `target` (typically a new member): every recording of `source`
        gets `target`, `target` inherits the description if it has none, `source` is deleted.
        """
        await cls.validate_manage(source, actor)
        if source.organization_id != target.organization_id:
            raise AppException.from_attrs(ErrorCode.NOT_FOUND, 'Participant not found')
        if source.id == target.id:
            raise AppException.from_attrs(ErrorCode.VALIDATION_ERROR, 'Cannot merge a participant into itself')
        async with in_transaction():
            recording_ids = await cls.recording_ids([source.id])
            if recording_ids:
                # Only ids are loaded; `add` skips the recordings that already have the target.
                await target.recordings.add(*await Recording.filter(id__in=recording_ids).only('id'))
            if not target.description.strip() and source.description.strip():
                target.description = source.description
                target.updated_at = utcnow()
                await target.save(update_fields=['description', 'updated_at'])
            await source.delete()
        await LibraryRealtime.touch(Recording.filter(id__in=recording_ids))
        return target
