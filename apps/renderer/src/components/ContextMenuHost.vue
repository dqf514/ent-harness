<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import Icon from './Icon.vue'
import { closeContextMenu, contextMenuState, copyText, openContextMenu, type ContextMenuItem } from '../utils/contextMenu'

const menuRef = ref<HTMLElement | null>(null), activeIndex = ref(-1), activeSubmenu = ref(''), aboutOpen = ref(false), appVersion = ref('')
const submenuStyle = ref<Record<string, string>>({})
let previousFocus: HTMLElement | null = null
const enabledIndexes = computed(() => contextMenuState.items.map((item, index) => !item.separator && !item.disabled ? index : -1).filter(index => index >= 0))
const submenuItems = computed(() => contextMenuState.items.find(item => item.id === activeSubmenu.value)?.children || [])

async function positionSubmenu(): Promise<void> {
  if (!activeSubmenu.value) return
  await nextTick()
  const anchors = menuRef.value?.querySelectorAll<HTMLElement>('[data-submenu-anchor]') || []
  const anchor = Array.from(anchors).find(item => item.dataset.submenuAnchor === activeSubmenu.value)
  if (!anchor) return
  const rect = anchor.getBoundingClientRect(), width = 260, height = Math.min(360, window.innerHeight - 16)
  const left = rect.right + width + 8 <= window.innerWidth ? rect.right + 4 : Math.max(8, rect.left - width - 4)
  const estimatedHeight = Math.min(height, submenuItems.value.length * 34 + 12)
  const top = Math.max(8, Math.min(rect.top - 5, window.innerHeight - estimatedHeight - 8))
  submenuStyle.value = { left: `${left}px`, top: `${top}px`, maxHeight: `${height}px` }
}

function focusActive(): void {
  const buttons = menuRef.value?.querySelectorAll<HTMLElement>('[role="menuitem"]')
  buttons?.[activeIndex.value]?.focus()
}
function move(delta: number): void {
  const indexes = enabledIndexes.value
  if (!indexes.length) return
  const current = indexes.indexOf(activeIndex.value)
  activeIndex.value = indexes[(current + delta + indexes.length) % indexes.length]
  activeSubmenu.value = ''
  focusActive()
}
async function select(item: ContextMenuItem): Promise<void> {
  if (item.disabled || item.separator || item.children?.length) return
  closeContextMenu()
  activeSubmenu.value = ''
  previousFocus?.focus()
  if (item.action) await item.action()
  previousFocus?.focus()
}
function onKeydown(event: KeyboardEvent): void {
  if (!contextMenuState.visible) return
  if (event.key === 'Escape') { event.preventDefault(); closeContextMenu(); previousFocus?.focus(); return }
  if (event.key === 'ArrowDown') { event.preventDefault(); move(1) }
  else if (event.key === 'ArrowUp') { event.preventDefault(); move(-1) }
  else if (event.key === 'Home') { event.preventDefault(); activeIndex.value = enabledIndexes.value[0]; focusActive() }
  else if (event.key === 'End') { event.preventDefault(); activeIndex.value = enabledIndexes.value.at(-1)!; focusActive() }
  else if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); const item = contextMenuState.items[activeIndex.value]; if (item) void select(item) }
  else if (event.key === 'ArrowRight') { const item = contextMenuState.items[activeIndex.value]; if (item?.children) activeSubmenu.value = item.id }
  else if (event.key === 'ArrowLeft') activeSubmenu.value = ''
}
function isTextInput(target: HTMLElement): boolean {
  return target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement || target.isContentEditable
}
function editingMenu(target: HTMLElement): ContextMenuItem[] {
  const input = target as HTMLInputElement | HTMLTextAreaElement
  const hasSelection = input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement ? input.selectionStart !== input.selectionEnd : Boolean(window.getSelection()?.toString())
  return [
    { id: 'undo', label: '撤销', icon: 'corner-down-left', shortcut: 'Ctrl+Z', action: () => { document.execCommand('undo') } },
    { id: 'cut', label: '剪切', icon: 'copy', shortcut: 'Ctrl+X', disabled: !hasSelection, action: () => { document.execCommand('cut') } },
    { id: 'copy', label: '复制', icon: 'copy', shortcut: 'Ctrl+C', disabled: !hasSelection, action: async () => {
      const text = input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement ? input.value.slice(input.selectionStart || 0, input.selectionEnd || 0) : window.getSelection()?.toString() || ''
      await copyText(text)
    } },
    { id: 'paste', label: '粘贴', icon: 'clipboard-check', shortcut: 'Ctrl+V', action: async () => {
      try {
        const text = await navigator.clipboard.readText()
        if (input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement) {
          const start = input.selectionStart || 0, end = input.selectionEnd || start
          input.value = `${input.value.slice(0, start)}${text}${input.value.slice(end)}`
          input.selectionStart = input.selectionEnd = start + text.length
          input.dispatchEvent(new Event('input', { bubbles: true }))
        } else document.execCommand('insertText', false, text)
      } catch { document.execCommand('paste') }
    } },
    { id: 'select-all', label: '全选', icon: 'copy', shortcut: 'Ctrl+A', action: () => {
      if (input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement) input.select()
      else document.execCommand('selectAll')
    } },
  ]
}
function defaultMenu(): ContextMenuItem[] {
  return [
    { id: 'copy', label: '复制所选内容', icon: 'copy', shortcut: 'Ctrl+C', disabled: !window.getSelection()?.toString(), action: () => copyText(window.getSelection()?.toString() || '') },
    { id: 'updates', label: '客户端在线更新', icon: 'package', action: () => { window.dispatchEvent(new CustomEvent('ent:open-updates')) } },
    { id: 'about', label: '关于 WorkSpace', icon: 'cpu', action: async () => {
      if (window.entDesktop?.updates) appVersion.value = (await window.entDesktop.updates.status()).version
      aboutOpen.value = true
    } },
  ]
}
function onContextMenu(event: MouseEvent): void {
  if (event.defaultPrevented) return
  const target = event.target as HTMLElement
  if (target.closest('[data-native-contextmenu]')) return
  if (window.entDesktop) openContextMenu(event, isTextInput(target) ? editingMenu(target) : defaultMenu())
}
function onGlobalKeydown(event: KeyboardEvent): void {
  if (event.key === 'F10' && event.shiftKey) {
    event.preventDefault()
    const target = document.activeElement as HTMLElement
    const rect = target.getBoundingClientRect()
    const menuEvent = new MouseEvent('contextmenu', { clientX: Math.min(rect.left + 24, window.innerWidth - 280), clientY: rect.bottom })
    if (window.entDesktop) openContextMenu(menuEvent, isTextInput(target) ? editingMenu(target) : defaultMenu())
  } else onKeydown(event)
}
function onPointerDown(event: MouseEvent): void {
  if (!menuRef.value?.contains(event.target as Node) && !(event.target as HTMLElement).closest('.context-submenu')) closeContextMenu()
}
watch(activeSubmenu, () => { void positionSubmenu() })
watch(() => contextMenuState.visible, async visible => {
  if (visible) {
    previousFocus = document.activeElement as HTMLElement
    await nextTick()
    activeIndex.value = enabledIndexes.value[0] ?? -1
    focusActive()
  } else activeSubmenu.value = ''
})
onMounted(() => {
  window.addEventListener('contextmenu', onContextMenu)
  window.addEventListener('keydown', onGlobalKeydown)
  window.addEventListener('mousedown', onPointerDown)
  window.addEventListener('blur', closeContextMenu)
})
onBeforeUnmount(() => {
  window.removeEventListener('contextmenu', onContextMenu)
  window.removeEventListener('keydown', onGlobalKeydown)
  window.removeEventListener('mousedown', onPointerDown)
  window.removeEventListener('blur', closeContextMenu)
})
</script>

<template>
  <Teleport to="body">
    <div v-if="contextMenuState.visible" ref="menuRef" class="context-menu" :style="{ left: `${contextMenuState.x}px`, top: `${contextMenuState.y}px`, maxHeight: `${contextMenuState.maxHeight}px` }" role="menu" tabindex="-1" @scroll="activeSubmenu = ''">
      <div v-if="contextMenuState.title" class="context-title">{{ contextMenuState.title }}</div>
      <template v-for="(item, index) in contextMenuState.items" :key="item.id">
        <div v-if="item.separator" class="context-separator" role="separator" />
        <div v-else class="context-item-wrap">
          <button class="context-item" :class="{ danger: item.danger, active: activeIndex === index || activeSubmenu === item.id }" role="menuitem" :disabled="item.disabled" :data-submenu-anchor="item.children?.length ? item.id : undefined" @mouseenter="activeIndex = index; activeSubmenu = item.children?.length ? item.id : ''" @click="select(item)">
            <Icon :name="item.icon || 'square'" :size="15" />
            <span class="context-label">{{ item.label }}</span>
            <span v-if="item.shortcut" class="context-shortcut">{{ item.shortcut }}</span>
            <span v-if="item.children?.length" class="context-arrow">›</span>
          </button>
        </div>
      </template>
    </div>
    <Teleport to="body">
      <div v-if="contextMenuState.visible && submenuItems.length" class="context-submenu" :style="submenuStyle" role="menu">
        <button v-for="child in submenuItems" :key="child.id" class="context-item" :class="{ danger: child.danger }" :disabled="child.disabled" role="menuitem" @click="select(child)"><Icon :name="child.icon || 'square'" :size="15" /><span class="context-label">{{ child.label }}</span><span v-if="child.shortcut" class="context-shortcut">{{ child.shortcut }}</span></button>
      </div>
    </Teleport>
    <div v-if="aboutOpen" class="modal-backdrop" @mousedown.self="aboutOpen = false"><section class="about-card"><button class="icon-btn about-close" @click="aboutOpen = false"><Icon name="x" :size="16" /></button><span class="about-mark">W</span><h2>WorkSpace</h2><p>AI 原生企业工作平台</p><div class="about-version">Windows 客户端 <b>{{ appVersion || '0.7.1' }}</b></div><div class="about-line">Electron · Vue 3 · FastAPI · 智能体</div><div class="about-line">私有化部署 · 企业数据自主掌控</div></section></div>
  </Teleport>
</template>

<style scoped>
.context-menu { position: fixed; z-index: 300; width: 272px; overflow: auto; padding: 5px; border: 1px solid var(--border-strong); border-radius: 10px; background: var(--bg-surface); box-shadow: 0 18px 48px rgb(5 12 28 / 24%), 0 2px 8px rgb(5 12 28 / 12%); user-select: none; }
.context-title { padding: 7px 9px; border-bottom: 1px solid var(--border-subtle); color: var(--text-tertiary); font-size: 10px; font-weight: 600; letter-spacing: .04em; }
.context-item-wrap { position: relative; }
.context-item { width: 100%; height: 32px; display: flex; align-items: center; gap: 9px; padding: 0 9px; border: 0; border-radius: 6px; background: transparent; color: var(--text-primary); text-align: left; font-size: 12px; }
.context-item:hover,.context-item.active,.context-item:focus { outline: 0; background: var(--accent-soft); color: var(--accent); }
.context-item:disabled { opacity: .38; cursor: default; }
.context-item.danger { color: var(--danger); }
.context-item.danger:hover { background: var(--danger-soft); }
.context-label { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.context-shortcut { color: var(--text-tertiary); font-size: 10px; }
.context-arrow { color: var(--text-tertiary); font-size: 17px; }
.context-separator { height: 1px; margin: 5px 7px; background: var(--border-subtle); }
.context-submenu { position: fixed; z-index: 301; width: 260px; overflow-y: auto; padding: 5px; border: 1px solid var(--border-strong); border-radius: 10px; background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.about-card { position: relative; width: 380px; padding: 36px; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); text-align: center; }
.about-close { position: absolute; top: 12px; right: 12px; }
.about-mark { width: 54px; height: 54px; display: grid; place-items: center; margin: 0 auto 16px; border-radius: 15px; background: var(--accent); color: var(--accent-contrast); font-size: 26px; font-weight: 700; }
.about-card h2 { margin: 0 0 5px; }
.about-card p { margin: 0 0 20px; color: var(--text-tertiary); font-size: 12px; }
.about-version { margin-bottom: 14px; color: var(--text-secondary); font-size: 12px; }
.about-line { padding: 8px 0; border-top: 1px solid var(--border-subtle); color: var(--text-tertiary); font-size: 10px; }
</style>
