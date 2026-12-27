<script setup lang="ts">
import { ref } from 'vue'
import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'

const opening = ref(false), opened = ref(false), error = ref('')
async function openMeeting(): Promise<void> {
  if (opening.value) return
  opening.value = true; error.value = ''
  try {
    const result = await api<{ ticket: string; entry_url: string }>('/meeting/sso/ticket')
    const target = `${result.entry_url}${result.entry_url.includes('?') ? '&' : '?'}ticket=${encodeURIComponent(result.ticket)}`
    window.open(target, '_blank', 'noopener')
    opened.value = true
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '会议系统连接失败，请稍后重试'
  } finally { opening.value = false }
}
</script>

<template>
  <div class="meeting-page">
    <section class="meeting-card">
      <span class="meeting-mark"><Icon name="video" :size="30" /></span>
      <span class="meeting-eyebrow">WORKSPACE · MEETING</span>
      <h1>进入会议系统</h1>
      <p>会议在独立窗口中打开，不占用当前工作区。WorkSpace 使用两分钟有效的一次性身份票据完成安全登录，不会在链接中传递长期访问令牌。</p>
      <a class="meeting-link" href="/apps/meeting" :aria-disabled="opening" @click.prevent="openMeeting"><Icon name="arrow-up-right" :size="17" />{{ opening ? '正在建立安全连接…' : '打开会议系统' }}</a>
      <button v-if="opened" class="retry-link" @click="openMeeting">没有打开？重新进入</button>
      <div v-if="error" class="meeting-error">{{ error }}</div>
      <div class="meeting-notes"><span><Icon name="shield-check" :size="14" />企业统一身份</span><span><Icon name="arrow-up-right" :size="14" />独立窗口</span><span><Icon name="settings" :size="14" />后续可配置专门会议系统</span></div>
    </section>
  </div>
</template>

<style scoped>
.meeting-page { flex: 1; min-height: 0; display: grid; place-items: center; overflow: auto; padding: 40px 24px; background: radial-gradient(circle at 50% 30%, var(--accent-soft), transparent 58%); }
.meeting-card { width: min(620px, 100%); padding: 46px 50px 32px; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); text-align: center; }
.meeting-mark { width: 64px; height: 64px; display: grid; place-items: center; margin: 0 auto 22px; border-radius: 19px; background: var(--accent-soft); color: var(--accent); }
.meeting-eyebrow { color: var(--accent); font-size: 9px; font-weight: 650; letter-spacing: .15em; }
.meeting-card h1 { margin: 13px 0 14px; font-size: 28px; letter-spacing: -.035em; }
.meeting-card > p { max-width: 480px; margin: 0 auto; color: var(--text-secondary); font-size: 13px; line-height: 1.9; }
.meeting-link { display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-width: 210px; height: 45px; margin-top: 28px; padding: 0 20px; border-radius: var(--radius-md); background: var(--accent); color: var(--accent-contrast); font-size: 13px; font-weight: 600; text-decoration: none; }
.meeting-link:hover { filter: brightness(1.05); transform: translateY(-1px); }
.meeting-link[aria-disabled="true"] { opacity: .65; }
.retry-link { display: block; margin: 13px auto 0; border: 0; background: transparent; color: var(--accent); font-size: 11px; }
.meeting-error { margin-top: 18px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); font-size: 12px; }
.meeting-notes { display: flex; justify-content: center; flex-wrap: wrap; gap: 20px; margin-top: 34px; padding-top: 20px; border-top: 1px solid var(--border-subtle); color: var(--text-tertiary); font-size: 10px; }
.meeting-notes span { display: flex; align-items: center; gap: 5px; }
</style>
