<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, getToken, setToken, type Actor, type AuthResult, type DownloadItem, type SiteInfo } from './api'
import AuthModal from './components/AuthModal.vue'

const site = ref<SiteInfo>({ product: 'WorkSpace', company_name: '', registration_available: false, workspace_url: '/workspace/', client_protocol: 'entharness', downloads: [] })
const actor = ref<Actor | null>(null)
const authMode = ref<'login' | 'register' | null>(null)
const pendingClientOpen = ref(false)
const openingClient = ref(false)
const handoffVisible = ref(false)
const handoffFallback = ref(false)
const notice = ref('')
const windowsDownload = computed(() => site.value.downloads.find((item) => item.platform === 'windows' && item.arch === 'x64'))
const workspaceUrl = computed(() => import.meta.env.DEV ? 'http://127.0.0.1:5173/#/login' : site.value.workspace_url)
const year = new Date().getFullYear()

function formatSize(bytes: number): string {
  return bytes ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : ''
}

function downloadClient(): void {
  if (!windowsDownload.value) {
    notice.value = '当前安装包正在发布，请稍后刷新。'
    window.setTimeout(() => { notice.value = '' }, 3000)
    return
  }
  window.location.href = windowsDownload.value.url
}

function openAuth(mode: 'login' | 'register', openClientAfter = false): void {
  pendingClientOpen.value = openClientAfter
  authMode.value = mode
}

async function onAuthenticated(result: AuthResult): Promise<void> {
  const registered = authMode.value === 'register'
  actor.value = result.actor
  authMode.value = null
  if (registered) site.value.registration_available = false
  else {
    try { site.value = await api<SiteInfo>('/public/site') } catch { /* 保留当前官网状态 */ }
  }
  if (pendingClientOpen.value) {
    pendingClientOpen.value = false
    await openClient()
  }
}

async function openClient(): Promise<void> {
  if (!actor.value) {
    openAuth('login', true)
    return
  }
  if (openingClient.value) return
  openingClient.value = true
  notice.value = ''
  try {
    const result = await api<{ ticket: string }>('/auth/client-handoff', { method: 'POST' })
    const params = new URLSearchParams({ ticket: result.ticket, api: `${window.location.origin}/api/v1` })
    handoffVisible.value = true
    handoffFallback.value = false
    window.location.href = `${site.value.client_protocol}://auth?${params.toString()}`
    window.setTimeout(() => { handoffFallback.value = true }, 2200)
  } catch (exc) {
    if (exc instanceof Error && 'status' in exc && exc.status === 401) {
      actor.value = null
      setToken(null)
      openAuth('login', true)
    } else {
      notice.value = exc instanceof Error ? exc.message : '无法唤起客户端'
    }
  } finally {
    openingClient.value = false
  }
}

function logout(): void {
  setToken(null)
  actor.value = null
}

function onGlobalKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape') return
  authMode.value = null
  handoffVisible.value = false
  pendingClientOpen.value = false
}

watch([authMode, handoffVisible], ([auth, handoff]) => {
  document.body.style.overflow = auth || handoff ? 'hidden' : ''
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onGlobalKeydown)
  document.body.style.overflow = ''
})

onMounted(async () => {
  window.addEventListener('keydown', onGlobalKeydown)
  try {
    site.value = await api<SiteInfo>('/public/site')
    document.title = `${site.value.product} · AI 原生企业工作平台`
  } catch { /* 保留默认品牌与下载区域 */ }
  if (getToken()) {
    try {
      const result = await api<{ actor: Actor }>('/auth/me')
      actor.value = result.actor
    } catch {
      setToken(null)
    }
  }
})
</script>

<template>
  <div class="site-shell">
    <header class="site-header">
      <a class="brand" href="#top" aria-label="WorkSpace 首页"><span class="brand-symbol">W<i /></span><span>{{ site.product }}</span></a>
      <nav><a href="#direction">产品方向</a><a href="#experience">工作方式</a><a href="#download">下载</a></nav>
      <div class="header-actions">
        <template v-if="actor">
          <span class="account-name">{{ actor.display_name }}</span>
          <button class="text-button" @click="openClient">打开客户端</button>
          <button class="avatar-button" :title="`${actor.display_name}，点击退出`" @click="logout">{{ actor.display_name.slice(0, 1) }}</button>
        </template>
        <template v-else>
          <button class="text-button" @click="openAuth('login')">登录</button>
          <button class="header-cta" @click="downloadClient">下载客户端<span>↗</span></button>
        </template>
      </div>
    </header>

    <main id="top">
      <section class="hero">
        <div class="hero-grid" /><div class="hero-orb orb-one" /><div class="hero-orb orb-two" />
        <div class="hero-copy">
          <div class="eyebrow"><span /><b>AI-NATIVE WORKSPACE</b><i>企业智能协同平台</i></div>
          <h1>工作有序，<br /><em>智能自然发生。</em></h1>
          <p>连接团队、流程与企业知识，让每一次协作都更清晰，<br class="desktop-break" />让 AI 在正确的业务上下文里创造价值。</p>
          <div class="hero-actions">
            <button class="primary-button" @click="downloadClient"><span class="windows-icon">⊞</span>下载 Windows 客户端<small>↗</small></button>
            <button v-if="!actor" class="secondary-button" @click="openAuth('register')">创建企业<span>→</span></button>
            <button v-else class="secondary-button" @click="openClient">以 {{ actor.display_name }} 身份继续<span>→</span></button>
          </div>
          <div class="hero-meta"><span>Windows 10 / 11 · 64 位</span><i /><span>支持私有化部署</span><i /><span>企业数据自主掌控</span></div>
        </div>

        <div class="product-stage" aria-label="WorkSpace 客户端界面预览">
          <div class="stage-glow" />
          <div class="product-window">
            <div class="window-top"><div class="window-dots"><i /><i /><i /></div><span>工作台</span><div class="window-search">搜索或执行命令…<kbd>Ctrl K</kbd></div><b>YL</b></div>
            <div class="window-body">
              <aside class="preview-rail"><div class="mini-brand">W</div><span class="rail-item active">▦<i>工作台</i></span><span class="rail-item">◫<i>消息</i><b>3</b></span><span class="rail-item">⌘<i>流程</i></span><span class="rail-item">◉<i>客户</i></span><span class="rail-item">▤<i>知识</i></span><span class="rail-item">✧<i>AI 研究</i></span><div class="rail-bottom">⚙</div></aside>
              <div class="preview-main">
                <div class="preview-greeting"><span><small>12 月 24 日 · 星期四</small><strong>早上好，言林</strong></span><button>＋ 发起申请</button></div>
                <div class="metric-row"><div><small>待我审批</small><strong>6</strong><span>2 项即将到期</span></div><div><small>进行中的流程</small><strong>12</strong><span>本周 +18%</span></div><div><small>客户跟进</small><strong>8</strong><span>今日待联系</span></div></div>
                <div class="preview-columns">
                  <div class="agenda-card"><div class="card-title">今日工作<span>查看全部 ↗</span></div><div class="work-item"><i class="work-icon blue">✓</i><span><b>采购付款审批</b><small>财务部 · 10:30 前</small></span><em>待审批</em></div><div class="work-item"><i class="work-icon violet">↗</i><span><b>远山科技客户回访</b><small>销售一组 · 14:00</small></span><em>待跟进</em></div><div class="work-item"><i class="work-icon green">◇</i><span><b>产品知识库评审</b><small>研发中心 · 今天</small></span><em>进行中</em></div></div>
                  <div class="insight-card"><div class="card-title"><span>✧ AI 洞察</span><i>···</i></div><p>本周审批平均耗时下降 <b>18%</b>，有 2 项采购申请可能需要优先关注。</p><div class="ask-ai">继续追问<span>↑</span></div></div>
                </div>
              </div>
            </div>
          </div>
          <div class="floating-note"><span>✧</span><div><b>AI 已完成会议纪要</b><small>提取 5 项结论 · 3 项待办</small></div><i>✓</i></div>
        </div>
        <div class="hero-bottom"><span>为现代企业而生</span><div><i />统一协同<i />流程驱动<i />知识沉淀<i />可信 AI</div><a href="#direction">向下探索 ↓</a></div>
      </section>

      <section id="direction" class="direction-section">
        <div class="section-heading"><span class="section-kicker">PRODUCT DIRECTION</span><h2>一个入口，连接企业工作的全貌</h2><p>不是更多工具的堆叠，而是让信息、行动与智能在同一套工作语言中流动。</p></div>
        <div class="direction-grid">
          <article><span class="direction-number">01</span><div class="direction-icon collaboration"><i /><i /><i /></div><h3>统一协同</h3><p>团队沟通、组织与工作入口自然连接，减少上下文切换，让事情持续向前。</p><span class="direction-tag">CONNECTED WORK</span></article>
          <article><span class="direction-number">02</span><div class="direction-icon workflow"><i /><i /><i /><b /></div><h3>流程驱动</h3><p>让业务规则成为清晰、可执行的流程，在有序协作中保留每一个关键节点。</p><span class="direction-tag">STRUCTURED FLOW</span></article>
          <article><span class="direction-number">03</span><div class="direction-icon intelligence">✧<i /><i /></div><h3>可信 AI</h3><p>AI 理解企业上下文，在权限与审批边界内协助工作，让智能真正进入业务。</p><span class="direction-tag">CONTEXTUAL INTELLIGENCE</span></article>
        </div>
      </section>

      <section id="experience" class="experience-section">
        <div class="experience-inner"><div><span class="section-kicker">DESIGNED FOR FOCUS</span><h2>复杂留在系统里，<br />清晰留给每一个人。</h2></div><div class="experience-copy"><p>从第一次登录到每天的工作，保持一致、克制而高效的体验。客户端优先，让企业工作拥有真正的专属空间。</p><div class="experience-points"><span><i>✓</i>一致的桌面工作体验</span><span><i>✓</i>企业级身份与权限边界</span><span><i>✓</i>可持续扩展的模块体系</span></div></div></div>
      </section>

      <section id="download" class="download-section">
        <div class="download-glow" />
        <div class="download-copy"><span class="section-kicker">YOUR WORKSPACE, READY</span><h2>从一个更清晰的工作空间开始。</h2><p>下载客户端，使用官网账号安全登录。无需重复输入密码。</p></div>
        <div class="download-actions">
          <button class="download-button" @click="downloadClient"><span class="windows-icon">⊞</span><span><b>下载 Windows 客户端</b><small>{{ windowsDownload ? `版本 ${windowsDownload.version} · ${formatSize(windowsDownload.size)}` : 'Windows 10 / 11 · 64 位' }}</small></span><i>↓</i></button>
          <button v-if="actor" class="client-open-button" :disabled="openingClient" @click="openClient">{{ openingClient ? '正在准备…' : '已在电脑安装？直接打开客户端 ↗' }}</button>
          <button v-else class="client-open-button" @click="openAuth('login', true)">已在电脑安装？登录并打开客户端 ↗</button>
        </div>
      </section>
    </main>

    <footer><a class="brand footer-brand" href="#top"><span class="brand-symbol">W<i /></span><span>{{ site.product }}</span></a><p>让企业工作，进入智能协同时代。</p><div><a href="#direction">产品方向</a><a href="#download">客户端下载</a><button v-if="!actor" @click="openAuth('login')">登录</button><a v-else :href="workspaceUrl">网页工作台</a></div><span>© {{ year }} WorkSpace</span></footer>

    <AuthModal v-if="authMode" :mode="authMode" :registration-available="site.registration_available" @close="authMode = null; pendingClientOpen = false" @switch="authMode = $event" @authenticated="onAuthenticated" />

    <div v-if="handoffVisible" class="handoff-backdrop" @mousedown.self="handoffVisible = false">
      <section class="handoff-card"><button class="handoff-close" @click="handoffVisible = false">×</button><div class="handoff-icon">W<span>↗</span></div><h2>正在唤起 WorkSpace</h2><p>浏览器将请求打开桌面客户端，并安全带入当前登录身份。</p><div v-if="!handoffFallback" class="handoff-loading"><i /><span>等待客户端响应…</span></div><div v-else class="handoff-fallback"><span>如果没有自动打开，请确认客户端已安装，或重新下载。</span><button @click="downloadClient">下载 Windows 客户端</button><button class="retry-link" @click="openClient">重新唤起</button></div><small>登录凭证 2 分钟内有效，仅可使用一次。</small></section>
    </div>
    <Transition name="notice"><div v-if="notice" class="site-notice">{{ notice }}</div></Transition>
  </div>
</template>
