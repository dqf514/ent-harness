<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, ApiError, getApiBase, getToken } from '../api/client'
import Icon from '../components/Icon.vue'
import { formatDateTime } from '../utils/datetime'

const events = ref<any[]>([]), loading = ref(false), error = ref(''), expanded = ref(''), verification = ref<any>(null)
const filters = ref({ actor_id: '', action: '', resource_type: '', resource_id: '', start: '', end: '' })
const actionLabels: Record<string, string> = { 'finance.voucher.create': '凭证创建', 'finance.voucher.review': '凭证审核', 'finance.voucher.post': '凭证过账', 'people.employee.offboard': '员工离职', 'sales.contract.approve': '合同生效', 'sales.invoice.issue': '销售开票', 'sales.receipt.confirm': '销售收款', 'workflow.task.approved': '流程通过', 'workflow.task.rejected': '流程驳回' }
function query() { const params = new URLSearchParams(); Object.entries(filters.value).forEach(([key, value]) => { if (value) params.set(key, value) }); return params.toString() }
async function load() { loading.value = true; error.value = ''; try { events.value = (await api<{ items: any[] }>(`/platform/audit/events?${query()}`)).items } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '审计日志加载失败' } finally { loading.value = false } }
async function verify() { try { verification.value = await api('/platform/audit/verify') } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '验证失败' } }
async function exportCsv() {
  try {
    const response = await fetch(`${getApiBase()}/platform/audit/export?${query()}`, { headers: { Authorization: `Bearer ${getToken()}` } })
    if (!response.ok) throw new Error('导出失败')
    const url = URL.createObjectURL(await response.blob()); const link = document.createElement('a'); link.href = url; link.download = 'ent-audit-events.csv'; link.click(); URL.revokeObjectURL(url)
  } catch (exc) { error.value = exc instanceof Error ? exc.message : '导出失败' }
}
onMounted(load)
</script>

<template>
  <div class="audit-panel">
    <div class="audit-head"><div><h2>审计日志</h2><p>关键业务操作与变更前后内容，哈希链用于发现历史记录被修改</p></div><div><button class="btn btn-sm" @click="verify"><Icon name="shield-check" :size="14" />验证证据链</button><button class="btn btn-sm" @click="exportCsv">导出 CSV</button></div></div>
    <div v-if="verification" class="verification" :class="{ invalid: !verification.valid }"><Icon :name="verification.valid ? 'check-circle' : 'x'" :size="16" />{{ verification.valid ? `证据链完整，已验证 ${verification.checked} 条事件` : `证据链在序号 ${verification.broken_sequence} 处断裂，请立即调查` }}</div>
    <div class="audit-filters"><input v-model="filters.actor_id" placeholder="操作人 ID" /><input v-model="filters.action" placeholder="动作，如 finance.voucher.post" /><select v-model="filters.resource_type"><option value="">全部资源</option><option value="finance_voucher">财务凭证</option><option value="sales_contract">销售合同</option><option value="sales_invoice">销售发票</option><option value="sales_receipt">销售收款</option><option value="people_employee">员工</option><option value="workflow_instance">流程实例</option><option value="kb_document">知识文档</option></select><input v-model="filters.start" type="datetime-local" /><input v-model="filters.end" type="datetime-local" /><button class="btn btn-sm" @click="load">查询</button></div>
    <div v-if="error" class="alert">{{ error }}</div><div v-if="loading" class="card state">加载中…</div>
    <div v-else class="audit-list"><button v-for="event in events" :key="event.id" class="audit-event" @click="expanded = expanded === event.id ? '' : event.id"><div class="event-main"><span class="sequence">#{{ event.sequence }}</span><span class="event-action"><b>{{ actionLabels[event.action] || event.action }}</b><small>{{ event.resource_type }} · {{ event.resource_label || event.resource_id }}</small></span><span class="actor">{{ event.actor_name }}<small>{{ event.actor_id }}</small></span><time>{{ formatDateTime(event.created_at) }}</time><code>{{ event.event_hash.slice(0, 10) }}…</code></div><div v-if="expanded === event.id" class="event-detail"><div><h4>变更前</h4><pre>{{ JSON.stringify(event.before, null, 2) }}</pre></div><div><h4>变更后</h4><pre>{{ JSON.stringify(event.after, null, 2) }}</pre></div><div class="event-context"><h4>上下文与证据</h4><pre>{{ JSON.stringify(event.context, null, 2) }}</pre><p>上一事件哈希：{{ event.previous_hash || '创世事件' }}</p><p>当前事件哈希：{{ event.event_hash }}</p></div></div></button><div v-if="!events.length" class="state">当前筛选条件下没有审计事件</div></div>
  </div>
</template>

<style scoped>
.audit-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}.audit-head h2{margin:0 0 5px;font-size:18px}.audit-head p{margin:0;color:var(--text-tertiary);font-size:12px}.audit-head>div:last-child{display:flex;gap:7px}.verification{display:flex;align-items:center;gap:7px;margin-bottom:12px;padding:10px 12px;border-radius:var(--radius-md);background:var(--success-soft);color:var(--success);font-size:12px}.verification.invalid{background:var(--danger-soft);color:var(--danger)}.audit-filters{display:grid;grid-template-columns:1fr 1.2fr 1fr 1fr 1fr auto;gap:7px;margin-bottom:14px}.audit-filters input,.audit-filters select{min-width:0;height:34px;padding:0 9px;border:1px solid var(--border);border-radius:var(--radius-md);background:var(--bg-surface);color:var(--text-primary);font-size:11px}.audit-list{display:flex;flex-direction:column;gap:8px}.audit-event{display:block;width:100%;padding:0;border:1px solid var(--border);border-radius:var(--radius-md);background:var(--bg-surface);text-align:left}.event-main{display:grid;grid-template-columns:55px 1.5fr .8fr .8fr 80px;align-items:center;gap:12px;padding:13px 15px}.sequence{color:var(--text-tertiary);font-family:var(--font-mono);font-size:10px}.event-action,.actor{display:flex;flex-direction:column;gap:4px}.event-action b{font-size:12px}.event-action small,.actor small{color:var(--text-tertiary);font-size:9px}.event-main time{color:var(--text-secondary);font-size:10px}.event-main code{color:var(--text-tertiary);font-size:9px}.event-detail{display:grid;grid-template-columns:1fr 1fr;gap:12px;padding:14px;border-top:1px solid var(--border);background:var(--bg-subtle)}.event-detail h4{margin:0 0 7px;font-size:11px}.event-detail pre{max-height:260px;overflow:auto;margin:0;color:var(--text-secondary);font-size:10px;white-space:pre-wrap;word-break:break-all}.event-context{grid-column:1/-1}.event-context p{color:var(--text-tertiary);font-family:var(--font-mono);font-size:9px;word-break:break-all}.state{padding:40px;text-align:center;color:var(--text-tertiary)}.alert{margin-bottom:12px;padding:10px;border-radius:var(--radius-md);background:var(--danger-soft);color:var(--danger)}@media(max-width:1100px){.audit-filters{grid-template-columns:1fr 1fr}.event-main{grid-template-columns:45px 1.5fr .8fr}.event-main time,.event-main code{display:none}}
</style>
