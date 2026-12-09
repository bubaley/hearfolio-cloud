import {
  participantsCreate,
  participantsDestroy,
  participantsList,
  participantsPartialUpdate,
  participantsRetrieve,
  type ParticipantBriefSchema,
  type ParticipantKind,
  type ParticipantReadSchema,
} from '~/shared/api/generated'
import { defineResource } from '~/shared/api/resource'

export type Participant = ParticipantReadSchema
export type ParticipantBrief = ParticipantBriefSchema
export type { ParticipantKind }
export type ParticipantForm = { id: string | null; name: string; description: string; isExternal: boolean }

export const participantResource = defineResource({
  key: 'participants',
  sdk: {
    list: participantsList,
    retrieve: participantsRetrieve,
    create: participantsCreate,
    update: participantsPartialUpdate,
    destroy: participantsDestroy,
  },
  toForm: (item?: Partial<Participant>): ParticipantForm => ({
    id: item?.id ?? null,
    name: item?.name ?? '',
    description: item?.description ?? '',
    isExternal: item?.is_external ?? true,
  }),
  toCreate: (form) => {
    const name = form.name.replace(/\s+/g, ' ').trim()
    if (!name) throw new Error('Введите имя участника')
    const description = form.description.trim()
    return description ? { name, description } : { name }
  },
  // A member's name follows their profile, so only externals send it.
  toUpdate: (form) =>
    form.isExternal
      ? { name: form.name.replace(/\s+/g, ' ').trim(), description: form.description.trim() }
      : { description: form.description.trim() },
  // Recordings carry their participants' names.
  invalidates: ['recordings'],
})
