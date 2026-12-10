import pytest
from tortoise.transactions import in_transaction

from app.domains.library.models import (
    Participant,
    Recording,
    RecordingEvent,
    RecordingEventKind,
    RecordingVisibility,
)
from app.domains.library.services.participant_service import ParticipantService
from app.domains.organization.models import OrganizationUser
from app.domains.user.models import User


async def _internal(library, user) -> Participant:
    return await Participant.get(organization_id=library.org.id, user_id=user.id)


async def _external(library, name: str, description: str = '', created_by=None) -> Participant:
    return await Participant.create(
        organization=library.org,
        name=name,
        name_key=name.casefold(),
        description=description,
        created_by=created_by or library.author,
    )


async def _list(api_client, library, user, **params) -> list[dict]:
    response = await api_client.get('/api/v1/participants', params=params, headers=library.h(user))
    assert response.status_code == 200, response.text
    return response.json()['data']


@pytest.mark.asyncio
async def test_reconcile_creates_renames_and_detaches_members(api_client, library, user_factory):
    # Joining (the membership signal) creates an internal participant named after the profile.
    author = await _internal(library, library.author)
    assert author.name == f'{library.author.first_name} {library.author.last_name}'.strip()
    assert await Participant.filter(organization_id=library.org.id, user_id__isnull=False).count() == 3
    assert not await Participant.filter(organization_id=library.other_org.id, user_id=library.author.id).exists()

    # Idempotent; rows deleted behind its back come back.
    await Participant.filter(id=author.id).delete()
    await ParticipantService.reconcile(library.org.id)
    await ParticipantService.reconcile(library.org.id)
    assert await Participant.filter(organization_id=library.org.id, user_id=library.author.id).count() == 1

    # A profile rename follows, and the member's recordings are touched for sync.
    recording = await library.recording()
    member = await _internal(library, library.member)
    await recording.participants.add(member)
    before = (await Recording.get(id=recording.id)).updated_at
    library.member.first_name, library.member.last_name = 'Ольга', 'Петрова'
    await library.member.save(update_fields=['first_name', 'last_name'])
    member = await Participant.get(id=member.id)
    assert (member.name, member.name_key) == ('Ольга Петрова', 'ольга петрова')
    assert (await Recording.get(id=recording.id)).updated_at > before

    # Without a name the email is used.
    nameless = await user_factory()
    nameless.first_name = nameless.last_name = ''
    await nameless.save()
    await OrganizationUser.create(organization=library.org, user=nameless)
    assert (await _internal(library, nameless)).name == nameless.email

    # A removed member becomes external and keeps the recordings.
    await (await OrganizationUser.get(organization_id=library.org.id, user_id=library.member.id)).delete()
    member = await Participant.get(id=member.id)
    assert member.user_id is None
    assert await recording.participants.filter(id=member.id).exists()
    items = await _list(api_client, library, library.author, kind='external')
    assert [item['id'] for item in items] == [str(member.id)]
    assert items[0]['is_external'] is True


@pytest.mark.asyncio
async def test_list_orders_members_first_and_filters(api_client, library):
    await _external(library, 'Aaron Client')
    items = await _list(api_client, library, library.member)
    assert [item['is_external'] for item in items] == [False, False, False, True]
    internal = items[0]
    assert internal['user']['id'] == internal['user_id']

    assert [item['name'] for item in await _list(api_client, library, library.member, name='aaRON')] == ['Aaron Client']
    assert len(await _list(api_client, library, library.member, kind='internal')) == 3
    by_user = await _list(api_client, library, library.member, user_id=str(library.admin.id))
    assert [item['user_id'] for item in by_user] == [str(library.admin.id)]
    # Another organization's participants are invisible.
    assert all(
        item['organization_id'] == str(library.other_org.id)
        for item in await _list(api_client, library, library.outsider)
    )


@pytest.mark.asyncio
async def test_create_external_and_duplicate_conflict(api_client, library):
    headers = library.h(library.member)
    response = await api_client.post(
        '/api/v1/participants', json={'name': '  Иван   Клиентов ', 'description': 'CTO, Acme'}, headers=headers
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body['name'], body['is_external'], body['created_by_id']) == ('Иван Клиентов', True, str(library.member.id))

    duplicate = await api_client.post('/api/v1/participants', json={'name': 'иван клиентов'}, headers=headers)
    assert duplicate.status_code == 409
    assert duplicate.json()['error']['details']['participant_id'] == body['id']

    # A member may share a name with an external one (and vice versa).
    member_name = (await _internal(library, library.author)).name
    response = await api_client.post('/api/v1/participants', json={'name': member_name}, headers=headers)
    assert response.status_code == 201, response.text


@pytest.mark.asyncio
async def test_permissions(api_client, library):
    external = await _external(library, 'Guest', created_by=library.member)
    url = f'/api/v1/participants/{external.id}'

    # External: its creator and admins edit; other members cannot.
    assert (await api_client.patch(url, json={'name': 'Guest 2'}, headers=library.h(library.author))).status_code == 403
    response = await api_client.patch(url, json={'name': 'Guest 2'}, headers=library.h(library.member))
    assert response.status_code == 200, response.text
    assert (await api_client.patch(url, json={'description': 'x'}, headers=library.h(library.admin))).status_code == 200
    # Deleting is for admins only.
    assert (await api_client.delete(url, headers=library.h(library.member))).status_code == 403

    # Internal: the name is read-only; the description belongs to the member and admins.
    author = await _internal(library, library.author)
    url = f'/api/v1/participants/{author.id}'
    assert (await api_client.patch(url, json={'name': 'Other'}, headers=library.h(library.admin))).status_code == 400
    assert (
        await api_client.patch(url, json={'description': 'PM'}, headers=library.h(library.member))
    ).status_code == 403
    response = await api_client.patch(url, json={'description': 'PM'}, headers=library.h(library.author))
    assert response.status_code == 200 and response.json()['description'] == 'PM'
    assert (
        await api_client.patch(url, json={'description': 'Lead'}, headers=library.h(library.admin))
    ).status_code == 200
    assert (await api_client.delete(url, headers=library.h(library.admin))).status_code == 400

    # Other organizations cannot reach it.
    assert (await api_client.get(url, headers=library.h(library.outsider))).status_code == 404

    assert (
        await api_client.delete(f'/api/v1/participants/{external.id}', headers=library.h(library.admin))
    ).status_code == 204


@pytest.mark.asyncio
async def test_merge_dedupes_and_inherits_description(api_client, library):
    source = await _external(library, 'Ольга (гость)', description='Дизайнер из агентства')
    target = await _internal(library, library.member)
    both = await library.recording(title='both')
    only_source = await library.recording(title='only source')
    for recording in (both, only_source):
        await recording.participants.add(source)
    await both.participants.add(target)

    url = f'/api/v1/participants/{source.id}/merge'
    assert (
        await api_client.post(url, json={'target_id': str(target.id)}, headers=library.h(library.member))
    ).status_code == 403
    # An internal participant cannot be the source.
    response = await api_client.post(
        f'/api/v1/participants/{target.id}/merge', json={'target_id': str(source.id)}, headers=library.h(library.admin)
    )
    assert response.status_code == 400

    response = await api_client.post(url, json={'target_id': str(target.id)}, headers=library.h(library.admin))
    assert response.status_code == 200, response.text
    assert response.json()['id'] == str(target.id)
    assert response.json()['description'] == 'Дизайнер из агентства'
    assert not await Participant.filter(id=source.id).exists()
    for recording in (both, only_source):
        assert [p.id for p in await recording.participants.all()] == [target.id]

    # A target with its own description keeps it.
    other = await _external(library, 'Other', description='Другое')
    await (await _internal(library, library.author)).update_from_dict({'description': 'Своё'}).save()
    response = await api_client.post(
        f'/api/v1/participants/{other.id}/merge',
        json={'target_id': str((await _internal(library, library.author)).id)},
        headers=library.h(library.admin),
    )
    assert response.status_code == 200 and response.json()['description'] == 'Своё'


@pytest.mark.asyncio
async def test_recording_participants_update_journal_and_filter(api_client, library):
    guest = await _external(library, 'Guest')
    member = await _internal(library, library.member)
    shared = await library.recording(title='shared')
    personal = await library.recording(title='personal', visibility=RecordingVisibility.PERSONAL)
    await personal.participants.add(guest)

    response = await api_client.patch(
        f'/api/v1/recordings/{shared.id}',
        json={'participant_ids': [str(guest.id), str(member.id)]},
        headers=library.h(library.member),
    )
    assert response.status_code == 200, response.text
    # Members first in the brief list.
    assert response.json()['participants'] == [
        {
            'id': str(member.id),
            'name': member.name,
            'user_id': str(library.member.id),
            'avatar_url': None,
            'is_external': False,
        },
        {'id': str(guest.id), 'name': 'Guest', 'user_id': None, 'avatar_url': None, 'is_external': True},
    ]
    event = await RecordingEvent.get(recording_id=shared.id, kind=RecordingEventKind.PARTICIPANTS)
    assert sorted(event.data['added']) == sorted(['Guest', member.name]) and event.data['removed'] == []

    # Unknown or foreign ids are rejected.
    foreign = await Participant.create(organization=library.other_org, name='X', name_key='x')
    response = await api_client.patch(
        f'/api/v1/recordings/{shared.id}',
        json={'participant_ids': [str(foreign.id)]},
        headers=library.h(library.member),
    )
    assert response.status_code == 400

    # The filter respects visibility: the member does not see the author's personal recording.
    def ids(response) -> list[str]:
        assert response.status_code == 200, response.text
        return [item['id'] for item in response.json()['data']]

    params = {'participant_id': str(guest.id)}
    assert ids(await api_client.get('/api/v1/recordings', params=params, headers=library.h(library.member))) == [
        str(shared.id)
    ]
    assert set(ids(await api_client.get('/api/v1/recordings', params=params, headers=library.h(library.author)))) == {
        str(shared.id),
        str(personal.id),
    }

    usage = await api_client.get('/api/v1/participants/usage', headers=library.h(library.member))
    assert {row['participant_id']: row['recordings_count'] for row in usage.json()} == {
        str(guest.id): 1,
        str(member.id): 1,
    }

    # Removing journals the names too.
    response = await api_client.patch(
        f'/api/v1/recordings/{shared.id}', json={'participant_ids': []}, headers=library.h(library.member)
    )
    assert response.status_code == 200 and response.json()['participants'] == []


@pytest.mark.asyncio
async def test_sync_and_create_carry_participants(api_client, s3, library):
    guest = await _external(library, 'Guest')
    headers = library.h(library.author)
    response = await api_client.post(
        '/api/v1/recordings',
        json={
            'client_id': '6f1c2d4e-0000-4000-8000-000000000001',
            'recorded_at': '2026-11-01T10:00:00Z',
            'audio_mime': 'audio/mp4',
            'audio_size': 1000,
            'participant_ids': [str(guest.id)],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert [p['id'] for p in response.json()['recording']['participants']] == [str(guest.id)]

    # Attached in the creating transaction: the first sync already carries them.
    response = await api_client.get('/api/v1/recordings/sync', headers=headers)
    assert response.status_code == 200, response.text
    assert [p['name'] for p in response.json()['items'][0]['participants']] == ['Guest']

    # A retry with the same client_id returns the recording as it is (participants are not applied again).
    response = await api_client.post(
        '/api/v1/recordings',
        json={
            'client_id': '6f1c2d4e-0000-4000-8000-000000000001',
            'recorded_at': '2026-11-01T10:00:00Z',
            'audio_mime': 'audio/mp4',
            'audio_size': 1000,
            'participant_ids': [],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert [p['id'] for p in response.json()['recording']['participants']] == [str(guest.id)]

    # Unknown ids are rejected before anything is created.
    response = await api_client.post(
        '/api/v1/recordings',
        json={
            'client_id': '6f1c2d4e-0000-4000-8000-000000000002',
            'recorded_at': '2026-11-01T10:00:00Z',
            'audio_mime': 'audio/mp4',
            'audio_size': 1000,
            'participant_ids': ['6f1c2d4e-0000-4000-8000-0000000000ff'],
        },
        headers=headers,
    )
    assert response.status_code == 400
    assert await Recording.filter(organization_id=library.org.id).count() == 1


@pytest.mark.asyncio
async def test_context_for_ai(library):
    recording = await library.recording()
    guest = await _external(library, 'Аня', description='  ' + 'д' * 600)
    member = await _internal(library, library.member)
    await recording.participants.add(guest, member)
    context = await ParticipantService.context(recording)
    assert [(c.name, c.is_external) for c in context] == [(member.name, False), ('Аня', True)]
    assert len(context[1].description) == 500


@pytest.mark.asyncio
async def test_reconcile_does_not_detach_a_member_who_joined_meanwhile(library, user_factory, monkeypatch):
    newcomer = await user_factory()
    await OrganizationUser.create(organization=library.org, user=newcomer)
    participant = await _internal(library, newcomer)

    # The members snapshot was taken before the newcomer joined (and its participant appeared).
    stale = [row for row in await ParticipantService._members(library.org.id) if row[0] != newcomer.id]

    async def stale_members(organization_id):
        return stale

    monkeypatch.setattr(ParticipantService, '_members', staticmethod(stale_members))
    await ParticipantService.reconcile(library.org.id)
    assert (await Participant.get(id=participant.id)).user_id == newcomer.id
    assert await Participant.filter(organization_id=library.org.id, user_id__isnull=True).count() == 0


@pytest.mark.asyncio
async def test_failed_reconcile_does_not_break_the_membership(library, user_factory, monkeypatch):
    newcomer = await user_factory()

    async def broken(organization_id):
        await Participant.raw('SELECT 1 / 0')  # fails in the database

    monkeypatch.setattr(ParticipantService, 'reconcile', broken)
    async with in_transaction():
        await OrganizationUser.create(organization=library.org, user=newcomer)
        # The caller's transaction is still usable.
        assert await OrganizationUser.filter(organization_id=library.org.id, user_id=newcomer.id).exists()
    assert await OrganizationUser.filter(organization_id=library.org.id, user_id=newcomer.id).exists()


@pytest.mark.asyncio
async def test_same_named_externals_stay_editable(api_client, library):
    member = await _internal(library, library.member)
    recording = await library.recording()
    await recording.participants.add(member)
    guest = await _external(library, member.name, created_by=library.member)
    # The member leaves: two externals now share a name.
    await (await OrganizationUser.get(organization_id=library.org.id, user_id=library.member.id)).delete()

    url = f'/api/v1/participants/{guest.id}'
    headers = library.h(library.admin)
    response = await api_client.patch(url, json={'name': member.name, 'description': 'Клиент'}, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()['description'] == 'Клиент'
    # A case-only rename keeps the key and is allowed too.
    response = await api_client.patch(url, json={'name': member.name.upper()}, headers=headers)
    assert response.status_code == 200, response.text
    # A rename onto another external's name is still a conflict.
    other = await _external(library, 'Другой')
    response = await api_client.patch(url, json={'name': ' другой '}, headers=headers)
    assert response.status_code == 409
    assert response.json()['error']['details']['participant_id'] == str(other.id)


@pytest.mark.asyncio
async def test_list_search_and_created_by(api_client, library):
    creator = await _external(library, 'Ёжик Туманный', created_by=library.member)
    items = await _list(api_client, library, library.author, name='  ёжик   туман')
    assert [item['id'] for item in items] == [str(creator.id)]
    assert items[0]['created_by']['id'] == str(library.member.id)


@pytest.mark.asyncio
async def test_filtered_lists_find_members_of_an_organization_without_participants(api_client, library):
    # An organization that predates participants: memberships exist, participant rows do not.
    await Participant.filter(organization_id=library.org.id).delete()
    library.member.first_name, library.member.last_name = 'Зинаида', 'Уникальная'
    await User.filter(id=library.member.id).update(first_name='Зинаида', last_name='Уникальная')

    items = await _list(api_client, library, library.author, name='зинаида')
    assert [item['user_id'] for item in items] == [str(library.member.id)]
    items = await _list(api_client, library, library.author, user_id=str(library.admin.id))
    assert [item['user_id'] for item in items] == [str(library.admin.id)]


@pytest.mark.asyncio
async def test_list_reconcile_is_throttled_per_organization(api_client, library, monkeypatch):
    calls: list = []

    async def counting(organization_id):
        calls.append(organization_id)

    monkeypatch.setattr(ParticipantService, 'reconcile', counting)
    await _list(api_client, library, library.author, name='x')
    await _list(api_client, library, library.author, kind='external')
    await _list(api_client, library, library.author)
    assert calls == [library.org.id]
    await _list(api_client, library, library.outsider)
    assert calls == [library.org.id, library.other_org.id]

    monkeypatch.setattr('app.domains.library.services.participant_service.RECONCILE_INTERVAL_SECONDS', 0.0)
    await _list(api_client, library, library.author)
    assert calls == [library.org.id, library.other_org.id, library.org.id]


@pytest.mark.asyncio
async def test_account_deletion_bumps_recordings_of_its_participant(library, user_factory):
    gone = await user_factory()
    await OrganizationUser.create(organization=library.org, user=gone)
    participant = await _internal(library, gone)
    recording = await library.recording()
    await recording.participants.add(participant)
    before = (await Recording.get(id=recording.id)).updated_at

    await (await User.get(id=gone.id)).delete()
    assert (await Participant.get(id=participant.id)).user_id is None
    assert (await Recording.get(id=recording.id)).updated_at > before


@pytest.mark.asyncio
async def test_admin_can_update_member_first_and_last_name_from_participant_card(api_client, library):
    member_participant = await _internal(library, library.member)
    external = await _external(library, 'Гость')
    url = f'/api/v1/participants/{member_participant.id}/member-name'

    # Regular members cannot edit another member's name.
    forbidden = await api_client.patch(
        url, json={'first_name': 'Новое', 'last_name': 'Имя'}, headers=library.h(library.author)
    )
    assert forbidden.status_code == 403

    # External participants do not have a user profile name.
    external_resp = await api_client.patch(
        f'/api/v1/participants/{external.id}/member-name',
        json={'first_name': 'Имя', 'last_name': 'Фамилия'},
        headers=library.h(library.admin),
    )
    assert external_resp.status_code == 400

    # Empty first + last name is rejected.
    empty = await api_client.patch(url, json={'first_name': '  ', 'last_name': ''}, headers=library.h(library.admin))
    assert empty.status_code == 400

    # Org admin updates both first_name and last_name; profile and participant name stay in sync.
    updated = await api_client.patch(
        url, json={'first_name': '  Елена ', 'last_name': ' Смирнова '}, headers=library.h(library.admin)
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body['name'] == 'Елена Смирнова'
    assert body['user']['first_name'] == 'Елена'
    assert body['user']['last_name'] == 'Смирнова'

    refreshed_user = await User.get(id=library.member.id)
    assert (refreshed_user.first_name, refreshed_user.last_name) == ('Елена', 'Смирнова')


@pytest.mark.asyncio
async def test_recording_participant_brief_includes_member_avatar_url(api_client, library):
    avatar = 'https://cdn.example.com/avatars/member.png'
    await User.filter(id=library.member.id).update(avatar_url=avatar)
    member_participant = await _internal(library, library.member)
    recording = await library.recording()
    await recording.participants.add(member_participant)

    response = await api_client.get(f'/api/v1/recordings/{recording.id}', headers=library.h(library.author))
    assert response.status_code == 200, response.text
    participants = response.json()['participants']
    assert len(participants) == 1
    assert participants[0]['avatar_url'] == avatar
