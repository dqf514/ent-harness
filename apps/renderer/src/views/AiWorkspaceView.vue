<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from '../components/Icon.vue'

interface ModelItem {
  id: string
  model_id: string
  display_name: string
  capability: string
  provider: string
  context_window: number
  is_default: boolean
  enabled: boolean
}

interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

const models = ref<ModelItem[]>([])
const modelId = ref('')
const messages = ref<ChatMessage[]>([])
const input = ref('')
const sending = ref(false)
const error = ref('')
const listRef = ref<HTMLElement | null>(null)

const chatModels = computed(() => models.value.filter((m) => m.capability === 'chat' && m.enabled))
const currentModel = computed(() => chatModels.value.find((m) => m.model_id === modelId.value))

async function loadModels(): Promise<void> {
  try {
    const res = await api<{ items: ModelItem[] }>('/ai/models')
    models.value = res.items
    const preferred = chatModels.value.find((m) => m.is_default) || chatModels.value[0]
    if (preferred) modelId.value = preferred.model_id
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载模型失败'
  }
}

async function scrollToBottom(): Promise<void> {
  await nextTick()
  if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
}

async function send(): Promise<void> {
  const text = input.value.trim()
  if (!text || sending.value) return
  if (!chatModels.value.length) {
    error.value = '尚未配置可用的对话模型，请管理员在「AI 管理」中注册供应商与模型'
    return
  }
  error.value = ''
  messages.value.push({ role: 'user', content: text })
  input.value = ''
  await scrollToBottom()
  sending.value = true
  try {
    const res = await api<{ choices?: { message?: { content?: string } }[] }>(
      '/ai/gateway/v1/chat/completions',
      {
        method: 'POST',
        body: JSON.stringify({
          model: modelId.value,
          messages: [
            { role: 'system', content: '你是企业智能助手，回答简洁、准确，必要时说明依据。' },
            ...messages.value.map((m) => ({ role: m.role, content: m.content })),
          ],
        }),
      },
    )
    const reply = res.choices?.[0]?.message?.content || '（模型返回为空）'
    messages.value.push({ role: 'assistant', content: reply })
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '调用失败，请稍后重试'
  } finally {
    sending.value = false
    await scrollToBottom()
  }
}

function clearChat(): void {
  messages.value = []
  error.value = ''
}

onMounted(loadModels)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">AI 工作台</h1>
        <p class="page-subtitle">所有模型调用都经过统一 AI 网关：权限、配额、用量计量都在网关侧完成</p>
      </div>
      <div class="head-actions">
        <select v-model="modelId" class="model-select">
          <option v-if="!chatModels.length" value="">未配置模型</option>
          <option v-for="m in chatModels" :key="m.id" :value="m.model_id">
            {{ m.display_name }} · {{ m.provider }}
          </option>
        </select>
        <button class="btn btn-sm" @click="clearChat">新会话</button>
      </div>
    </div>

    <div class="layout">
      <section class="card chat">
        <div ref="listRef" class="chat-body">
          <div v-if="!messages.length" class="welcome">
            <span class="welcome-mark"><Icon name="cpu" :size="22" /></span>
            <div class="welcome-title">开始一段对话</div>
            <div class="welcome-sub">选择一个模型，输入问题。后续 Agent 接入后，这里会支持工具调用与审批。</div>
            <div class="prompt-grid">
              <button class="prompt" @click="input = '总结一下本周的客户跟进重点'; send()">总结一下本周的客户跟进重点</button>
              <button class="prompt" @click="input = '帮我写一份差旅报销制度的常见问题'; send()">帮我写一份差旅报销制度的常见问题</button>
              <button class="prompt" @click="input = '列出销售周报的大纲'; send()">列出销售周报的大纲</button>
            </div>
          </div>
          <div v-for="(m, i) in messages" :key="i" class="msg" :class="m.role">
            <div class="msg-bubble">{{ m.content }}</div>
          </div>
          <div v-if="sending" class="msg assistant">
            <div class="msg-bubble typing"><span /><span /><span /></div>
          </div>
        </div>

        <div v-if="error" class="chat-error">{{ error }}</div>

        <div class="composer">
          <input
            v-model="input"
            class="composer-input"
            placeholder="输入消息，Enter 发送…"
            :disabled="sending"
            @keydown.enter.prevent="send"
          />
          <button class="btn btn-primary btn-sm send-btn" :disabled="!input.trim() || sending" @click="send">
            <Icon name="arrow-up" :size="15" />
            发送
          </button>
        </div>
      </section>

      <aside class="side">
        <div class="card side-card">
          <div class="card-head"><h2 class="card-title">当前模型</h2></div>
          <div class="card-body">
            <template v-if="currentModel">
              <div class="model-name">{{ currentModel.display_name }}</div>
              <div class="model-meta">{{ currentModel.model_id }} · {{ currentModel.provider }}</div>
              <div class="kv"><span>能力</span><span>{{ currentModel.capability }}</span></div>
              <div class="kv"><span>上下文</span><span class="num">{{ currentModel.context_window.toLocaleString() }} tokens</span></div>
              <div class="kv"><span>默认</span><span>{{ currentModel.is_default ? '是' : '否' }}</span></div>
            </template>
            <div v-else class="empty">未选择模型</div>
          </div>
        </div>
        <div class="card side-card">
          <div class="card-head"><h2 class="card-title">说明</h2></div>
          <div class="card-body note">
            <p>网关会在每次调用前检查角色模型权限与个人配额，并把 token 用量、成本、延迟写入计量表。</p>
            <p>dsh Agent 的模型出口同样指向此网关，因此 Agent 与工作台的消耗统一受控。</p>
          </div>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.head-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.model-select {
  height: var(--control-h);
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  font-size: var(--text-sm);
  color: var(--text-primary);
}

.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: var(--space-4);
  align-items: start;
}

.chat {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 210px);
  min-height: 460px;
}

.chat-body {
  flex: 1;
  overflow-y: auto;
  padding: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.welcome {
  margin: auto;
  text-align: center;
  max-width: 520px;
}

.welcome-mark {
  width: 44px;
  height: 44px;
  display: inline-grid;
  place-items: center;
  border-radius: var(--radius-lg);
  background: var(--accent-soft);
  color: var(--accent);
}

.welcome-title {
  margin-top: 12px;
  font-size: var(--text-lg);
  font-weight: 650;
}

.welcome-sub {
  margin-top: 6px;
  color: var(--text-secondary);
  font-size: var(--text-sm);
  line-height: 1.65;
}

.prompt-grid {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 20px;
}

.prompt {
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  text-align: left;
}

.prompt:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.msg {
  display: flex;
}

.msg.user {
  justify-content: flex-end;
}

.msg-bubble {
  max-width: 78%;
  padding: 10px 13px;
  border-radius: var(--radius-lg);
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  white-space: pre-wrap;
  line-height: 1.65;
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
  height: 34px;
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

.chat-error {
  margin: 0 var(--space-4) 8px;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: var(--text-sm);
}

.composer {
  display: flex;
  gap: 8px;
  padding: var(--space-3) var(--space-4);
  border-top: 1px solid var(--border-subtle);
}

.composer-input {
  flex: 1;
  height: var(--control-h);
  padding: 0 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-subtle);
  font-size: var(--text-base);
}

.composer-input:focus {
  outline: none;
  border-color: var(--accent);
  background: var(--bg-surface);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.send-btn {
  height: var(--control-h);
}

.side {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.model-name {
  font-size: var(--text-md);
  font-weight: 650;
}

.model-meta {
  margin-top: 2px;
  margin-bottom: 10px;
  color: var(--text-tertiary);
  font-size: var(--text-xs);
  font-family: var(--font-mono);
}

.kv {
  display: flex;
  justify-content: space-between;
  padding: 6px 0;
  border-bottom: 1px dashed var(--border-subtle);
  font-size: var(--text-sm);
}

.kv span:first-child {
  color: var(--text-tertiary);
}

.note p {
  margin: 0 0 10px;
  color: var(--text-secondary);
  line-height: 1.65;
  font-size: var(--text-sm);
}

.note p:last-child {
  margin-bottom: 0;
}

.empty {
  color: var(--text-tertiary);
  font-size: var(--text-sm);
  text-align: center;
  padding: 12px 0;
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

@media (max-width: 1100px) {
  .layout {
    grid-template-columns: 1fr;
  }
}
</style>
