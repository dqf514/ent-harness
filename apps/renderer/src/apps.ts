export interface AppDef {
  id: string
  name: string
  icon: string
  to: string
  badge?: number
  /** 仅用于应用轨底部（管理类） */
  dock?: 'bottom'
}

export const APPS: AppDef[] = [
  { id: 'workbench', name: '工作台', icon: 'layout-grid', to: '/' },
  { id: 'inbox', name: '消息', icon: 'inbox', to: '/inbox' },
  { id: 'workflow', name: '流程', icon: 'git-branch', to: '/apps/workflow' },
  { id: 'finance', name: '财务', icon: 'wallet', to: '/apps/finance' },
  { id: 'inventory', name: '物料', icon: 'package', to: '/apps/inventory' },
  { id: 'datatable', name: '数据表', icon: 'grid', to: '/apps/datatable' },
  { id: 'crm', name: 'CRM', icon: 'users', to: '/apps/crm' },
  { id: 'kb', name: '知识库', icon: 'library', to: '/apps/kb' },
  { id: 'ai', name: 'AI 工作台', icon: 'cpu', to: '/apps/ai' },
  { id: 'meeting', name: '会议', icon: 'video', to: '/apps/meeting' },
  { id: 'agent', name: 'AI 管理', icon: 'cpu', to: '/apps/ai-admin', dock: 'bottom' },
  { id: 'admin', name: '管理', icon: 'sliders', to: '/apps/admin', dock: 'bottom' },
]

export const APP_PLACEHOLDER_CONTENT: Record<string, { title: string; summary: string; planned: string[] }> = {
  workflow: {
    title: '流程',
    summary: '流程设计器、表单、条件分支、或签/会签/依次审批、流程角色与待办。',
    planned: ['流程设计与发布', '我的申请与待办', '或签 / 会签 / 依次', '邮件快捷审批'],
  },
  finance: {
    title: '财务',
    summary: '账套、科目、凭证、期末结账、账簿报表、支付与固定资产。',
    planned: ['凭证录入与审核', '账簿与报表', '期末结账', '固定资产折旧'],
  },
  inventory: {
    title: '物料',
    summary: '物料、往来单位、合同与资产台账。',
    planned: ['物料档案', '往来单位', '合同管理', '资产台账'],
  },
  crm: {
    title: 'CRM',
    summary: '客户、跟进、商机、任务、提醒与客户画像。',
    planned: ['客户 360', '跟进与商机', '任务与提醒', 'AI 客户画像'],
  },
  kb: {
    title: '知识库',
    summary: '文档解析、向量检索、混合检索、在线预览与分享。',
    planned: ['文档库与多知识库', '语义检索问答', '在线预览', '权限与分享'],
  },
  ai: {
    title: 'AI 工作台',
    summary: 'Notebook 研究、对话问答、报告生成与 Skills。',
    planned: ['Notebook 研究', '流式问答', '报告生成', 'Skills 与 MCP'],
  },
  meeting: {
    title: '会议',
    summary: '视频会议、屏幕共享、录制与 AI 纪要。',
    planned: ['会议控制台', '独立会议窗口', '录制与回放', 'AI 纪要 Agent 任务'],
  },
  'ai-admin': {
    title: 'AI 管理',
    summary: '供应商与模型、路由、配额与限额、用量监控、个人 Token。',
    planned: ['供应商与模型注册', '配额与限额', '用量与成本看板', '个人访问 Token'],
  },
  admin: {
    title: '管理',
    summary: '账号、组织、角色权限矩阵、系统设置与审计。',
    planned: ['用户与组织', '角色权限矩阵', '系统设置', '审计日志'],
  },
}

export function findApp(id: string): AppDef | undefined {
  return APPS.find((app) => app.id === id)
}

export const PERMISSION_HINTS: Record<string, string> = {
  workflow: 'workflow.self',
  finance: 'finance.vouchers',
  inventory: 'inventory.materials',
  datatable: 'data.records',
  crm: 'crm.customer',
  kb: 'kb.knowledge',
  ai: 'ai.gateway',
  meeting: 'meeting.join',
  'ai-admin': 'ai.providers',
  admin: 'iam.roles',
}
