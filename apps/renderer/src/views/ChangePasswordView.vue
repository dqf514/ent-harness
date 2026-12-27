<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'
import { useSessionStore } from '../stores/session'

const session = useSessionStore()
const router = useRouter()
const route = useRoute()
const currentPassword = ref('')
const newPassword = ref('')
const confirmation = ref('')
const loading = ref(false)
const error = ref('')
const appName = computed(() => session.meta?.app.name || 'WorkSpace')
const forced = computed(() => Boolean(session.actor?.must_change_password))

async function submit(): Promise<void> {
  error.value = ''
  if (!currentPassword.value || !newPassword.value) {
    error.value = '请填写当前密码和新密码'
    return
  }
  if (newPassword.value !== confirmation.value) {
    error.value = '两次输入的新密码不一致'
    return
  }
  if (newPassword.value.length < 8 || !/[A-Za-z]/.test(newPassword.value) || !/\d/.test(newPassword.value)) {
    error.value = '新密码需至少 8 位，并同时包含字母和数字'
    return
  }
  loading.value = true
  try {
    await api('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword.value, new_password: newPassword.value }),
    })
    await session.loadMeta()
    const redirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/') && !route.query.redirect.startsWith('//')
      ? route.query.redirect
      : '/'
    await router.replace(redirect)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '密码修改失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

async function cancel(): Promise<void> {
  if (forced.value) {
    session.logout()
    await router.replace('/login')
    return
  }
  if (window.history.state?.back) {
    router.back()
    return
  }
  const redirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/') && !route.query.redirect.startsWith('//')
    ? route.query.redirect
    : '/'
  await router.replace(redirect)
}
</script>

<template>
  <div class="password-page">
    <section class="password-card card">
      <div class="password-brand"><span class="brand-mark">{{ appName.slice(0, 1) }}</span><strong>{{ appName }}</strong></div>
      <div class="password-icon"><Icon name="lock" :size="25" /></div>
      <h1>{{ forced ? '首次登录，请设置新密码' : '修改登录密码' }}</h1>
      <p class="password-sub">{{ forced ? '初始密码仅用于首次登录。设置专属密码后，即可进入企业工作台。' : '定期更新密码可以更好地保护企业数据。' }}</p>
      <div v-if="forced" class="security-note"><Icon name="shield-check" :size="16" />新密码需至少 8 位，并同时包含字母和数字</div>
      <form @submit.prevent="submit">
        <label class="field"><span>当前密码</span><input v-model="currentPassword" type="password" autocomplete="current-password" autofocus /></label>
        <label class="field"><span>新密码</span><input v-model="newPassword" type="password" autocomplete="new-password" placeholder="至少 8 位，包含字母和数字" /></label>
        <label class="field"><span>确认新密码</span><input v-model="confirmation" type="password" autocomplete="new-password" /></label>
        <div v-if="error" class="form-error">{{ error }}</div>
        <div class="form-actions"><button class="btn" type="button" :disabled="loading" @click="cancel">取消</button><button class="btn btn-primary submit" type="submit" :disabled="loading">
          <Icon v-if="loading" name="loader" :size="16" class="spin" />
          {{ loading ? '正在保存…' : '确认' }}
        </button></div>
      </form>
    </section>
  </div>
</template>

<style scoped>
.password-page { min-height: 100vh; display: grid; place-items: center; padding: 32px 20px; background: radial-gradient(circle at 50% 0%, var(--accent-soft), transparent 48%), var(--bg-canvas); }
.password-card { width: min(100%, 480px); padding: 34px 38px 28px; }
.password-brand { display: flex; align-items: center; gap: 9px; margin-bottom: 30px; font-size: 15px; }
.brand-mark { width: 30px; height: 30px; display: grid; place-items: center; border-radius: 8px; background: var(--accent); color: var(--accent-contrast); font-weight: 750; }
.password-icon { width: 48px; height: 48px; display: grid; place-items: center; border-radius: 14px; background: var(--accent-soft); color: var(--accent); }
h1 { margin: 18px 0 8px; font-size: 24px; letter-spacing: -.02em; }
.password-sub { margin: 0 0 20px; color: var(--text-secondary); line-height: 1.7; font-size: 13px; }
.security-note { display: flex; align-items: center; gap: 7px; padding: 10px 12px; margin-bottom: 20px; border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--text-secondary); font-size: 12px; }
form { display: flex; flex-direction: column; gap: 15px; }
.field { display: flex; flex-direction: column; gap: 7px; color: var(--text-secondary); font-size: 12px; }
.field input { height: 40px; padding: 0 12px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.field input:focus { border-color: var(--accent); outline: 3px solid var(--accent-soft); }
.form-error { padding: 9px 11px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 12px; }
.form-actions { display: flex; justify-content: flex-end; gap: 9px; margin-top: 5px; }
.form-actions .btn { min-width: 96px; justify-content: center; }
.submit { height: 40px; }
</style>
