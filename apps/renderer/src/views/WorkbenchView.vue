<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { api } from '../api/client'
import Icon from '../components/Icon.vue'
import { useSessionStore } from '../stores/session'

interface TodoItem {
  type: string
  title: string
  meta: string
  tag: string
  app: string
}

interface RecentDoc {
  title: string
  meta: string
  app: string
}

const session = useSessionStore()
const router = useRouter()

const today = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' }).format(new Date())
const greeting = computed(() => {
  const hour = new Date().getHours()
  if (hour < 6) return '夜深了'
  if (hour < 12) return '早上好'
  if (hour < 18) return '下午好'
  return '晚上好'
})

const loading = ref(false)
const wfStats = ref({ my_instances: 0, my_todo: 0, definitions: 0 })
const crmStats = ref({ customers: 0, open_tasks: 0, pipeline_amount: 0, opportunities: 0 })
const invStats = ref({ low_stock: 0, materials: 0 })
const inboxCount = ref(0)
const todos = ref<TodoItem[]>([])
const docs = ref<RecentDoc[]>([])
const insights = ref<string[]>([])

const stats = computed(() => [
  { label: '待我审批', value: wfStats.value.my_todo, hint: '流程审批任务', icon: 'clipboard-check', tone: 'accent' },
  { label: '我的流程', value: wfStats.value.my_instances, hint: '我发起的申请', icon: 'git-branch', tone: 'neutral' },
  { label: '我的客户', value: crmStats.value.customers, hint: `商机金额 ¥${Math.round(crmStats.value.pipeline_amount).toLocaleString('zh-CN')}`, icon: 'users', tone: 'neutral' },
  { label: '未读消息', value: inboxCount.value, hint: '待办与提醒汇总', icon: 'inbox', tone: 'neutral' },
])

async function load(): Promise<void> {
  loading.value = true
  const collectedTodos: TodoItem[] = []
  let inbox = 0

  const wfStatsR = await api<typeof wfStats.value>('/workflow/stats').catch(() => null)
  if (wfStatsR) wfStats.value = wfStatsR

  const crmR = await api<typeof crmStats.value>('/crm/stats').catch(() => null)
  if (crmR) crmStats.value = crmR

  const invR = await api<typeof invStats.value>('/inventory/stats').catch(() => null)
  if (invR) invStats.value = invR

  const wfTasks = await api<{ items: { id: string; node_name: string; instance_title?: string; display_no?: string }[] }>(
    '/workflow/tasks?status=pending',
  ).catch(() => ({ items: [] }))
  for (const t of wfTasks.items.slice(0, 3)) {
    inbox += 1
    collectedTodos.push({
      type: '审批',
      title: `${t.instance_title || '流程申请'} · ${t.node_name}`,
      meta: `单号 ${t.display_no || ''}`,
      tag: 'warning',
      app: 'workflow',
    })
  }

  const approvals = await api<{ items: { id: string; title: string; tool_name: string; summary: string }[] }>(
    '/agent/approvals?status=pending',
  ).catch(() => ({ items: [] }))
  for (const a of approvals.items.slice(0, 2)) {
    inbox += 1
    collectedTodos.push({
      type: 'Agent 审批',
      title: `AI 请求：${a.title || a.tool_name}`,
      meta: a.summary || '等待你确认后执行',
      tag: 'accent',
      app: 'admin',
    })
  }

  const crmTasks = await api<{ items: { id: string; title: string; description: string; due_date: string }[] }>(
    '/crm/tasks?status=open',
  ).catch(() => ({ items: [] }))
  for (const t of crmTasks.items.slice(0, 3)) {
    inbox += 1
    collectedTodos.push({
      type: '任务',
      title: t.title,
      meta: t.due_date ? `截止 ${t.due_date}` : t.description || '客户任务',
      tag: 'neutral',
      app: 'crm',
    })
  }
  todos.value = collectedTodos.slice(0, 5)
  inboxCount.value = InboxCountValue(wfTasks.items.length, approvals.items.length, crmTasks.items.length)

  const kbs = await api<{ items: { id: string; name: string; document_count: number; created_at: string | null }[] }>(
    '/kb/kbs',
  ).catch(() => ({ items: [] }))
  docs.value = kbs.items.slice(0, 4).map((kb) => ({
    title: kb.name,
    meta: `${kb.document_count} 篇文档 · 知识库`,
    app: 'kb',
  }))

  const list: string[] = []
  if (crmStats.value.opportunities > 0) {
    list.push(`当前有 ${crmStats.value.opportunities} 个商机在跟进，商机金额 ¥${Math.round(crmStats.value.pipeline_amount).toLocaleString('zh-CN')}。`)
  }
  if (wfStats.value.my_todo > 0) {
    list.push(`你有 ${wfStats.value.my_todo} 项流程审批待处理，可到「消息与待办」批量处理。`)
  }
  if (invStats.value.low_stock > 0) {
    list.push(`有 ${invStats.value.low_stock} 项物料低于安全库存，建议尽快补货。`)
  }
  if (!list.length) list.push('今天暂无需要特别关注的异常，可以到 AI 工作台让助手汇总进展。')
  insights.value = list
  loading.value = false
}

function InboxCountValue(...values: number[]): number {
  return values.reduce((sum, value) => sum + value, 0)
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">{{ greeting }}，{{ session.displayName }}</h1>
        <p class="page-subtitle">{{ today }} · 这是你今天的工作概览</p>
      </div>
      <button class="btn" @click="router.push('/inbox')">
        查看全部待办
        <Icon name="arrow-up-right" :size="15" />
      </button>
    </div>

    <div class="stats">
      <div v-for="item in stats" :key="item.label" class="card stat" :class="item.tone">
        <div class="stat-icon">
          <Icon :name="item.icon" :size="18" />
        </div>
        <div class="stat-label">{{ item.label }}</div>
        <div class="stat-value num">{{ item.value }}</div>
        <div class="stat-hint">{{ item.hint }}</div>
      </div>
    </div>

    <div class="grid">
      <div class="col-main">
        <div class="card">
          <div class="card-head">
            <h2 class="card-title">待我处理</h2>
            <span class="chip chip-neutral">{{ todos.length }} 项</span>
          </div>
          <div v-if="!todos.length" class="empty-line">{{ loading ? '加载中…' : '今天没有待处理事项' }}</div>
          <div v-else class="todo-list">
            <div v-for="item in todos" :key="item.type + item.title" class="todo">
              <span class="chip" :class="`chip-${item.tag}`">{{ item.type }}</span>
              <div class="todo-main">
                <div class="todo-title">{{ item.title }}</div>
                <div class="todo-meta">{{ item.meta }}</div>
              </div>
              <button class="btn btn-sm" @click="router.push(`/apps/${item.app}`)">处理</button>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <h2 class="card-title">最近知识库</h2>
          </div>
          <div v-if="!docs.length" class="empty-line">还没有知识库</div>
          <div v-else class="doc-list">
            <button v-for="doc in docs" :key="doc.title" class="doc" @click="router.push(`/apps/${doc.app}`)">
              <span class="doc-icon"><Icon name="file-text" :size="16" /></span>
              <span class="doc-main">
                <span class="doc-title">{{ doc.title }}</span>
                <span class="doc-meta">{{ doc.meta }}</span>
              </span>
              <Icon name="arrow-up-right" :size="14" class="doc-go" />
            </button>
          </div>
        </div>
      </div>

      <div class="col-side">
        <div class="card insight">
          <div class="insight-head">
            <span class="insight-mark"><Icon name="sparkles" :size="15" :stroke-width="2" /></span>
            <span>AI 洞察</span>
          </div>
          <ul class="insight-list">
            <li v-for="item in insights" :key="item">{{ item }}</li>
          </ul>
          <button class="btn btn-sm insight-btn" @click="router.push('/apps/ai')">
            <Icon name="cpu" :size="14" />
            继续追问
          </button>
        </div>

        <div class="card quick">
          <div class="card-head">
            <h2 class="card-title">快捷入口</h2>
          </div>
          <div class="quick-grid">
            <button class="quick-item" @click="router.push('/apps/workflow')">发起申请</button>
            <button class="quick-item" @click="router.push('/apps/crm')">新建客户</button>
            <button class="quick-item" @click="router.push('/apps/kb')">知识库检索</button>
            <button class="quick-item" @click="router.push('/apps/meeting')">发起会议</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-4);
  margin-bottom: var(--space-5);
}

.stat {
  padding: var(--space-4) var(--space-5);
  position: relative;
}

.stat-icon {
  width: 32px;
  height: 32px;
  display: grid;
  place-items: center;
  border-radius: var(--radius-md);
  background: var(--bg-muted);
  color: var(--text-secondary);
  margin-bottom: 14px;
}

.stat.accent .stat-icon {
  background: var(--accent-soft);
  color: var(--accent);
}

.stat-label {
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.stat-value {
  font-size: 28px;
  line-height: 1.2;
  font-weight: 650;
  letter-spacing: -0.02em;
  margin: 4px 0 2px;
}

.stat-hint {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.grid {
  display: grid;
  grid-template-columns: minmax(0, 1.75fr) minmax(320px, 1fr);
  gap: var(--space-4);
  align-items: start;
}

@media (min-width: 1600px) {
  .grid {
    grid-template-columns: minmax(0, 2fr) minmax(380px, 1fr);
    gap: var(--space-5);
  }
}

.col-main,
.col-side {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.todo-list {
  display: flex;
  flex-direction: column;
}

.todo {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px var(--space-5);
  border-bottom: 1px solid var(--border-subtle);
}

.todo:last-child {
  border-bottom: none;
}

.todo-main {
  flex: 1;
  min-width: 0;
}

.todo-title {
  font-weight: 550;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.todo-meta {
  margin-top: 2px;
  font-size: var(--text-sm);
  color: var(--text-tertiary);
}

.empty-line {
  padding: 28px var(--space-5);
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--text-sm);
}

.doc-list {
  display: flex;
  flex-direction: column;
  padding: 6px;
}

.doc {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  border: none;
  border-radius: var(--radius-md);
  background: transparent;
  text-align: left;
}

.doc:hover {
  background: var(--bg-hover);
}

.doc-icon {
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border-radius: var(--radius-sm);
  background: var(--bg-muted);
  color: var(--text-secondary);
  flex: none;
}

.doc-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.doc-title {
  font-size: var(--text-base);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.doc-meta {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.doc-go {
  color: var(--text-tertiary);
}

.insight {
  padding: var(--space-4) var(--space-5);
  background:
    radial-gradient(340px 180px at 100% 0%, var(--accent-soft), transparent 70%),
    var(--bg-surface);
}

.insight-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-md);
  font-weight: 600;
}

.insight-mark {
  width: 24px;
  height: 24px;
  display: grid;
  place-items: center;
  border-radius: var(--radius-sm);
  background: var(--accent);
  color: var(--accent-contrast);
}

.insight-list {
  margin: 14px 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.insight-list li {
  position: relative;
  padding-left: 14px;
  font-size: var(--text-base);
  line-height: 1.6;
  color: var(--text-secondary);
}

.insight-list li::before {
  content: '';
  position: absolute;
  left: 0;
  top: 8px;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--accent);
}

.insight-btn {
  width: 100%;
}

.quick-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  padding: var(--space-4);
}

.quick-item {
  height: 36px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  transition: border-color var(--dur-fast) var(--ease-standard), color var(--dur-fast) var(--ease-standard);
}

.quick-item:hover {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--bg-surface);
}

@media (max-width: 1100px) {
  .stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .grid {
    grid-template-columns: 1fr;
  }
}
</style>
