<template>
  <AppDetailTemplate
    title="Пользователь"
    :resource="userResource"
  >
    <template #default="{ item, isCreating }">
      <AppAlert
        v-if="item.id && !item.is_active"
        tone="destructive"
        title="Пользователь заблокирован"
      >
        <p>Он не может входить в систему, обновлять сеанс и использовать токены.</p>
        <AppTextButton
          label="Разблокировать"
          weight="medium"
          :disabled="toggleActiveState.loading.value"
          @click="setActive(item, true)"
        />
      </AppAlert>
      <AppInput
        v-model="item.email"
        label="Электронная почта"
      />
      <AppInput
        v-model="item.first_name"
        label="Имя"
      />
      <AppInput
        v-model="item.last_name"
        label="Фамилия"
      />
      <AppInput
        v-if="isCreating"
        v-model="item.password"
        type="password"
        label="Пароль"
      />
      <div class="flex items-center gap-2">
        <AppCheckbox
          v-model="item.is_superuser"
          binary
          input-id="user-su"
        />
        <label for="user-su">Администратор сервера: создаёт пользователей и видит все организации</label>
      </div>
      <div
        v-if="item.id"
        class="-mt-1.5 flex flex-wrap items-center gap-2"
      >
        <UserChangePasswordButton :user-id="item.id" />
        <AppButton
          v-if="item.id !== currentUser?.id"
          :variant="item.is_active ? 'outline' : 'secondary'"
          :icon="item.is_active ? Ban : ShieldCheck"
          :label="item.is_active ? 'Заблокировать пользователя' : 'Разблокировать пользователя'"
          :loading="toggleActiveState.loading.value"
          @click="item.is_active ? (pendingBlock = item) : setActive(item, true)"
        />
      </div>
      <UserTokensSection
        v-if="item.id"
        :user-id="item.id"
      />
      <AppConfirmModal
        :model-value="Boolean(pendingBlock)"
        title="Заблокировать пользователя?"
        subtitle="Все активные сеансы, SSO-сессии и токены будут немедленно сброшены. Пользователь больше не сможет войти в Hearfolio."
        confirm-text="Заблокировать"
        :confirm-props="{ variant: 'destructive' }"
        :confirm="confirmBlock"
        @update:model-value="(open) => !open && (pendingBlock = null)"
      />
    </template>
  </AppDetailTemplate>
</template>

<script setup lang="ts">
import { Ban, ShieldCheck } from '@lucide/vue'
import { useQueryCache } from '@pinia/colada'
import { usersPartialUpdate } from '~/shared/api/generated'
import { useApiClient } from '~/shared/api/useResource'
import UserChangePasswordButton from '../components/UserChangePasswordButton.vue'
import UserTokensSection from '../components/UserTokensSection.vue'
import { userResource, type UserForm } from '../resources/user'

const { user: currentUser } = useSession()
const client = useApiClient()
const queryCache = useQueryCache()
const toast = useToast()

const pendingBlock = ref<UserForm | null>(null)
const toggleActiveState = useActionState(async (item: UserForm, active: boolean) => {
  if (!item.id) return
  try {
    await usersPartialUpdate({
      client,
      throwOnError: true,
      path: { item_id: item.id },
      body: { is_active: active },
    })
    item.is_active = active
    await Promise.all([
      queryCache.invalidateQueries({ key: [userResource.key] }),
      queryCache.invalidateQueries({ key: ['organization-users'] }),
      queryCache.invalidateQueries({ key: ['participants'] }),
    ])
    toast.default(active ? 'Пользователь разблокирован' : 'Пользователь заблокирован')
  } catch {
    toast.error(active ? 'Не удалось разблокировать пользователя' : 'Не удалось заблокировать пользователя')
    throw new Error('toggle_active_failed')
  }
})

const setActive = (item: UserForm, active: boolean) => void toggleActiveState.execute(item, active)
const confirmBlock = async () => {
  if (!pendingBlock.value) return
  await toggleActiveState.execute(pendingBlock.value, false)
  pendingBlock.value = null
}
</script>
