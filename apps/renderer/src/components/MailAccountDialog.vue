<script setup lang="ts">
import { ref, watch } from 'vue'
import { api, ApiError } from '../api/client'
import Icon from './Icon.vue'
import type { MailAccount } from '../mail/types'

const props = defineProps<{ account: MailAccount | null }>()
const emit = defineEmits<{ close: []; saved: [account: MailAccount] }>()
const form = ref({ name: '', email: '', protocol: 'imap', username: '', host: '', port: 993, use_ssl: true, smtp_host: '', smtp_port: 465, smtp_security: 'ssl', password: '', client_id: '', tenant: 'common', enabled: true })
const saving = ref(false), testing = ref(false), error = ref(''), notice = ref(''), accountId = ref('')
const device = ref<{ device_code: string; user_code: string; verification_uri: string; message: string } | null>(null)

watch(() => props.account, account => {
  accountId.value = account?.id || ''
  form.value = account ? { name: account.name, email: account.email, protocol: account.protocol, username: account.username, host: account.host, port: account.port, use_ssl: account.use_ssl, smtp_host: account.smtp_host, smtp_port: account.smtp_port, smtp_security: account.smtp_security, password: '', client_id: account.client_id, tenant: account.tenant, enabled: account.enabled } : { name: '', email: '', protocol: 'imap', username: '', host: '', port: 993, use_ssl: true, smtp_host: '', smtp_port: 465, smtp_security: 'ssl', password: '', client_id: '', tenant: 'common', enabled: true }
  device.value = null; error.value = ''; notice.value = ''
}, { immediate: true })

async function save(): Promise<MailAccount | null> {
  if (saving.value) return null
  saving.value = true; error.value = ''; notice.value = ''
  try {
    const result = await api<MailAccount>(accountId.value ? `/mail/accounts/${accountId.value}` : '/mail/accounts', { method: accountId.value ? 'PATCH' : 'POST', body: JSON.stringify(form.value) })
    accountId.value = result.id
    form.value.password = ''
    emit('saved', result)
    notice.value = '账号设置已保存'
    return result
  } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '保存失败'; return null } finally { saving.value = false }
}
async function test(): Promise<void> {
  const saved = await save()
  if (!saved) return
  testing.value = true
  try { const result = await api<{ message: string }>(`/mail/accounts/${accountId.value}/test`, { method: 'POST' }); notice.value = result.message } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '连接失败' } finally { testing.value = false }
}
async function startDevice(): Promise<void> {
  const saved = await save()
  if (!saved) return
  try { device.value = await api(`/mail/accounts/${accountId.value}/exchange/device-code`, { method: 'POST' }); window.open(device.value?.verification_uri, '_blank', 'noopener') } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '设备登录创建失败' }
}
async function completeDevice(): Promise<void> {
  if (!device.value) return
  try { const result = await api<{ status: string; message: string }>(`/mail/accounts/${accountId.value}/exchange/complete`, { method: 'POST', body: JSON.stringify({ device_code: device.value.device_code }) }); notice.value = result.message; if (result.status === 'connected') device.value = null } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '设备登录未完成' }
}
async function remove(): Promise<void> {
  if (!accountId.value || !window.confirm('确定删除该邮件账号及其本地邮件、文件夹和规则吗？远程邮箱中的邮件不会被删除。')) return
  try { await api(`/mail/accounts/${accountId.value}`, { method: 'DELETE' }); emit('close') } catch (exc) { error.value = exc instanceof ApiError ? exc.message : '删除失败' }
}
</script>

<template>
  <Teleport to="body"><div class="modal-backdrop" @mousedown.self="emit('close')"><section class="modal mail-account-modal"><div class="modal-head"><div><h2>{{ accountId ? '邮件账号设置' : '添加邮件账号' }}</h2><p>密码与 Exchange 刷新令牌仅加密保存，不会回显</p></div><button class="icon-btn" @click="emit('close')"><Icon name="x" :size="16" /></button></div><div class="modal-body account-form">
    <div v-if="error" class="form-error">{{ error }}</div><div v-if="notice" class="form-notice">{{ notice }}</div>
    <div class="two"><label>账号名称<input v-model="form.name" placeholder="例如：个人工作邮箱" /></label><label>邮箱地址<input v-model="form.email" type="email" placeholder="name@example.com" /></label></div>
    <label>接收协议<select v-model="form.protocol"><option value="imap">IMAP（推荐）</option><option value="pop3">POP3</option><option value="exchange">Exchange Online / Microsoft 365</option></select></label>
    <template v-if="form.protocol !== 'exchange'"><label>登录用户名<input v-model="form.username" :placeholder="form.email || '通常与邮箱地址相同'" /></label><div class="two"><label>接收服务器<input v-model="form.host" placeholder="imap.example.com" /></label><label>端口<input v-model.number="form.port" type="number" /></label></div><label class="check"><input v-model="form.use_ssl" type="checkbox" />使用 SSL/TLS 加密连接</label><div class="two"><label>SMTP 发信服务器<input v-model="form.smtp_host" placeholder="smtp.example.com" /></label><label>SMTP 端口<input v-model.number="form.smtp_port" type="number" /></label></div><label>SMTP 安全模式<select v-model="form.smtp_security"><option value="ssl">SSL</option><option value="starttls">STARTTLS</option><option value="none">不加密（仅限受控内网）</option></select></label><label>邮箱密码 / 应用专用密码<input v-model="form.password" type="password" :placeholder="accountId ? '留空保持原密码；输入新值则替换' : '建议使用应用专用密码，不使用主密码'" /></label></template>
    <template v-else><div class="exchange-note"><Icon name="shield-check" :size="16" /><span>使用 Microsoft 设备代码登录。需要在 Entra ID 注册“公共客户端”，允许设备代码流，并授予 Mail.Read、Mail.ReadWrite、Mail.Send 权限。</span></div><label>Application (client) ID<input v-model="form.client_id" placeholder="企业 Entra ID 公共客户端 ID" /></label><label>租户<input v-model="form.tenant" placeholder="common / organizations / 租户 ID" /></label><button class="btn" type="button" @click="startDevice"><Icon name="arrow-up-right" :size="14" />打开 Microsoft 设备登录</button><div v-if="device" class="device-code"><span>验证代码</span><b>{{ device.user_code }}</b><p>{{ device.message }}</p><button class="btn btn-primary btn-sm" @click="completeDevice">我已完成网页登录</button></div></template>
    <label class="check"><input v-model="form.enabled" type="checkbox" />启用该账号同步和发信</label>
  </div><div class="modal-foot record-actions"><button v-if="accountId" class="btn btn-danger danger-zone" @click="remove"><Icon name="trash" :size="13" />删除账号</button><button class="btn" @click="emit('close')">关闭</button><button class="btn" :disabled="saving || testing" @click="test">{{ testing ? '正在测试…' : '保存并测试连接' }}</button><button class="btn btn-primary" :disabled="saving" @click="save">保存账号</button></div></section></div></Teleport>
</template>

<style scoped>
.mail-account-modal { width: min(720px, 94vw); max-height: 90vh; display: flex; flex-direction: column; overflow: hidden; }
.mail-account-modal .modal-head p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 10px; }
.account-form { overflow-y: auto; display: flex; flex-direction: column; gap: 12px; }
.account-form label { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: 12px; }
.account-form input,.account-form select { min-height: 37px; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); color: var(--text-primary); }
.account-form .two { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.account-form .check { flex-direction: row; align-items: center; }
.record-actions { flex: none; position: sticky; bottom: 0; background: var(--bg-surface); }
.danger-zone { margin-right: auto; }
.btn-danger { border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.form-error { padding: 9px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 11px; }
.form-notice { padding: 9px; border-radius: var(--radius-md); background: var(--success-soft); color: var(--success); font-size: 11px; }
.exchange-note { display: flex; gap: 8px; padding: 11px; border-radius: var(--radius-md); background: var(--accent-soft); color: var(--accent); font-size: 11px; line-height: 1.7; }
.device-code { padding: 14px; border: 1px solid var(--border); border-radius: var(--radius-md); text-align: center; }
.device-code > span { color: var(--text-tertiary); font-size: 10px; }
.device-code b { display: block; margin: 7px; color: var(--accent); font: 24px var(--font-mono); letter-spacing: .12em; }
.device-code p { color: var(--text-secondary); font-size: 11px; line-height: 1.6; }
@media(max-width:650px) { .account-form .two { grid-template-columns: 1fr; } }
</style>
