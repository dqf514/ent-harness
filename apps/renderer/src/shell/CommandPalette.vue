<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { APPS } from '../apps'
import Icon from '../components/Icon.vue'
import { useSessionStore } from '../stores/session'

const emit = defineEmits<{ (e: 'close'): void }>()

interface Item {
  id: string
  label: string
  hint: string
  run: () => void
}

const router = useRouter()
const session = useSessionStore()
const query = ref('')
const activeIndex = ref(0)
const inputRef = ref<HTMLInputElement | null>(null)

const items = computed<Item[]>(() => {
  const list: Item[] = APPS.map((app) => ({
    id: `app:${app.id}`,
    label: app.name,
    hint: '打开应用',
    run: () => {
      router.push(app.to)
      emit('close')
    },
  }))
  list.push({
    id: 'action:logout',
    label: '退出登录',
    hint: '账号',
    run: () => {
      session.logout()
      router.push('/login')
      emit('close')
    },
  })
  const q = query.value.trim().toLowerCase()
  if (!q) return list
  return list.filter((item) => item.label.toLowerCase().includes(q) || item.hint.toLowerCase().includes(q))
})

function move(delta: number): void {
  if (!items.value.length) return
  activeIndex.value = (activeIndex.value + delta + items.value.length) % items.value.length
}

function runActive(): void {
  const item = items.value[activeIndex.value]
  if (item) item.run()
}

onMounted(() => inputRef.value?.focus())
</script>

<template>
  <Teleport to="body">
    <div class="overlay" @mousedown.self="emit('close')">
      <div class="palette" role="dialog" aria-label="命令面板">
        <div class="palette-search">
          <Icon name="search" :size="17" :stroke-width="1.8" class="palette-icon" />
          <input
            ref="inputRef"
            v-model="query"
            class="palette-input"
            placeholder="输入应用名或命令…"
            @keydown.down.prevent="move(1)"
            @keydown.up.prevent="move(-1)"
            @keydown.enter.prevent="runActive"
            @keydown.esc.prevent="emit('close')"
            @input="activeIndex = 0"
          />
          <kbd class="kbd">Esc</kbd>
        </div>
        <div class="palette-list">
          <button
            v-for="(item, index) in items"
            :key="item.id"
            class="palette-item"
            :class="{ active: index === activeIndex }"
            @mouseenter="activeIndex = index"
            @click="item.run()"
          >
            <span class="palette-label">{{ item.label }}</span>
            <span class="palette-hint">{{ item.hint }}</span>
            <Icon v-if="index === activeIndex" name="corner-down-left" :size="14" class="palette-enter" />
          </button>
          <div v-if="!items.length" class="palette-empty">没有匹配的命令</div>
        </div>
        <div class="palette-foot">
          <span><kbd class="kbd">↑</kbd> <kbd class="kbd">↓</kbd> 选择</span>
          <span><kbd class="kbd">Enter</kbd> 执行</span>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.overlay {
  position: fixed;
  inset: 0;
  z-index: 100;
  background: var(--bg-overlay);
  display: flex;
  justify-content: center;
  padding-top: 12vh;
  animation: fade-in var(--dur-fast) var(--ease-standard);
}

.palette {
  width: min(620px, calc(100vw - 48px));
  height: fit-content;
  max-height: 60vh;
  display: flex;
  flex-direction: column;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
  overflow: hidden;
  animation: pop-in var(--dur-base) var(--ease-standard);
}

.palette-search {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 14px;
  height: 48px;
  border-bottom: 1px solid var(--border-subtle);
}

.palette-icon {
  color: var(--text-tertiary);
  flex: none;
}

.palette-input {
  flex: 1;
  height: 100%;
  border: none;
  outline: none;
  background: transparent;
  font-size: var(--text-md);
}

.palette-list {
  overflow-y: auto;
  padding: 6px;
}

.palette-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  text-align: left;
  font-size: var(--text-base);
}

.palette-item.active {
  background: var(--accent-soft);
  color: var(--accent);
}

.palette-label {
  flex: 1;
  font-weight: 500;
}

.palette-hint {
  font-size: var(--text-sm);
  color: var(--text-tertiary);
}

.palette-enter {
  color: var(--accent);
}

.palette-empty {
  padding: 24px;
  text-align: center;
  color: var(--text-tertiary);
}

.palette-foot {
  display: flex;
  gap: 16px;
  padding: 9px 14px;
  border-top: 1px solid var(--border-subtle);
  background: var(--bg-subtle);
  color: var(--text-tertiary);
  font-size: var(--text-xs);
}

.kbd {
  font-family: var(--font-mono);
  font-size: 10px;
  padding: 1px 5px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--border);
  background: var(--bg-surface);
}

@keyframes fade-in {
  from {
    opacity: 0;
  }
}

@keyframes pop-in {
  from {
    opacity: 0;
    transform: translateY(-6px) scale(0.985);
  }
}
</style>
