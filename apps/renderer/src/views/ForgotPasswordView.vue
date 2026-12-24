<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'

const router = useRouter()
const step = ref<'request' | 'confirm' | 'done'>('request')
const appName = ref('Ent Harness')
const email = ref('')
const code = ref('')
const newPassword = ref('')
const confirmation = ref('')
const loading = ref(false)
const error = ref('')
const message = ref('')

async function requestCode(): Promise<void> {
  error.value = ''
  message.value = ''
  if (!email.value.includes('@')) {
    error.value = '请输入有效邮箱地址'
    return
  }
  loading.value = true
  try {
    const result = await api<{ message: string }>('/auth/password-reset/request', {
      method: 'POST', body: JSON.stringify({ email: email.value.trim() }),
    })
    message.value = result.message
    step.value = 'confirm'
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '验证码发送失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

async function resetPassword(): Promise<void> {
  error.value = ''
  if (!/^\d{6}$/.test(code.value)) {
    error.value = '请输入邮件中的 6 位验证码'
    return
  }
  if (newPassword.value !== confirmation.value) {
    error.value = '两次输入的新密码不一致'
    return
  }
  loading.value = true
  try {
    await api('/auth/password-reset/confirm', {
      method: 'POST',
      body: JSON.stringify({ email: email.value.trim(), code: code.value, new_password: newPassword.value }),
    })
    step.value = 'done'
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '密码重置失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  try {
    const brand = await api<{ app_name: string }>('/platform/branding')
    appName.value = brand.app_name
    document.title = `找回密码 · ${brand.app_name}`
  } catch { /* 后端不可用时仍保留可填写的页面 */ }
})
</script>

<template>
  <div class="reset-page">
    <section class="reset-card card">
      <button class="back-link" @click="router.push('/login')"><Icon name="arrow-left" :size="15" />返回登录</button>
      <div class="reset-brand"><span>{{ appName.slice(0, 1) }}</span><strong>{{ appName }}</strong></div>
      <template v-if="step !== 'done'">
        <h1>找回密码</h1>
        <p class="reset-sub">通过账号绑定的邮箱接收一次性验证码，无需人工重置。</p>
        <div class="reset-steps"><span :class="{ active: true }">1 验证邮箱</span><i /><span :class="{ active: step === 'confirm' }">2 设置新密码</span></div>
        <form v-if="step === 'request'" @submit.prevent="requestCode">
          <label class="field"><span>账号邮箱</span><input v-model="email" type="email" autocomplete="email" placeholder="name@example.com" autofocus /></label>
          <div v-if="error" class="form-error">{{ error }}</div>
          <button class="btn btn-primary submit" :disabled="loading">{{ loading ? '正在发送…' : '发送邮箱验证码' }}</button>
        </form>
        <form v-else @submit.prevent="resetPassword">
          <div class="sent-message"><Icon name="mail" :size="16" />{{ message }}</div>
          <label class="field"><span>6 位验证码</span><input v-model="code" inputmode="numeric" maxlength="6" autocomplete="one-time-code" placeholder="请输入邮件验证码" autofocus /></label>
          <label class="field"><span>新密码</span><input v-model="newPassword" type="password" autocomplete="new-password" placeholder="至少 8 位，包含字母和数字" /></label>
          <label class="field"><span>确认新密码</span><input v-model="confirmation" type="password" autocomplete="new-password" /></label>
          <div v-if="error" class="form-error">{{ error }}</div>
          <button class="btn btn-primary submit" :disabled="loading">{{ loading ? '正在重置…' : '重置密码' }}</button>
          <button class="resend" type="button" :disabled="loading" @click="requestCode">重新发送验证码</button>
        </form>
      </template>
      <div v-else class="done-state">
        <Icon name="check-circle" :size="44" />
        <h1>密码已重置</h1>
        <p>现在可以使用新密码登录 {{ appName }}。</p>
        <button class="btn btn-primary submit" @click="router.replace('/login')">返回登录</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.reset-page { min-height: 100vh; display: grid; place-items: center; padding: 32px 20px; background: radial-gradient(circle at 50% 0%, var(--accent-soft), transparent 48%), var(--bg-canvas); }
.reset-card { width: min(100%, 480px); padding: 28px 38px 34px; }
.back-link { display: flex; align-items: center; gap: 5px; padding: 0; border: 0; background: transparent; color: var(--text-tertiary); font-size: 12px; }
.back-link:hover { color: var(--accent); }
.reset-brand { display: flex; align-items: center; gap: 9px; margin: 24px 0 30px; font-size: 15px; }
.reset-brand > span { width: 30px; height: 30px; display: grid; place-items: center; border-radius: 8px; background: var(--accent); color: var(--accent-contrast); font-weight: 750; }
h1 { margin: 0 0 8px; font-size: 25px; letter-spacing: -.02em; }
.reset-sub { margin: 0; color: var(--text-secondary); font-size: 13px; line-height: 1.7; }
.reset-steps { display: flex; align-items: center; gap: 10px; margin: 22px 0; color: var(--text-tertiary); font-size: 11px; }
.reset-steps span.active { color: var(--accent); font-weight: 600; }
.reset-steps i { width: 30px; height: 1px; background: var(--border); }
form { display: flex; flex-direction: column; gap: 15px; }
.field { display: flex; flex-direction: column; gap: 7px; color: var(--text-secondary); font-size: 12px; }
.field input { height: 40px; padding: 0 12px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.field input:focus { border-color: var(--accent); outline: 3px solid var(--accent-soft); }
.form-error { padding: 9px 11px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 12px; }
.sent-message { display: flex; align-items: flex-start; gap: 7px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--success-soft); color: var(--success); font-size: 12px; line-height: 1.6; }
.submit { width: 100%; height: 42px; justify-content: center; margin-top: 3px; }
.resend { border: 0; background: transparent; color: var(--accent); font-size: 12px; }
.done-state { text-align: center; color: var(--success); }
.done-state h1 { margin-top: 16px; color: var(--text-primary); }
.done-state p { margin-bottom: 24px; color: var(--text-secondary); font-size: 13px; }
</style>
