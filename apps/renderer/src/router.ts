import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'

import { useSessionStore } from './stores/session'
import AdminView from './views/AdminView.vue'
import AiAdminView from './views/AiAdminView.vue'
import AiWorkspaceView from './views/AiWorkspaceView.vue'
import AppShell from './shell/AppShell.vue'
import CrmView from './views/CrmView.vue'
import ChangePasswordView from './views/ChangePasswordView.vue'
import DataTableView from './views/DataTableView.vue'
import FinanceView from './views/FinanceView.vue'
import ForgotPasswordView from './views/ForgotPasswordView.vue'
import InventoryView from './views/InventoryView.vue'
import KbView from './views/KbView.vue'
import LoginView from './views/LoginView.vue'
import MeetingView from './views/MeetingView.vue'
import MessagesView from './views/MessagesView.vue'
import PlaceholderView from './views/PlaceholderView.vue'
import SetupView from './views/SetupView.vue'
import WorkflowView from './views/WorkflowView.vue'
import WorkbenchView from './views/WorkbenchView.vue'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: LoginView, meta: { public: true } },
  { path: '/forgot-password', name: 'forgot-password', component: ForgotPasswordView, meta: { public: true } },
  { path: '/password', name: 'password', component: ChangePasswordView, meta: { title: '修改密码' } },
  { path: '/setup', name: 'setup', component: SetupView, meta: { title: '企业初始化' } },
  {
    path: '/',
    component: AppShell,
    children: [
      { path: '', name: 'workbench', component: WorkbenchView, meta: { title: '工作台' } },
      { path: 'inbox', name: 'inbox', component: MessagesView, meta: { title: '消息' } },
      { path: 'apps/workflow', name: 'workflow', component: WorkflowView, meta: { title: '流程' } },
      { path: 'apps/finance', name: 'finance', component: FinanceView, meta: { title: '财务' } },
      { path: 'apps/inventory', name: 'inventory', component: InventoryView, meta: { title: '物料' } },
      { path: 'apps/datatable', name: 'datatable', component: DataTableView, meta: { title: '数据表' } },
      { path: 'apps/crm', name: 'crm', component: CrmView, meta: { title: 'CRM' } },
      { path: 'apps/kb', name: 'kb', component: KbView, meta: { title: '知识库' } },
      { path: 'apps/meeting', name: 'meeting', component: MeetingView, meta: { title: '会议' } },
      { path: 'apps/ai', name: 'ai', component: AiWorkspaceView, meta: { title: 'AI 工作台' } },
      { path: 'apps/ai-admin', name: 'ai-admin', component: AiAdminView, meta: { title: 'AI 管理' } },
      { path: 'apps/admin', name: 'admin', component: AdminView, meta: { title: '管理' } },
      { path: 'apps/:appId', name: 'app', component: PlaceholderView, meta: { title: '应用' } },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const session = useSessionStore()
  if (to.meta.public) {
    return session.isAuthenticated ? '/' : true
  }
  if (!session.actor) {
    await session.restore()
  }
  if (!session.actor) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (to.path !== '/setup' && session.meta?.setup && !session.meta.setup.setup_completed) {
    return { path: '/setup', query: { redirect: to.fullPath } }
  }
  if (to.path !== '/password' && session.actor.must_change_password) {
    return { path: '/password', query: { redirect: to.fullPath } }
  }
  return true
})
