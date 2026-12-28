export type AppSection = 'intelligence' | 'collaboration' | 'business' | 'resources' | 'insight' | 'management'

export interface AppDef {
  id: string
  name: string
  icon: string
  to: string
  section: AppSection
  badge?: number
  dock?: 'bottom'
}

export const APP_SECTIONS: Record<AppSection, string> = {
  intelligence: '智能工作',
  collaboration: '沟通与流程',
  business: '业务运营',
  resources: '知识与数据',
  insight: '经营洞察',
  management: '平台管理',
}

export const APPS: AppDef[] = [
  { id: 'ai', name: '工作台', icon: 'sparkles', to: '/apps/ai', section: 'intelligence' },
  { id: 'inbox', name: '消息', icon: 'message-circle', to: '/inbox', section: 'collaboration' },
  { id: 'mail', name: '邮件', icon: 'mail', to: '/apps/mail', section: 'collaboration' },
  { id: 'workflow', name: '流程', icon: 'workflow', to: '/apps/workflow', section: 'collaboration' },
  { id: 'meeting', name: '会议', icon: 'video', to: '/apps/meeting', section: 'collaboration' },
  { id: 'crm', name: '客户', icon: 'contact', to: '/apps/crm', section: 'business' },
  { id: 'finance', name: '财务', icon: 'landmark', to: '/apps/finance', section: 'business' },
  { id: 'people', name: '人事', icon: 'id-card', to: '/apps/people', section: 'business' },
  { id: 'inventory', name: '库存', icon: 'warehouse', to: '/apps/inventory', section: 'business' },
  { id: 'kb', name: '知识库', icon: 'book-open', to: '/apps/kb', section: 'resources' },
  { id: 'datatable', name: '数据表', icon: 'table', to: '/apps/datatable', section: 'resources' },
  { id: 'dashboard', name: '看板', icon: 'bar-chart', to: '/apps/dashboard', section: 'insight' },
  { id: 'agent', name: 'AI 管理', icon: 'bot', to: '/apps/ai-admin', section: 'management', dock: 'bottom' },
  { id: 'admin', name: '系统管理', icon: 'settings', to: '/apps/admin', section: 'management', dock: 'bottom' },
]

export const APP_PLACEHOLDER_CONTENT: Record<string, { title: string; summary: string; planned: string[] }> = {
  workflow: { title: '流程', summary: '流程设计器、表单、条件分支、或签/会签/依次审批、流程角色与待办。', planned: ['流程设计与发布', '我的申请与待办', '或签 / 会签 / 依次', '邮件快捷审批'] },
  finance: { title: '财务', summary: '账套、科目、凭证、期末结账、账簿报表、支付与固定资产。', planned: ['凭证录入与审核', '账簿与报表', '期末结账', '固定资产折旧'] },
  inventory: { title: '物料', summary: '物料、往来单位、合同与资产台账。', planned: ['物料档案', '往来单位', '合同管理', '资产台账'] },
  crm: { title: '客户', summary: '客户、跟进、商机、任务、提醒与客户画像。', planned: ['客户 360', '跟进与商机', '任务与提醒', 'AI 客户画像'] },
  kb: { title: '知识库', summary: '文档解析、检索、在线预览与安全分享。', planned: ['文档库与多知识库', '检索问答', '在线预览', '权限与分享'] },
  ai: { title: '工作台', summary: '智能体 驱动的对话、内部工具、附件理解、研究和成果文件。', planned: ['统一对话', '内部业务工具', '报告生成', '成果文件'] },
  meeting: { title: '会议', summary: '通过独立链接进入会议系统，使用一次性身份票据完成安全登录。', planned: ['独立会议窗口', '统一身份', '后续会议系统适配'] },
  'ai-admin': { title: 'AI 管理', summary: '供应商与模型、路由、配额与限额、用量监控、个人 Token。', planned: ['供应商与模型注册', '配额与限额', '用量与成本看板', '个人访问 Token'] },
  admin: { title: '系统管理', summary: '账号、组织、角色权限矩阵、系统设置与审计。', planned: ['用户与组织', '角色权限矩阵', '系统设置', '审计日志'] },
}

export function findApp(id: string): AppDef | undefined {
  return APPS.find((app) => app.id === id)
}

export const PERMISSION_HINTS: Record<string, string> = {
  workflow: 'workflow.self',
  crm: 'crm.customer',
  finance: 'finance.vouchers',
  people: 'people.employees',
  inventory: 'inventory.materials',
  datatable: 'data.records',
  kb: 'kb.knowledge',
  ai: 'agent.chat',
  meeting: 'meeting.join',
  mail: 'mail.personal',
  agent: 'ai.providers',
  admin: 'iam.roles',
}
