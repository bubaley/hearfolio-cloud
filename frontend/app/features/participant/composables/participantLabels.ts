import { isApiError } from '~/shared/api/client'

export const PARTICIPANT_DESCRIPTION_MAX_LENGTH = 2000
export const PARTICIPANT_NAME_MAX_LENGTH = 128

export const participantKindLabel = (isExternal: boolean) => (isExternal ? 'Внешний' : 'Сотрудник')

/** `details.participant_id` of a 409 on create: the external participant with that name. */
export const existingParticipantId = (error: unknown): string | null => {
  if (!isApiError(error, 409)) return null
  const id = error.details?.participant_id
  return typeof id === 'string' ? id : null
}

/** Russian text for participant API errors. */
export const participantErrorMessage = (error: unknown, fallback: string) => {
  if (error instanceof Error && !isApiError(error) && error.message) return error.message
  if (isApiError(error, 403)) return 'Недостаточно прав, чтобы изменить этого участника'
  if (isApiError(error, 409)) return 'Внешний участник с таким именем уже есть'
  if (isApiError(error, 404)) return 'Участник не найден — возможно, его уже удалили'
  if (isApiError(error, 422) || isApiError(error, 400)) return 'Проверьте имя и описание'
  return fallback
}
