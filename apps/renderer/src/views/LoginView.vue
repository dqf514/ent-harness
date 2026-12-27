<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api, ApiError, getServerAddress, setApiBase } from '../api/client'
import Icon from '../components/Icon.vue'
import { useSessionStore } from '../stores/session'

const session = useSessionStore()
const router = useRouter()
const route = useRoute()

const USERNAME_KEY = 'ent.remembered.username'
const loginMode = ref<'username' | 'email'>('username')
const username = ref(localStorage.getItem(USERNAME_KEY) || '')
const password = ref('')
const captchaAnswer = ref('')
const captchaId = ref('')
const captchaImage = ref('')
const captchaLoading = ref(false)
const rememberUsername = ref(Boolean(localStorage.getItem(USERNAME_KEY)))
const rememberMe = ref(false)
const error = ref('')
const loading = ref(false)
const appName = ref('WorkSpace')
const showDemo = ref(false)
const isDesktop = Boolean(window.entDesktop)
const serverOpen = ref(false)
const serverAddress = ref(getServerAddress())
const serverMessage = ref('')

function saveServer(): void {
  try {
    setApiBase(serverAddress.value)
    serverAddress.value = getServerAddress()
    serverMessage.value = '服务器已保存'
    serverOpen.value = false
    void loadBranding()
    if (loginMode.value === 'username') void refreshCaptcha()
  } catch (exc) {
    serverMessage.value = exc instanceof Error ? exc.message : '服务器地址无效'
  }
}

const features = ['流程 · 财务 · 物料 · 数据表', '客户 · 知识库 · AI 研究', '视频会议与 AI 纪要', '常驻 AI 助手，写操作走审批']

async function refreshCaptcha(): Promise<void> {
  if (loginMode.value !== 'username') return
  captchaLoading.value = true
  error.value = ''
  try {
    const result = await api<{ captcha_id: string; image: string }>('/auth/captcha')
    captchaId.value = result.captcha_id
    captchaImage.value = result.image
    captchaAnswer.value = ''
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '验证码加载失败，请稍后重试'
  } finally {
    captchaLoading.value = false
  }
}

function switchMode(mode: 'username' | 'email'): void {
  loginMode.value = mode
  error.value = ''
  if (mode === 'username') void refreshCaptcha()
}

watch(loginMode, (mode) => {
  if (mode === 'username' && !captchaId.value) void refreshCaptcha()
})

async function submit(): Promise<void> {
  if (loading.value) return
  error.value = ''
  if (!username.value.trim() || !password.value) {
    error.value = loginMode.value === 'email' ? '请输入邮箱和密码' : '请输入账号和密码'
    return
  }
  if (loginMode.value === 'username' && !captchaAnswer.value.trim()) {
    error.value = '请输入图形验证码'
    return
  }
  loading.value = true
  try {
    await session.login(username.value.trim(), password.value, {
      login_mode: loginMode.value,
      captcha_id: loginMode.value === 'username' ? captchaId.value : undefined,
      captcha_answer: loginMode.value === 'username' ? captchaAnswer.value.trim() : undefined,
      remember_me: rememberMe.value,
    })
    if (rememberUsername.value) localStorage.setItem(USERNAME_KEY, username.value.trim())
    else localStorage.removeItem(USERNAME_KEY)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    await router.replace(redirect)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '登录失败，请稍后重试'
    if (loginMode.value === 'username') await refreshCaptcha()
  } finally {
    loading.value = false
  }
}

async function loadBranding(): Promise<void> {
  try {
    const brand = await api<{ app_name: string; is_dev?: boolean }>('/platform/branding')
    appName.value = brand.app_name
    showDemo.value = Boolean(brand.is_dev)
    document.title = brand.app_name
  } catch { /* 保留默认品牌，登录错误由登录流程显示 */ }
}

onMounted(() => {
  if (loginMode.value === 'username') void refreshCaptcha()
  void loadBranding()
})
</script>

<template>
  <div class="login">
    <section class="login-brand">
      <div class="brand-top">
        <span class="brand-mark">{{ appName.slice(0, 1) }}</span>
        <span class="brand-name">{{ appName }}</span>
      </div>

      <div class="brand-copy">
        <h1>让企业的每一件事，<br />都在一个地方发生。</h1>
        <p>统一的企业工作平台：业务流程、财务、客户、知识库与会议，由一个理解上下文的 AI 助手串起来。</p>
      </div>

      <ul class="brand-features">
        <li v-for="item in features" :key="item">
          <Icon name="check-circle" :size="16" :stroke-width="2" />
          <span>{{ item }}</span>
        </li>
      </ul>

      <div class="brand-foot">内部部署 · 数据留在组织内</div>
    </section>

    <section class="login-panel">
      <form class="login-form" @submit.prevent="submit">
        <h2>登录</h2>
        <p class="login-sub">使用你的组织账号进入工作台</p>

        <div class="login-modes" role="tablist">
          <button type="button" :class="{ active: loginMode === 'username' }" @click="switchMode('username')">账号密码登录</button>
          <button type="button" :class="{ active: loginMode === 'email' }" @click="switchMode('email')">邮箱登录</button>
        </div>

        <label class="field">
          <span>{{ loginMode === 'email' ? '邮箱' : '账号' }}</span>
          <input
            v-model="username"
            :type="loginMode === 'email' ? 'email' : 'text'"
            :autocomplete="loginMode === 'email' ? 'email' : 'username'"
            :placeholder="loginMode === 'email' ? 'name@example.com' : '用户名'"
            autofocus
          />
        </label>
        <label class="field">
          <span>密码</span>
          <input v-model="password" type="password" autocomplete="current-password" placeholder="密码" />
        </label>

        <template v-if="loginMode === 'username'">
          <label class="field">
            <span>人机验证</span>
            <div class="captcha-row">
              <input
                v-model="captchaAnswer"
                class="captcha-input"
                autocomplete="off"
                maxlength="5"
                placeholder="输入图中字符"
                @keydown.enter="submit"
              />
              <button
                class="captcha-image"
                type="button"
                title="点击刷新验证码"
                :disabled="captchaLoading"
                @click="refreshCaptcha"
              >
                <img v-if="captchaImage" :src="captchaImage" alt="点击刷新验证码" />
                <span v-else>{{ captchaLoading ? '加载中…' : '点击获取' }}</span>
              </button>
            </div>
          </label>
        </template>

        <div class="login-options">
          <label class="check-option"><input v-model="rememberUsername" type="checkbox" />记住用户名</label>
          <label class="check-option"><input v-model="rememberMe" type="checkbox" />记住登录状态（30 天）</label>
          <RouterLink class="forgot-link" to="/forgot-password">忘记密码？</RouterLink>
        </div>

        <div v-if="error" class="login-error">{{ error }}</div>

        <button class="submit" type="submit" :disabled="loading || (loginMode === 'username' && captchaLoading)">
          <Icon v-if="loading" name="loader" :size="16" class="spin" />
          <span>{{ loading ? '正在登录…' : '进入工作台' }}</span>
          <Icon v-if="!loading" name="arrow-right" :size="16" />
        </button>

        <div v-if="showDemo && !isDesktop" class="login-hint">
          演示账号：<code>admin / admin123</code> 或 <code>demo / demo1234</code>
        </div>

        <div v-if="isDesktop" class="server-settings">
          <button type="button" class="server-toggle" @click="serverOpen = !serverOpen">
            <Icon name="settings" :size="13" />企业服务器<span>{{ serverAddress }}</span><Icon name="chevron-down" :size="13" />
          </button>
          <div v-if="serverOpen" class="server-editor">
            <input v-model="serverAddress" placeholder="https://ent.example.com" @keydown.enter.prevent="saveServer" />
            <button type="button" class="btn btn-sm" @click="saveServer">保存</button>
          </div>
          <span v-if="serverMessage" class="server-message">{{ serverMessage }}</span>
        </div>
      </form>
    </section>
  </div>
</template>

<style scoped>
.login {
  height: 100vh;
  display: grid;
  grid-template-columns: minmax(480px, 1.06fr) 1fr;
  background: var(--bg-canvas);
}

.login-brand {
  position: relative;
  display: flex;
  flex-direction: column;
  padding: 44px 56px;
  color: #e9edf5;
  background:
    radial-gradient(900px 480px at 12% 0%, rgba(91, 130, 255, 0.22), transparent 60%),
    radial-gradient(700px 420px at 100% 100%, rgba(45, 212, 191, 0.12), transparent 55%),
    #0b0e13;
  overflow: hidden;
}

.brand-top {
  display: flex;
  align-items: center;
  gap: 10px;
}

.brand-mark {
  width: 32px;
  height: 32px;
  border-radius: 9px;
  display: grid;
  place-items: center;
  background: var(--accent);
  color: white;
  font-weight: 700;
  font-size: 20px;
}

.brand-name {
  font-size: 15px;
  font-weight: 650;
  letter-spacing: 0.01em;
}

.brand-copy {
  margin: auto 0;
  padding: 56px 0;
}

.brand-copy h1 {
  margin: 0;
  font-size: clamp(32px, 3.2vw, 48px);
  font-weight: 650;
  line-height: 1.2;
  letter-spacing: -0.025em;
}

.brand-copy p {
  max-width: 450px;
  margin: 22px 0 0;
  color: #a6b2c3;
  font-size: 14px;
  line-height: 1.9;
}

.brand-features {
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.brand-features li {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #a6b2c3;
  font-size: 13px;
}

.brand-features svg {
  color: #7c9cff;
}

.brand-foot {
  margin-top: 28px;
  color: #6f7f96;
  font-size: 12px;
}

.login-panel {
  display: grid;
  place-items: center;
  padding: 36px 24px;
  background: var(--bg-surface);
}

.login-form {
  width: min(390px, 100%);
}

.login-form h2 {
  margin: 0;
  font-size: 28px;
  font-weight: 650;
  letter-spacing: -0.02em;
}

.login-sub {
  margin: 9px 0 24px;
  color: var(--text-secondary);
  font-size: 13px;
}

.login-modes {
  display: flex;
  gap: 4px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--border-subtle);
}

.login-modes button {
  position: relative;
  border: 0;
  background: transparent;
  padding: 9px 2px;
  color: var(--text-secondary);
  font-size: 13px;
}

.login-modes button + button {
  margin-left: 18px;
}

.login-modes button.active {
  color: var(--accent);
  font-weight: 600;
}

.login-modes button.active::after {
  position: absolute;
  right: 0;
  bottom: -1px;
  left: 0;
  height: 2px;
  border-radius: 2px;
  background: var(--accent);
  content: '';
}

.field {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin-bottom: 15px;
  color: var(--text-secondary);
  font-size: 13px;
}

.field input {
  width: 100%;
  height: 42px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  padding: 0 12px;
  color: var(--text-primary);
  font-size: 14px;
  outline: none;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}

.field input:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.captcha-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 142px;
  gap: 8px;
}

.captcha-input {
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.captcha-image {
  display: grid;
  place-items: center;
  height: 42px;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-subtle);
  color: var(--text-tertiary);
  cursor: pointer;
}

.captcha-image img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.login-options {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin: 2px 0 18px;
}

.check-option {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
}

.check-option input {
  accent-color: var(--accent);
}

.forgot-link {
  margin-left: auto;
  color: var(--accent);
  font-size: 12px;
  text-decoration: none;
}

.login-error {
  margin-bottom: 12px;
  border-radius: var(--radius-md);
  background: var(--danger-soft);
  padding: 9px 11px;
  color: var(--danger);
  font-size: 12px;
  line-height: 1.5;
}

.submit {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  height: 44px;
  border: 0;
  border-radius: var(--radius-md);
  background: var(--accent);
  color: white;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: background 140ms ease;
}

.submit:hover:not(:disabled) {
  background: var(--accent-hover);
}

.submit:disabled {
  cursor: not-allowed;
  opacity: 0.65;
}

.login-hint {
  margin-top: 18px;
  color: var(--text-tertiary);
  font-size: 11px;
  text-align: center;
}

.login-hint code {
  font-family: ui-monospace, monospace;
  font-size: 10px;
}

.server-settings { margin-top: 14px; text-align: center; }
.server-toggle { display: inline-flex; align-items: center; gap: 5px; max-width: 100%; border: 0; background: transparent; color: var(--text-tertiary); font-size: 11px; }
.server-toggle span { max-width: 210px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.server-editor { display: flex; gap: 6px; margin-top: 9px; }
.server-editor input { flex: 1; min-width: 0; height: 32px; padding: 0 9px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); font-size: 11px; }
.server-message { display: block; margin-top: 6px; color: var(--accent); font-size: 11px; }

.spin {
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

@media (max-width: 900px) {
  .login {
    grid-template-columns: 1fr;
  }

  .login-brand {
    display: none;
  }
}
</style>
