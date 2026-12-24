<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { APP_PLACEHOLDER_CONTENT, findApp, PERMISSION_HINTS } from '../apps'
import Icon from '../components/Icon.vue'
import { useSessionStore } from '../stores/session'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()

const appId = computed(() => String(route.params.appId || ''))
const app = computed(() => findApp(appId.value))
const content = computed(() => APP_PLACEHOLDER_CONTENT[appId.value])
const permissionKey = computed(() => PERMISSION_HINTS[appId.value] || '')
const level = computed(() => {
  if (!session.actor) return 'none'
  if (session.actor.is_system_admin) return 'owner'
  return session.actor.permissions[permissionKey.value] || 'none'
})
const hasAccess = computed(() => level.value !== 'none')
</script>

<template>
  <div class="page">
    <button class="btn btn-ghost back" @click="router.push('/')">
      <Icon name="arrow-left" :size="15" />
      返回工作台
    </button>

    <div v-if="app && content" class="hero card">
      <div class="hero-icon">
        <Icon :name="app.icon" :size="22" />
      </div>
      <div class="hero-main">
        <div class="hero-title">
          {{ content.title }}
          <span class="chip chip-neutral">阶段迁入中</span>
        </div>
        <p class="hero-summary">{{ content.summary }}</p>
        <div class="hero-perm">
          <span v-if="hasAccess" class="chip chip-success">
            <Icon name="check" :size="12" /> 当前角色可用（{{ permissionKey }} · {{ level }})
          </span>
          <span v-else class="chip chip-warning">
            <Icon name="lock" :size="12" /> 当前角色无 {{ permissionKey || '相应' }} 权限
          </span>
        </div>
      </div>
    </div>

    <div v-if="content" class="planned">
      <h2 class="planned-title">规划中的能力</h2>
      <div class="planned-grid">
        <div v-for="item in content.planned" :key="item" class="card planned-item">
          <span class="planned-mark"><Icon name="wrench" :size="15" /></span>
          <span>{{ item }}</span>
        </div>
      </div>
      <p class="planned-note">
        该模块将在后续阶段自既有系统迁入，并自动获得统一的权限矩阵、Agent 工具与 AI 网关计量能力。
      </p>
    </div>

    <div v-else class="empty card">
      <div class="empty-title">未找到应用「{{ appId }}」</div>
    </div>
  </div>
</template>

<style scoped>
.back {
  margin-bottom: var(--space-4);
  margin-left: -8px;
}

.hero {
  display: flex;
  align-items: flex-start;
  gap: var(--space-4);
  padding: var(--space-6);
  background:
    radial-gradient(520px 220px at 100% 0%, var(--accent-soft), transparent 70%),
    var(--bg-surface);
}

.hero-icon {
  width: 48px;
  height: 48px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: var(--radius-lg);
  background: var(--accent-soft);
  color: var(--accent);
}

.hero-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: var(--text-xl);
  font-weight: 650;
  letter-spacing: -0.01em;
}

.hero-summary {
  margin: 8px 0 14px;
  color: var(--text-secondary);
  max-width: 640px;
  line-height: 1.65;
}

.planned {
  margin-top: var(--space-6);
}

.planned-title {
  margin: 0 0 var(--space-3);
  font-size: var(--text-md);
  font-weight: 600;
  color: var(--text-secondary);
}

.planned-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-3);
}

.planned-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  font-weight: 500;
}

.planned-mark {
  width: 28px;
  height: 28px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: var(--radius-sm);
  background: var(--bg-muted);
  color: var(--text-secondary);
}

.planned-note {
  margin-top: var(--space-4);
  font-size: var(--text-sm);
  color: var(--text-tertiary);
}

.empty {
  padding: 64px;
  text-align: center;
  color: var(--text-secondary);
}

@media (max-width: 1100px) {
  .planned-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
