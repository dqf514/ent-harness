<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { api, ApiError, setToken, type AuthResult } from '../api'

const props = defineProps<{ mode: 'login' | 'register'; registrationAvailable: boolean }>()
const emit = defineEmits<{
  close: []
  switch: [mode: 'login' | 'register']
  authenticated: [result: AuthResult]
}>()

const loading = ref(false)
const error = ref('')
const remember = ref(true)
const login = reactive({ email: '', password: '' })
const register = reactive({ company_name: '', display_name: '', email: '', password: '' })
const title = computed(() => props.mode === 'login' ? '欢迎回来' : '创建你的企业空间')
const workspaceUrl = import.meta.env.DEV ? 'http://127.0.0.1:5173/#/forgot-password' : '/workspace/#/forgot-password'

watch(() => props.mode, () => { error.value = '' })

async function submit(): Promise<void> {
  if (loading.value) return
  error.value = ''
  loading.value = true
  try {
    if (props.mode === 'login') {
      const result = await api<AuthResult>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username: login.email.trim(), password: login.password, login_mode: 'email', remember_me: remember.value }),
      })
      setToken(result.access_token, remember.value)
      emit('authenticated', result)
    } else {
      const result = await api<AuthResult>('/public/register', { method: 'POST', body: JSON.stringify(register) })
      setToken(result.access_token, true)
      emit('authenticated', result)
    }
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '操作失败，请稍后重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="modal-backdrop" @mousedown.self="emit('close')">
    <section class="auth-modal" role="dialog" aria-modal="true" :aria-label="title">
      <button class="modal-close" aria-label="关闭" @click="emit('close')">×</button>
      <div class="auth-mark">W<span /></div>
      <div class="auth-heading">
        <span class="auth-eyebrow">WORKSPACE</span>
        <h2>{{ title }}</h2>
        <p>{{ mode === 'login' ? '登录后下载客户端，或直接将当前身份带入工作空间。' : '几分钟完成企业初始化，让团队从一个清晰的空间开始。' }}</p>
      </div>

      <div v-if="mode === 'register' && !registrationAvailable" class="registration-closed">
        <strong>当前站点已完成企业初始化</strong>
        <p>新成员请由企业管理员在组织管理中邀请。你仍然可以登录并下载客户端。</p>
        <button class="auth-submit" @click="emit('switch', 'login')">前往登录</button>
      </div>

      <form v-else @submit.prevent="submit">
        <template v-if="mode === 'register'">
          <label><span>企业名称</span><input v-model="register.company_name" placeholder="你的企业或团队名称" autocomplete="organization" autofocus /></label>
          <label><span>你的姓名</span><input v-model="register.display_name" placeholder="用于团队内展示" autocomplete="name" /></label>
          <label><span>工作邮箱</span><input v-model="register.email" type="email" placeholder="name@company.com" autocomplete="email" /></label>
          <label><span>设置密码</span><input v-model="register.password" type="password" placeholder="至少 8 位，包含字母和数字" autocomplete="new-password" /></label>
        </template>
        <template v-else>
          <label><span>工作邮箱</span><input v-model="login.email" type="email" placeholder="name@company.com" autocomplete="email" autofocus /></label>
          <label><span>密码</span><input v-model="login.password" type="password" placeholder="输入登录密码" autocomplete="current-password" /></label>
          <div class="login-row"><label class="remember"><input v-model="remember" type="checkbox" />保持登录</label><a :href="workspaceUrl">忘记密码？</a></div>
        </template>
        <div v-if="error" class="auth-error">{{ error }}</div>
        <button class="auth-submit" type="submit" :disabled="loading">
          {{ loading ? '请稍候…' : mode === 'login' ? '登录并继续' : '创建企业并登录' }}<span>→</span>
        </button>
      </form>

      <p v-if="mode === 'login'" class="auth-switch">首次使用？<button @click="emit('switch', 'register')">创建企业</button></p>
      <p v-else class="auth-switch">已有账号？<button @click="emit('switch', 'login')">直接登录</button></p>
      <div class="auth-trust">加密传输 · 私有部署 · 数据由企业掌握</div>
    </section>
  </div>
</template>

<style scoped>
.modal-backdrop { position: fixed; inset: 0; z-index: 100; display: grid; place-items: center; padding: 24px; background: rgba(4, 8, 17, .72); backdrop-filter: blur(14px); animation: fade .2s ease; }
.auth-modal { position: relative; width: min(100%, 460px); max-height: calc(100vh - 48px); overflow-y: auto; padding: 34px 38px 24px; border: 1px solid rgba(255,255,255,.7); border-radius: 22px; background: #fff; box-shadow: 0 32px 90px rgba(2,8,24,.3); animation: rise .25s ease; }
.modal-close { position: absolute; top: 16px; right: 18px; width: 30px; height: 30px; border: 0; border-radius: 50%; background: #f3f5f9; color: #687189; font-size: 21px; cursor: pointer; }
.auth-mark { position: relative; width: 42px; height: 42px; display: grid; place-items: center; margin-bottom: 24px; border-radius: 12px; background: linear-gradient(145deg,#6685ff,#3158dd); color: #fff; font-size: 21px; font-weight: 750; box-shadow: 0 8px 22px rgba(58,91,220,.24); }
.auth-mark span { position: absolute; top: 7px; right: 7px; width: 5px; height: 5px; border-radius: 50%; background: #b4f2df; }
.auth-eyebrow { color: #5572db; font-size: 10px; font-weight: 700; letter-spacing: .18em; }
.auth-heading h2 { margin: 8px 0; color: #111827; font-size: 27px; letter-spacing: -.035em; }
.auth-heading p { margin: 0 0 24px; color: #737b8d; font-size: 13px; line-height: 1.7; }
form { display: flex; flex-direction: column; gap: 14px; }
form > label { display: flex; flex-direction: column; gap: 7px; color: #505a6d; font-size: 12px; }
form > label input { height: 43px; padding: 0 13px; border: 1px solid #dfe3eb; border-radius: 10px; outline: 0; background: #fbfcfe; color: #172033; font-size: 13px; transition: .18s; }
form > label input:focus { border-color: #6681e8; background: #fff; box-shadow: 0 0 0 3px #eef1ff; }
.login-row { display: flex; align-items: center; justify-content: space-between; font-size: 12px; }
.login-row a { color: #5572db; text-decoration: none; }
.remember { display: flex; align-items: center; gap: 6px; color: #737b8d; }
.remember input { accent-color: #4e6fde; }
.auth-error { padding: 10px 12px; border-radius: 9px; background: #fff0f1; color: #c23e50; font-size: 12px; line-height: 1.5; }
.auth-submit { width: 100%; height: 44px; display: flex; align-items: center; justify-content: center; gap: 10px; margin-top: 3px; border: 0; border-radius: 10px; background: #3158d6; color: #fff; font-weight: 600; font-size: 13px; cursor: pointer; box-shadow: 0 8px 20px rgba(49,88,214,.18); }
.auth-submit:hover { background: #294cc0; }
.auth-submit:disabled { opacity: .6; cursor: wait; }
.auth-switch { margin: 20px 0 0; text-align: center; color: #858c9b; font-size: 12px; }
.auth-switch button { padding: 0; border: 0; background: transparent; color: #4565d2; cursor: pointer; }
.auth-trust { margin-top: 22px; padding-top: 18px; border-top: 1px solid #edf0f4; text-align: center; color: #a0a6b2; font-size: 10px; letter-spacing: .03em; }
.registration-closed { padding: 18px; border-radius: 12px; background: #f5f7fb; color: #596277; text-align: center; }
.registration-closed strong { color: #263047; font-size: 14px; }
.registration-closed p { font-size: 12px; line-height: 1.7; }
@keyframes fade { from { opacity: 0; } }
@keyframes rise { from { opacity: 0; transform: translateY(12px) scale(.985); } }
@media (max-width: 520px) { .auth-modal { padding: 28px 24px 22px; } }
</style>
