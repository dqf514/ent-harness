import { reactive } from 'vue'

export const mobileBadges = reactive({ unread: 0, approvals: 0 })

export function refreshMobileBadges(): void {
  window.dispatchEvent(new CustomEvent('ent:mobile-badges-refresh'))
}

export function isMobileBrowser(): boolean {
  if (window.entDesktop) return false
  return window.matchMedia('(max-width: 767px)').matches
    || /Android|iPhone|iPod|Mobile/i.test(navigator.userAgent)
    || (window.matchMedia('(pointer: coarse)').matches && window.innerWidth <= 1023)
}
