<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import Icon from '../components/Icon.vue'
import { useChatStore } from '../stores/chat'
import { useSessionStore } from '../stores/session'
import { clearOperationStatus, operationStatus, setOperationStatus } from '../stores/status'

const props = defineProps<{ title: string; agentOpen: boolean }>()
const emit = defineEmits<{ 'toggle-agent': [] }>()
const route = useRoute(), chat = useChatStore(), session = useSessionStore()
const pageStatus: Record<string, string> = {
  ai: '智能体 企业智能工作台 · 会话与成果仅当前账号可见',
  dashboard: '工作、经营、合同、开票与收款统一业务链路',
  inbox: '内部消息实时同步 · 共享记录按成员权限隔离',
  mail: '个人邮件本地库 · 发送和自动规则变更需确认',
  workflow: '申请、待办与流程设计 · 审批过程全程留痕',
  crm: '客户 360 · 负责人和私有客户边界实时生效',
  finance: '当前账套 · 制单、审核、过账职责分离',
  people: '组织、员工与合同档案 · 离职不删除历史',
  inventory: '物料、往来单位与合同 · 主数据优先停用',
  kb: '文档检索同时遵循可见范围与模型出境策略',
  datatable: '业务数据表 · 结构、记录与附件统一管理',
  meeting: '独立会议系统 · 一次性 SSO 安全登录',
  'ai-admin': '模型、用途、视觉能力、配额与用量治理',
  admin: '组织、角色权限矩阵、系统设置与审计',
}
const contextualText = computed(() => operationStatus.text || pageStatus[String(route.name)] || `${props.title} · 企业数据实时同步`)
const connectionText = computed(() => chat.wsConnected ? '实时服务已连接' : '企业数据已连接')
const roleText = computed(() => session.actor?.is_system_admin ? '系统管理员' : (session.actor?.role_codes || []).join(' · ') || '企业成员')
function onStatus(event: Event): void {
  const detail = (event as CustomEvent<{ text: string; tone?: 'info' | 'success' | 'warning' | 'danger' | 'working'; timeout?: number }>).detail
  if (detail?.text) setOperationStatus(detail.text, detail.tone, detail.timeout)
}
onMounted(() => window.addEventListener('ent:operation-status', onStatus))
watch(() => route.fullPath, () => clearOperationStatus())
onBeforeUnmount(() => window.removeEventListener('ent:operation-status', onStatus))
</script>

<template>
  <footer class="statusbar" :class="operationStatus.tone">
    <span class="connection"><i />{{ connectionText }}</span>
    <span class="status-context" :title="contextualText"><Icon v-if="operationStatus.tone === 'working'" name="loader" :size="12" class="spin" /><Icon v-else-if="operationStatus.text" name="check-circle" :size="12" />{{ contextualText }}</span>
    <span class="status-role">{{ roleText }}</span>
    <button class="agent-launcher" :class="{ active: props.agentOpen, working: operationStatus.tone === 'working' && route.name === 'ai' }" title="打开 AI 助手" @click="emit('toggle-agent')"><span class="agent-pulse"><Icon name="sparkles" :size="14" /></span><span>AI 助手</span><Icon name="chevron-down" :size="11" /></button>
  </footer>
</template>

<style scoped>
.statusbar { height: 30px; flex: none; display: flex; align-items: center; gap: 14px; padding: 0 7px 0 13px; border-top: 1px solid var(--border); background: var(--bg-surface); color: var(--text-tertiary); font-size: 10px; }
.connection { display: flex; align-items: center; gap: 6px; flex: none; }
.connection i { width: 6px; height: 6px; border-radius: 50%; background: var(--success); box-shadow: 0 0 0 3px var(--success-soft); }
.status-context { flex: 1; min-width: 0; display: flex; align-items: center; gap: 5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.statusbar.success .status-context { color: var(--success); }
.statusbar.warning .status-context { color: var(--warning); }
.statusbar.danger .status-context { color: var(--danger); }
.statusbar.working .status-context { color: var(--accent); }
.status-role { flex: none; max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.agent-launcher { position: relative; height: 24px; display: flex; align-items: center; gap: 6px; flex: none; padding: 0 8px 0 5px; border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--bg-subtle); color: var(--accent); font-size: 10px; }
.agent-launcher:hover,.agent-launcher.active { border-color: var(--accent); background: var(--accent-soft); }
.agent-launcher > svg { transform: rotate(180deg); }
.agent-launcher.active > svg { transform: none; }
.agent-pulse { position: relative; width: 18px; height: 18px; display: grid; place-items: center; border-radius: 50%; background: var(--accent-soft); }
.agent-launcher.working .agent-pulse::after { position: absolute; inset: -3px; border: 1px solid var(--accent); border-radius: 50%; content: ''; animation: agent-pulse 1.4s ease-out infinite; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes agent-pulse { from { opacity: .8; transform: scale(.8); } to { opacity: 0; transform: scale(1.55); } }
@media(max-width:900px) { .status-role { display: none; }.statusbar { gap: 8px; } }
</style>
