<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api, ApiError, getApiBase, getServerAddress, setApiBase, type LoginResult } from '../api/client'
import Icon from '../components/Icon.vue'
import { useSessionStore } from '../stores/session'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const loading = ref(false)
const needsConfirmation = ref(false)
const error = ref('')
const ticket = ref('')
const candidateBase = ref('')
const appName = computed(() => session.meta?.app.name || 'WorkSpace')
const candidateServer = computed(() => candidateBase.value.endsWith('/api/v1')
  ? candidateBase.value.slice(0, -'/api/v1'.length)
  : candidateBase.value)

async function prepare(): Promise<void> {
  error.value = ''
  try {
    ticket.value = typeof route.query.ticket === 'string' ? route.query.ticket : ''
    const server = typeof route.query.api === 'string' ? route.query.api : ''
    if (!ticket.value) throw new ApiError('登录链接缺少凭证，请回到官网重新打开客户端', 'invalid_handoff', 422)
    const previous = getApiBase()
    candidateBase.value = previous
    if (server) {
      setApiBase(server, false)
      candidateBase.value = getApiBase()
      setApiBase(previous, false)
    }
    if (candidateBase.value !== previous) {
      needsConfirmation.value = true
      return
    }
    await exchange()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : '登录链接无效'
  }
}

async function exchange(): Promise<void> {
  needsConfirmation.value = false
  loading.value = true
  error.value = ''
  const previous = getApiBase()
  let sessionStarted = false
  try {
    setApiBase(candidateBase.value, false)
    const result = await api<LoginResult>('/auth/client-handoff/exchange', {
      method: 'POST', body: JSON.stringify({ ticket: ticket.value }),
    })
    setApiBase(candidateBase.value)
    sessionStarted = true
    await session.establish(result, true)
    await router.replace('/')
  } catch (exc) {
    if (sessionStarted) session.logout()
    setApiBase(previous)
    error.value = exc instanceof ApiError ? exc.message : exc instanceof Error ? exc.message : '客户端登录失败'
  } finally {
    loading.value = false
  }
}

function openWebsite(): void {
  window.open(`${candidateServer.value || getServerAddress()}/`, '_blank', 'noopener')
}

onMounted(prepare)
</script>

<template>
  <div class="connect-page">
    <section class="connect-card card">
      <div class="connect-brand"><span>{{ appName.slice(0, 1) }}</span><strong>{{ appName }}</strong></div>
      <div v-if="needsConfirmation" class="connect-state">
        <span class="connect-confirm-icon"><Icon name="shield-check" :size="28" /></span>
        <h1>确认企业服务器</h1>
        <p>请核对官网即将登录的服务器。只有确认地址属于你的企业时，才继续。</p>
        <code class="server-address">{{ candidateServer }}</code>
        <button class="btn btn-primary" @click="exchange">确认地址并安全登录</button>
        <button class="btn btn-ghost" @click="router.replace('/login')">取消</button>
      </div>
      <div v-else-if="loading" class="connect-state">
        <span class="connect-spinner"><Icon name="loader" :size="28" class="spin" /></span>
        <h1>正在安全登录客户端</h1>
        <p>正在验证官网身份并恢复你的工作空间，请稍候。</p>
        <div class="connect-progress"><i /></div>
      </div>
      <div v-else class="connect-state">
        <span class="connect-error-icon"><Icon name="x" :size="28" /></span>
        <h1>暂时无法完成登录</h1>
        <p>{{ error || '登录链接无效，请回到官网重试。' }}</p>
        <button class="btn btn-primary" @click="openWebsite">返回官网重新获取</button>
        <button class="btn btn-ghost" @click="exchange">重试当前链接</button>
      </div>
      <div class="connect-security"><Icon name="shield-check" :size="14" />一次性加密凭证 · 验证前不保存新服务器</div>
    </section>
  </div>
</template>

<style scoped>
.connect-page { min-height: 100vh; display: grid; place-items: center; padding: 24px; background: radial-gradient(circle at 50% 0%, var(--accent-soft), transparent 50%), var(--bg-canvas); }
.connect-card { width: min(100%, 480px); padding: 30px 36px 24px; text-align: center; }
.connect-brand { display: flex; align-items: center; justify-content: center; gap: 9px; margin-bottom: 38px; }
.connect-brand > span { width: 31px; height: 31px; display: grid; place-items: center; border-radius: 9px; background: var(--accent); color: var(--accent-contrast); font-weight: 750; }
.connect-state { display: flex; flex-direction: column; align-items: center; }
.connect-spinner, .connect-error-icon, .connect-confirm-icon { width: 58px; height: 58px; display: grid; place-items: center; border-radius: 18px; background: var(--accent-soft); color: var(--accent); }
.connect-error-icon { background: var(--danger-soft); color: var(--danger); }
h1 { margin: 20px 0 9px; font-size: 23px; }
p { max-width: 370px; margin: 0 0 22px; color: var(--text-secondary); font-size: 13px; line-height: 1.7; }
.server-address { display: block; width: 100%; margin: -3px 0 22px; padding: 12px; overflow-wrap: anywhere; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-subtle); color: var(--accent); font-size: 12px; text-align: left; }
.connect-progress { width: 220px; height: 3px; overflow: hidden; border-radius: 3px; background: var(--bg-muted); }
.connect-progress i { display: block; width: 45%; height: 100%; background: var(--accent); animation: progress 1.3s ease-in-out infinite; }
.connect-state .btn { min-width: 190px; justify-content: center; margin-bottom: 8px; }
.connect-security { display: flex; align-items: center; justify-content: center; gap: 5px; margin-top: 34px; color: var(--text-tertiary); font-size: 11px; }
@keyframes progress { from { transform: translateX(-110%); } to { transform: translateX(330%); } }
</style>
