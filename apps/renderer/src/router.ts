import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'

import { useSessionStore } from './stores/session'
import { PERMISSION_HINTS } from './apps'
import AdminView from './views/AdminView.vue'
import AiAdminView from './views/AiAdminView.vue'
import AiWorkspaceView from './views/AiWorkspaceView.vue'
import AppShell from './shell/AppShell.vue'
import CrmView from './views/CrmView.vue'
import ChangePasswordView from './views/ChangePasswordView.vue'
import ClientConnectView from './views/ClientConnectView.vue'
import DataTableView from './views/DataTableView.vue'
import DashboardView from './views/DashboardView.vue'
import FinanceView from './views/FinanceView.vue'
import ForgotPasswordView from './views/ForgotPasswordView.vue'
import InventoryView from './views/InventoryView.vue'
import KbView from './views/KbView.vue'
import LoginView from './views/LoginView.vue'
import MailView from './views/MailView.vue'
import MeetingView from './views/MeetingView.vue'
import MessagesView from './views/MessagesView.vue'
import PeopleView from './views/PeopleView.vue'
import PlaceholderView from './views/PlaceholderView.vue'
import SetupView from './views/SetupView.vue'
import WorkflowView from './views/WorkflowView.vue'
import MobileShell from './mobile/MobileShell.vue'
import MobileWorkspace from './mobile/MobileWorkspace.vue'
import MobileMessages from './mobile/MobileMessages.vue'
import MobileApprovals from './mobile/MobileApprovals.vue'
import MobileProfile from './mobile/MobileProfile.vue'
import { isMobileBrowser } from './mobile/state'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: LoginView, meta: { public: true } },
  { path: '/forgot-password', name: 'forgot-password', component: ForgotPasswordView, meta: { public: true } },
  { path: '/connect', name: 'client-connect', component: ClientConnectView, meta: { public: true, allowAuthenticated: true } },
  { path: '/password', name: 'password', component: ChangePasswordView, meta: { title: '修改密码' } },
  { path: '/setup', name: 'setup', component: SetupView, meta: { title: '企业初始化' } },
  {
    path: '/m',
    component: MobileShell,
    children: [
      { path: '', redirect: '/m/workspace' },
      { path: 'workspace', name: 'mobile-workspace', component: MobileWorkspace, meta: { title: '工作台' } },
      { path: 'messages', name: 'mobile-messages', component: MobileMessages, meta: { title: '消息' } },
      { path: 'approval', name: 'mobile-approval', component: MobileApprovals, meta: { title: '审批' } },
      { path: 'me', name: 'mobile-me', component: MobileProfile, meta: { title: '我的' } },
    ],
  },
  {
    path: '/',
    component: AppShell,
    children: [
      { path: '', redirect: '/apps/ai' },
      { path: 'inbox', name: 'inbox', component: MessagesView, meta: { title: '消息' } },
      { path: 'apps/workflow', name: 'workflow', component: WorkflowView, meta: { title: '流程' } },
      { path: 'apps/reports', redirect: '/apps/dashboard?tab=reports' },
      { path: 'apps/sales', redirect: '/apps/dashboard?tab=sales' },
      { path: 'apps/dashboard', name: 'dashboard', component: DashboardView, meta: { title: '看板' } },
      { path: 'apps/people', name: 'people', component: PeopleView, meta: { title: '人事' } },
      { path: 'apps/finance', name: 'finance', component: FinanceView, meta: { title: '财务' } },
      { path: 'apps/inventory', name: 'inventory', component: InventoryView, meta: { title: '物料' } },
      { path: 'apps/datatable', name: 'datatable', component: DataTableView, meta: { title: '数据表' } },
      { path: 'apps/crm', name: 'crm', component: CrmView, meta: { title: 'CRM' } },
      { path: 'apps/kb', name: 'kb', component: KbView, meta: { title: '知识库' } },
      { path: 'apps/mail', name: 'mail', component: MailView, meta: { title: '邮件' } },
      { path: 'apps/meeting', name: 'meeting', component: MeetingView, meta: { title: '会议' } },
      { path: 'apps/ai', name: 'ai', component: AiWorkspaceView, meta: { title: '工作台' } },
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
    return session.isAuthenticated && !to.meta.allowAuthenticated ? '/' : true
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
  if (isMobileBrowser() && !to.path.startsWith('/m') && sessionStorage.getItem('ent.mobile.override') !== '1') {
    if (to.path === '/' || to.path === '/apps/ai') return '/m/workspace'
    if (to.path === '/inbox') return '/m/messages'
    if (to.path === '/apps/workflow') return '/m/approval'
    if (to.path.startsWith('/apps/')) return '/m/workspace'
  }
  const requiredPermission = PERMISSION_HINTS[String(to.name)]
  if (requiredPermission && !session.actor.is_system_admin) {
    const level = session.actor.permissions?.[requiredPermission]
    if (!level || level === 'none') return { path: '/inbox' }
  }
  return true
})
