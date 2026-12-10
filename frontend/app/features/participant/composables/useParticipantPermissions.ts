import { useOrganizationRole } from '~/features/organization/composables/useOrganizationRole'
import type { Participant } from '../resources/participant'

type Subject = Pick<Participant, 'is_external' | 'created_by_id' | 'user_id'>

/** Who may do what with a participant; mirrors `ParticipantService`, the server still decides. */
export const useParticipantPermissions = () => {
  const { user } = useSession()
  const { isAdmin } = useOrganizationRole()
  const canEditName = (participant: Subject) =>
    participant.is_external && (isAdmin.value || participant.created_by_id === user.value?.id)
  const canEditDescription = (participant: Subject) =>
    participant.is_external ? canEditName(participant) : isAdmin.value || participant.user_id === user.value?.id
  /** Edit a member's first and last name from their card: org admins, internal participants only. */
  const canEditMemberName = (participant: Pick<Subject, 'is_external'>) => !participant.is_external && isAdmin.value
  /** Delete and merge: org admins, external participants only. */
  const canManage = (participant: Pick<Subject, 'is_external'>) => participant.is_external && isAdmin.value
  return { isAdmin, canEditName, canEditDescription, canEditMemberName, canManage }
}
