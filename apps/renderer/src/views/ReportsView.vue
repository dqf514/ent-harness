<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'
import { today, formatDateTime } from '../utils/datetime'

const report = ref<any>(null), brief = ref(''), loading = ref(false), error = ref(''), toast = ref(''), kbs = ref<any[]>([]), selectedKb = ref('')
const maxTrend = computed(() => Math.max(1, ...(report.value?.trend || []).flatMap((item: any) => [item.invoiced, item.received])))
const riskLabels: Record<string, string> = { overdue_invoice: '逾期应收', overdue_milestone: '执行逾期', stale_approval: '审批超时', cash_reconciliation: '资金差异' }
function money(value: number) { return `¥ ${Number(value || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` }
function notify(message: string) { toast.value = message; window.setTimeout(() => toast.value = '', 2400) }
async function load() {
  loading.value = true; error.value = ''
  try { const result = await api<{ report: any; text: string }>('/reports/executive/brief'); report.value = result.report; brief.value = result.text } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '经营报告加载失败' } finally { loading.value = false }
}
async function copyPrompt() {
  await navigator.clipboard.writeText(`请基于以下真实经营数据生成一份总经理管理简报，分析经营质量、现金回收、组织效率和风险优先级，不得编造数据：\n\n${brief.value}\n\n风险明细：${JSON.stringify(report.value.risks, null, 2)}`)
  notify('AI 管理简报提示词已复制')
}
async function saveBrief() {
  if (!selectedKb.value || !report.value) return
  try {
    await api(`/kb/kbs/${selectedKb.value}/documents`, { method: 'POST', body: JSON.stringify({ title: `经营简报 ${today()}`, content: `# 企业经营简报\n\n${brief.value}\n\n## 风险事项\n\n${report.value.risks.map((r: any) => `- ${r.title}：${money(r.amount)}，节点 ${r.due_date}`).join('\n')}`, content_type: 'text/markdown' }) })
    notify('经营简报已保存到知识库')
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '保存失败' }
}
function exportJson() {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report.value, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a'); link.href = url; link.download = `executive-report-${today()}.json`; link.click(); URL.revokeObjectURL(url)
}
onMounted(async () => { await load(); try { kbs.value = (await api<{ items: any[] }>('/kb/kbs')).items; selectedKb.value = kbs.value[0]?.id || '' } catch { /* 无知识库编辑权限 */ } })
</script>

<template>
  <div class="page">
    <div class="page-head"><div><h1 class="page-title">经营报告</h1><p class="page-subtitle">销售、回款、资金、组织与流程的真实经营视图，供销售总监和总经理决策</p></div><div class="head-actions"><button class="btn" @click="exportJson">导出数据</button><button class="btn" @click="copyPrompt"><Icon name="sparkles" :size="15" />AI 分析</button><button class="btn btn-primary" @click="load">刷新报告</button></div></div>
    <div v-if="error" class="alert">{{ error }}</div><div v-if="loading" class="card state">正在汇总经营数据…</div>
    <template v-else-if="report">
      <div class="report-meta">数据生成于 {{ formatDateTime(report.generated_at) }} · 所有数字直接来自业务单据</div>
      <div class="stats-grid"><div class="card stat"><span>合同金额</span><strong>{{ money(report.sales.contract_amount) }}</strong><small>执行中 {{ report.sales.active_contracts }} 份</small></div><div class="card stat"><span>累计收款 / 开票</span><strong>{{ money(report.sales.received_amount) }}</strong><small>开票 {{ money(report.sales.invoiced_amount) }}</small></div><div class="card stat" :class="{ warning: report.sales.receivable_amount > 0 }"><span>应收余额</span><strong>{{ money(report.sales.receivable_amount) }}</strong><small>关注逾期与催收节奏</small></div><div class="card stat"><span>资金账面余额</span><strong>{{ money(report.cash.book_balance) }}</strong><small>对账差异 {{ money(report.cash.unreconciled_difference) }}</small></div></div>
      <div class="secondary-grid"><div class="card"><span>销售储备</span><strong>{{ report.sales.pipeline_count }} 个商机</strong><p>预计金额 {{ money(report.sales.pipeline_amount) }}</p></div><div class="card"><span>组织效能</span><strong>{{ report.people.active_employees }} 人在职</strong><p>试用期 {{ report.people.probation }} · 本月离职 {{ report.people.offboarded_this_month }}</p></div><div class="card"><span>流程效率</span><strong>{{ report.workflow.pending_tasks }} 项待审批</strong><p>运行中 {{ report.workflow.running }} · 超 3 天 {{ report.workflow.stale_tasks }}</p></div><div class="card"><span>人事风险</span><strong>{{ report.people.contracts_expiring_30d }} 份合同将到期</strong><p>未来 30 天需续签或处理</p></div></div>
      <div class="report-layout"><section class="card trend-card"><div class="section-head"><h2>开票与收款趋势</h2><span>最近 6 个业务月份</span></div><div v-if="report.trend.length" class="trend"><div v-for="item in report.trend" :key="item.month" class="trend-row"><span>{{ item.month }}</span><div><i class="invoice" :style="{ width: `${item.invoiced / maxTrend * 100}%` }" /><i class="received" :style="{ width: `${item.received / maxTrend * 100}%` }" /></div><b>{{ money(item.received) }}</b></div></div><div v-else class="state">暂无业务趋势数据</div><div class="legend"><span><i class="invoice" />开票金额</span><span><i class="received" />收款金额</span></div></section><section class="card brief-card"><div class="section-head"><h2>管理简报</h2><Icon name="sparkles" :size="17" /></div><p v-for="line in brief.split('\n')" :key="line">{{ line }}</p><div class="save-brief"><select v-model="selectedKb"><option value="">选择知识库</option><option v-for="kb in kbs" :value="kb.id">{{ kb.name }}</option></select><button class="btn btn-sm" :disabled="!selectedKb" @click="saveBrief">保存到知识库</button></div></section></div>
      <section class="card risk-card"><div class="section-head"><h2>经营风险与待办</h2><span>{{ report.risks.length }} 项需要关注</span></div><div v-for="risk in report.risks" :key="`${risk.type}-${risk.resource_id}`" class="risk-row"><i class="risk-type" :class="risk.type">{{ riskLabels[risk.type] || risk.type }}</i><span><b>{{ risk.title }}</b><small>业务节点 {{ risk.due_date }}</small></span><strong :class="{ danger: risk.amount > 0 }">{{ risk.amount ? money(risk.amount) : '待处理' }}</strong></div><div v-if="!report.risks.length" class="empty-risk"><Icon name="check-circle" :size="24" />当前没有识别到经营风险事项</div></section>
    </template>
    <Transition name="toast"><div v-if="toast" class="toast">{{ toast }}</div></Transition>
  </div>
</template>

<style scoped>
.head-actions{display:flex;gap:8px}.report-meta{margin:-8px 0 16px;color:var(--text-tertiary);font-size:11px}.stats-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}.stat{padding:19px 20px;display:flex;flex-direction:column;gap:7px}.stat>span,.secondary-grid span{color:var(--text-secondary);font-size:12px}.stat strong{font-size:23px;letter-spacing:-.035em}.stat small{color:var(--text-tertiary);font-size:11px}.stat.warning{border-color:var(--warning)}.secondary-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:14px 0}.secondary-grid .card{padding:16px 19px}.secondary-grid strong{display:block;margin:9px 0 5px;font-size:16px}.secondary-grid p{margin:0;color:var(--text-tertiary);font-size:11px}.report-layout{display:grid;grid-template-columns:1.15fr .85fr;gap:14px}.trend-card,.brief-card,.risk-card{padding:20px}.section-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px}.section-head h2{margin:0;font-size:16px}.section-head>span{color:var(--text-tertiary);font-size:11px}.trend-row{display:grid;grid-template-columns:62px 1fr 100px;align-items:center;gap:12px;margin:16px 0;font-size:11px}.trend-row>div{display:flex;flex-direction:column;gap:5px}.trend-row i{display:block;height:6px;min-width:2px;border-radius:4px}.invoice{background:var(--accent)}.received{background:var(--success)}.trend-row b{text-align:right;font-size:11px}.legend{display:flex;gap:16px;margin-top:20px;color:var(--text-tertiary);font-size:10px}.legend span{display:flex;align-items:center;gap:5px}.legend i{width:8px;height:8px;border-radius:2px}.brief-card>p{padding:9px 0;margin:0;border-bottom:1px solid var(--border-subtle);color:var(--text-secondary);font-size:12px;line-height:1.75}.save-brief{display:flex;gap:7px;margin-top:16px}.save-brief select{flex:1;min-width:0;border:1px solid var(--border);border-radius:var(--radius-md);background:var(--bg-surface);color:var(--text-primary)}.risk-card{margin-top:14px}.risk-row{display:flex;align-items:center;gap:13px;padding:12px 0;border-bottom:1px solid var(--border-subtle)}.risk-type{min-width:64px;padding:4px 7px;border-radius:var(--radius-sm);background:var(--warning-soft);color:var(--warning);font-size:10px;font-style:normal;text-align:center}.risk-row>span{display:flex;flex:1;flex-direction:column;gap:4px}.risk-row small{color:var(--text-tertiary);font-size:10px}.danger{color:var(--danger)}.empty-risk{display:flex;align-items:center;justify-content:center;gap:8px;padding:30px;color:var(--success)}.state{padding:35px;text-align:center;color:var(--text-tertiary)}.alert{margin-bottom:14px;padding:10px 12px;border-radius:var(--radius-md);background:var(--danger-soft);color:var(--danger)}.toast{position:fixed;z-index:100;bottom:25px;left:50%;transform:translateX(-50%);padding:10px 18px;border-radius:var(--radius-full);background:var(--text-primary);color:var(--bg-surface)}@media(max-width:1200px){.stats-grid,.secondary-grid{grid-template-columns:repeat(2,1fr)}.report-layout{grid-template-columns:1fr}}
</style>
