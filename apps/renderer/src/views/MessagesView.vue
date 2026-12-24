<script setup lang="ts">
import { onMounted, ref } from 'vue'

import ChatPanel from '../components/ChatPanel.vue'
import Icon from '../components/Icon.vue'
import InboxView from './InboxView.vue'

const tab = ref<'chat' | 'inbox'>('chat')
const newCount = ref(0)

onMounted(() => {
  // 消息应用打开即进入聊天，原待办聚合保留为独立页签
})
</script>

<template>
  <div class="messages-page">
    <div class="messages-tabs">
      <div class="tabs-title">
        <Icon name="inbox" :size="18" />
        <span>消息</span>
      </div>
      <div class="tab-group">
        <button class="tab" :class="{ active: tab === 'chat' }" @click="tab = 'chat'">
          <Icon name="users" :size="15" />
          聊天
        </button>
        <button class="tab" :class="{ active: tab === 'inbox' }" @click="tab = 'inbox'">
          <Icon name="clipboard-check" :size="15" />
          待办与通知
          <span v-if="newCount" class="tab-badge">{{ newCount }}</span>
        </button>
      </div>
      <span class="tabs-hint">单聊 / 群聊 · 实时消息 · 图片与文件 · 回复与 @提及</span>
    </div>

    <ChatPanel v-if="tab === 'chat'" />
    <div v-else class="inbox-tab">
      <InboxView />
    </div>
  </div>
</template>

<style scoped>
.messages-page {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 12px clamp(12px, 1.4vw, 24px) 16px;
  gap: 10px;
  overflow: hidden;
}

.messages-tabs {
  flex: none;
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 0 2px;
}

.tabs-title {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-primary);
  font-size: var(--text-lg);
  font-weight: 650;
}

.tab-group {
  display: flex;
  gap: 4px;
}

.tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 12px;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--text-secondary);
  font-size: var(--text-sm);
}

.tab:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.tab.active {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}

.tab-badge {
  min-width: 17px;
  height: 17px;
  padding: 0 4px;
  border-radius: var(--radius-full);
  background: var(--danger);
  color: #fff;
  font-size: 10px;
  text-align: center;
  line-height: 17px;
}

.tabs-hint {
  margin-left: auto;
  color: var(--text-tertiary);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.inbox-tab {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

@media (max-width: 1100px) {
  .tabs-hint {
    display: none;
  }
}
</style>
