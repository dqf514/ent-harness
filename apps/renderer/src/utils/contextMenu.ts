import { reactive } from 'vue'

export interface ContextMenuItem {
  id: string
  label: string
  icon?: string
  shortcut?: string
  danger?: boolean
  disabled?: boolean
  separator?: boolean
  children?: ContextMenuItem[]
  action?: () => void | Promise<void>
}

interface MenuState {
  visible: boolean
  x: number
  y: number
  maxHeight: number
  title: string
  items: ContextMenuItem[]
}

export const contextMenuState = reactive<MenuState>({ visible: false, x: 0, y: 0, maxHeight: 600, title: '', items: [] })

export function openContextMenu(event: MouseEvent, items: ContextMenuItem[], title = ''): void {
  event.preventDefault()
  event.stopPropagation()
  if (!items.length) return
  const width = 272
  const estimatedHeight = Math.min(window.innerHeight - 16, (title ? 34 : 10) + items.length * 34 + 12)
  contextMenuState.x = Math.max(8, Math.min(event.clientX, window.innerWidth - width - 8))
  contextMenuState.y = Math.max(8, Math.min(event.clientY, window.innerHeight - estimatedHeight - 8))
  contextMenuState.maxHeight = estimatedHeight
  contextMenuState.title = title
  contextMenuState.items = items
  contextMenuState.visible = true
}

export function closeContextMenu(): void {
  contextMenuState.visible = false
}

export async function copyText(value: string): Promise<void> {
  if (!value) return
  try {
    await navigator.clipboard.writeText(value)
  } catch {
    const textarea = document.createElement('textarea')
    textarea.value = value
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    document.body.appendChild(textarea)
    textarea.select()
    document.execCommand('copy')
    textarea.remove()
  }
}
