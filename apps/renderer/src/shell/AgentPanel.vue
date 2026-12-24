<script setup lang="ts">
import { nextTick, ref } from 'vue'

import { API_BASE, getToken } from '../api/client'
import Icon from '../components/Icon.vue'

defineEmits<{ (e: 'close'): void }>()

interface Message {
  role: 'user' | 'assistant'
  text: string
}

const messages = ref<Message[]>([
  {
    role: 'assistant',
    text: '你好，我是你的 AI 助手。可以查询待办与流程进度、检索知识库、查看客户与单据；写操作会先生成审批单，由你确认。',
  },
])

const suggestions = ['汇总今天的待办', '查一下客户「远山科技」的回款', '帮我起草一份采购申请']
const input = ref('')
const thinking = ref(false)
const sessionId = ref<string | null>(null)
const listRef = ref<HTMLElement | null>(null)

async function scrollToBottom(): Promise<void> {
  await nextTick()
  if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
}

async function chatWithAgent(content: string, reply: Message): Promise<boolean> {
  const token = getToken()
  if (!token) return false
  const response = await fetch(`${API_BASE}/agent/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({ message: content, session_id: sessionId.value }),
  })
  if (response.status === 503) return false // dsh 未启用 → 回退演示回复
  if (!response.ok || !response.body) {
    const data = await response.json().catch(() => ({}))
    reply.text = data.message || `请求失败（${response.status}）`
    return true
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let accumulated = ''
  reply.text = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const frames = buffer.split('\n\n')
    buffer = frames.pop() ?? ''
    for (const frame of frames) {
      const line = frame
        .split('\n')
        .find((l) => l.startsWith('data: '))
      if (!line) continue
      try {
        const item = JSON.parse(line.slice(6))
        if (item.kind === 'session' && item.session_id) sessionId.value = item.session_id
        else if (item.kind === 'event') {
          const update = item.event || {}
          if (update.session_update === 'agent_message_chunk') {
            const text = update.content?.text
            if (text) {
              accumulated += text
              reply.text = accumulated
              void scrollToBottom()
            }
          }
        } else if (item.kind === 'done') {
          reply.text = item.final_response || accumulated || '（无回复）'
        } else if (item.kind === 'error') {
          reply.text = `AI 助手出错：${item.detail}`
        }
      } catch {
        /* 忽略无法解析的帧 */
      }
    }
  }
  if (!reply.text) reply.text = '（AI 助手无回复）'
  return true
}

function send(text?: string): void {
  const content = (text ?? input.value).trim()
  if (!content || thinking.value) return
  messages.value.push({ role: 'user', text: content })
  const reply: Message = { role: 'assistant', text: '' }
  messages.value.push(reply)
  input.value = ''
  thinking.value = true
  void scrollToBottom()
  void chatWithAgent(content, reply)
    .catch((exc) => {
      reply.text = `AI 助手出错：${exc instanceof Error ? exc.message : String(exc)}`
    })
    .then((handled) => {
      if (!handled) {
        reply.text = '（演示）已收到：「' + content + '」。dsh 运行时将在配置后接入，届时这里会展示真实的工具调用与结果。'
      }
    })
    .finally(() => {
      thinking.value = false
      void scrollToBottom()
    })
}
</script>

<template>
  <aside class="agent">
    <div class="agent-head">
      <div class="agent-title">
        <span class="agent-mark"><Icon name="sparkles" :size="14" :stroke-width="2" /></span>
        <span>AI 助手</span>
      </div>
      <button class="agent-close" title="收起" @click="$emit('close')">
        <Icon name="x" :size="16" />
      </button>
    </div>

    <div class="agent-context">
      <span class="chip chip-accent">当前上下文 · 工作台</span>
      <span class="agent-context-hint">即将自动带入当前客户 / 单据</span>
    </div>

    <div ref="listRef" class="agent-messages">
      <div v-for="(message, index) in messages" v-show="message.text" :key="index" class="msg" :class="message.role">
        <div class="msg-bubble">{{ message.text }}</div>
      </div>
      <div v-if="thinking" class="msg assistant">
        <div class="msg-bubble typing"><span /><span /><span /></div>
      </div>

      <div v-if="messages.length === 1" class="suggestions">
        <button v-for="item in suggestions" :key="item" class="suggestion" @click="send(item)">
          {{ item }}
        </button>
      </div>
    </div>

    <div class="agent-composer">
      <input
        v-model="input"
        class="agent-input"
        placeholder="问问 AI，或让它帮你处理…"
        @keydown.enter.prevent="send()"
      />
      <button class="agent-send" :disabled="!input.trim() || thinking" title="发送" @click="send()">
        <Icon name="arrow-up" :size="16" :stroke-width="2.2" />
      </button>
    </div>
    <div class="agent-foot">写操作将生成审批单 · 每次调用计入个人额度</div>
  </aside>
</template>

<style scoped>
.agent {
  width: var(--agent-w);
  flex: none;
  display: flex;
  flex-direction: column;
  background: var(--bg-surface);
  border-left: 1px solid var(--border);
  min-height: 0;
}

.agent-head {
  height: var(--topbar-h);
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 var(--space-3) 0 var(--space-4);
  border-bottom: 1px solid var(--border-subtle);
}

.agent-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-md);
  font-weight: 600;
}

.agent-mark {
  width: 24px;
  height: 24px;
  display: grid;
  place-items: center;
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent);
}

.agent-close {
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-tertiary);
}

.agent-close:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.agent-context {
  flex: none;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px var(--space-4);
  border-bottom: 1px solid var(--border-subtle);
}

.agent-context-hint {
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.agent-messages {
  flex: 1;
  overflow-y: auto;
  padding: var(--space-4);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.msg {
  display: flex;
}

.msg.user {
  justify-content: flex-end;
}

.msg-bubble {
  max-width: 88%;
  padding: 9px 12px;
  border-radius: var(--radius-lg);
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  font-size: var(--text-base);
  line-height: var(--leading-relaxed);
  white-space: pre-wrap;
}

.msg.user .msg-bubble {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-contrast);
}

.typing {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  height: 32px;
}

.typing span {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--text-tertiary);
  animation: blink 1.2s infinite ease-in-out;
}

.typing span:nth-child(2) {
  animation-delay: 0.15s;
}

.typing span:nth-child(3) {
  animation-delay: 0.3s;
}

.suggestions {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 4px;
}

.suggestion {
  text-align: left;
  padding: 9px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  transition: border-color var(--dur-fast) var(--ease-standard), color var(--dur-fast) var(--ease-standard);
}

.suggestion:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.agent-composer {
  flex: none;
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 var(--space-3);
  padding: 6px 6px 6px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-subtle);
}

.agent-composer:focus-within {
  border-color: var(--accent);
  background: var(--bg-surface);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.agent-input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  font-size: var(--text-base);
}

.agent-send {
  width: 30px;
  height: 30px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent);
  color: var(--accent-contrast);
}

.agent-send:disabled {
  background: var(--bg-muted);
  color: var(--text-disabled);
  cursor: not-allowed;
}

.agent-foot {
  flex: none;
  padding: 8px var(--space-4) 12px;
  font-size: var(--text-xs);
  color: var(--text-tertiary);
  text-align: center;
}

@keyframes blink {
  0%,
  80%,
  100% {
    opacity: 0.3;
  }
  40% {
    opacity: 1;
  }
}
</style>
