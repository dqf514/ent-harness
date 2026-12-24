<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { api } from '../api/client'
import Icon from '../components/Icon.vue'

interface InboxItem {
  id: string
  kind: 'approval' | 'agent' | 'flow' | 'reminder'
  title: string
  desc: string
  meta: string
  action: 'workflow' | 'agent' | null
  target?: string
}

const router = useRouter()
const filters = [
  { id: 'all', label: '全部' },
  { id: 'approval', label: '审批' },
  { id: 'agent', label: 'Agent' },
  { id: 'flow', label: '流程' },
  { id: 'reminder', label: '提醒' },
] as const

const active = ref<string>('all')
const toast = ref('')
const loading = ref(false)
const error = ref('')
const items = ref<InboxItem[]>([])

const filtered = computed(() =>
  active.value === 'all' ? items.value : items.value.filter((item) => item.kind === active.value),
)

const icons = {
  approval: 'clipboard-check',
  agent: 'sparkles',
  flow: 'git-branch',
  reminder: 'bell',
} as const

const labels = {
  approval: '审批',
  agent: 'Agent',
  flow: '流程',
  reminder: '提醒',
} as const

const tones = {
  approval: 'chip-warning',
  agent: 'chip-accent',
  flow: 'chip-neutral',
  reminder: 'chip-success',
} as const

function notify(message: string): void {
  toast.value = message
  window.setTimeout(() => (toast.value = ''), 2400)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  const result: InboxItem[] = []
  const failed: string[] = []

  try {
    const tasks = await api<{
      items: { id: string; instance_id: string; node_name: string; instance_title?: string; display_no?: string; created_at: string | null }[]
    }>('/workflow/tasks?status=pending')
    for (const t of tasks.items) {
      result.push({
        id: `wf:${t.id}`,
        kind: 'approval',
        title: `${t.instance_title || '流程申请'} · ${t.node_name}`,
        desc: `单号 ${t.display_no || ''}，等待你审批。`,
        meta: timeAgo(t.created_at),
        action: 'workflow',
        target: t.id,
      })
    }
  } catch {
    failed.push('流程待办')
  }

  try {
    const approvals = await api<{
      items: { id: string; tool_name: string; title: string; summary: string; status: string; created_at: string | null }[]
    }>('/agent/approvals?status=pending')
    for (const a of approvals.items) {
      result.push({
        id: `agent:${a.id}`,
        kind: 'agent',
        title: `AI 请求：${a.title || a.tool_name}`,
        desc: a.summary || 'AI 助手请求执行写操作，等待确认后生效。',
        meta: timeAgo(a.created_at),
        action: 'agent',
        target: a.id,
      })
    }
  } catch {
    failed.push('Agent 审批')
  }

  try {
    const crmTasks = await api<{ items: { id: string; title: string; description: string; due_date: string; status: string; created_at: string | null }[] }>(
      '/crm/tasks?status=open',
    )
    for (const t of crmTasks.items) {
      result.push({
        id: `crm:${t.id}`,
        kind: 'reminder',
        title: t.title,
        desc: t.description || `截止 ${t.due_date || '未设置'}`,
        meta: t.due_date ? `截止 ${t.due_date}` : timeAgo(t.created_at),
        action: null,
      })
    }
  } catch {
    failed.push('客户任务')
  }

  try {
    const instances = await api<{ items: { id: string; title: string; display_no: string; status: string; created_at: string | null }[] }>(
      '/workflow/instances?scope=mine',
    )
    for (const inst of instances.items.filter((i) => i.status === 'running').slice(0, 5)) {
      result.push({
        id: `flow:${inst.id}`,
        kind: 'flow',
        title: inst.title,
        desc: `流程进行中 · 单号 ${inst.display_no}`,
        meta: timeAgo(inst.created_at),
        action: null,
      })
    }
  } catch {
    failed.push('我的流程')
  }

  items.value = result
  if (failed.length && !result.length) error.value = `部分数据加载失败：${failed.join('、')}`
  loading.value = false
}

function timeAgo(value: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  const diff = Date.now() - date.getTime()
  if (Number.isNaN(diff)) return value.slice(0, 16).replace('T', ' ')
  const minutes = Math.floor(diff / 60000)
  if (minutes < 1) return '刚刚'
  if (minutes < 60) return `${minutes} 分钟前`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} 小时前`
  return value.slice(0, 16).replace('T', ' ')
}

async function act(item: InboxItem, approved: boolean): Promise<void> {
  try {
    if (item.action === 'workflow' && item.target) {
      await api(`/workflow/tasks/${item.target}/decide`, {
        method: 'POST',
        body: JSON.stringify({ approve: approved, comment: '' }),
      })
    } else if (item.action === 'agent' && item.target) {
      await api(`/agent/approvals/${item.target}/decide`, {
        method: 'POST',
        body: JSON.stringify({ approve: approved }),
      })
    } else {
      if (item.kind === 'reminder') router.push('/apps/crm')
      else router.push('/apps/workflow')
      return
    }
    items.value = items.value.filter((current) => current.id !== item.id)
    notify(approved ? `已通过：${item.title}` : `已驳回：${item.title}`)
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : '操作失败'
  }
}

function open(item: InboxItem): void {
  if (item.kind === 'reminder') router.push('/apps/crm')
  else if (item.kind === 'agent') router.push('/apps/admin')
  else router.push('/apps/workflow')
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">消息与待办</h1>
        <p class="page-subtitle">流程审批、Agent 写操作确认与任务提醒，都在这里统一处理</p>
      </div>
      <button class="btn btn-sm" :disabled="loading" @click="load">
        <Icon name="loader" :size="14" />
        刷新
      </button>
    </div>

    <div v-if="error" class="alert">{{ error }}</div>

    <div class="filters">
      <button
        v-for="filter in filters"
        :key="filter.id"
        class="filter"
        :class="{ active: active === filter.id }"
        @click="active = filter.id"
      >
        {{ filter.label }}
      </button>
    </div>

    <div v-if="loading" class="card state">加载中…</div>

    <div v-else class="inbox">
      <div v-for="item in filtered" :key="item.id" class="card item">
        <span class="item-icon" :class="item.kind">
          <Icon :name="icons[item.kind]" :size="18" />
        </span>
        <div class="item-main">
          <div class="item-top">
            <span class="chip" :class="tones[item.kind]">{{ labels[item.kind] }}</span>
            <span class="item-title">{{ item.title }}</span>
          </div>
          <div class="item-desc">{{ item.desc }}</div>
          <div class="item-meta">{{ item.meta }}</div>
        </div>
        <div class="item-actions">
          <template v-if="item.action">
            <button class="btn btn-sm btn-ghost" @click="act(item, false)">驳回</button>
            <button class="btn btn-sm btn-primary" @click="act(item, true)">通过</button>
          </template>
          <button v-else class="btn btn-sm" @click="open(item)">查看</button>
        </div>
      </div>

      <div v-if="!filtered.length" class="empty">
        <div class="empty-title">这里已经清空了</div>
        <div class="empty-sub">新的审批、Agent 确认与提醒会出现在这里</div>
      </div>
    </div>

    <Transition name="toast">
      <div v-if="toast" class="toast">{{ toast }}</div>
    </Transition>
  </div>
</template>

<style scoped>
.alert {
  margin-bottom: var(--space-4);
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: var(--text-sm);
}

.filters {
  display: flex;
  gap: 6px;
  margin-bottom: var(--space-4);
}

.filter {
  height: 30px;
  padding: 0 12px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-weight: 500;
}

.filter:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.filter.active {
  background: var(--accent-soft);
  border-color: transparent;
  color: var(--accent);
}

.state {
  padding: 56px 20px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--text-sm);
}

.inbox {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(520px, 1fr));
  gap: 12px;
  align-items: start;
}

@media (max-width: 1100px) {
  .inbox {
    grid-template-columns: 1fr;
  }
}

.item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: var(--space-4) var(--space-5);
}

.item-icon {
  width: 36px;
  height: 36px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: var(--radius-md);
  background: var(--bg-muted);
  color: var(--text-secondary);
}

.item-icon.agent {
  background: var(--accent-soft);
  color: var(--accent);
}

.item-icon.approval {
  background: var(--warning-soft);
  color: var(--warning);
}

.item-icon.reminder {
  background: var(--success-soft);
  color: var(--success);
}

.item-main {
  flex: 1;
  min-width: 0;
}

.item-top {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.item-title {
  font-size: var(--text-md);
  font-weight: 600;
}

.item-desc {
  margin-top: 6px;
  color: var(--text-secondary);
  line-height: 1.6;
}

.item-meta {
  margin-top: 6px;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
}

.item-actions {
  flex: none;
  display: flex;
  gap: 6px;
  padding-top: 2px;
}

.empty {
  grid-column: 1 / -1;
  padding: 64px 24px;
  text-align: center;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
}

.empty-title {
  font-size: var(--text-md);
  font-weight: 600;
}

.empty-sub {
  margin-top: 4px;
  color: var(--text-tertiary);
  font-size: var(--text-sm);
}

.toast {
  position: fixed;
  left: 50%;
  bottom: 28px;
  transform: translateX(-50%);
  padding: 9px 16px;
  border-radius: var(--radius-full);
  background: var(--text-primary);
  color: var(--bg-surface);
  font-size: var(--text-sm);
  box-shadow: var(--shadow-lg);
  z-index: 50;
}

.toast-enter-active,
.toast-leave-active {
  transition: opacity var(--dur-base) var(--ease-standard), transform var(--dur-base) var(--ease-standard);
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translate(-50%, 6px);
}
</style>
