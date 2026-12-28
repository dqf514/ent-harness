import { createApp } from 'vue'
import { createPinia } from 'pinia'

import '@ent/design-system/tokens.css'
import '@ent/design-system/base.css'
import './styles/app.css'

import App from './App.vue'
import { router } from './router'
import { openContextMenu, type ContextMenuItem } from './utils/contextMenu'

const app = createApp(App).use(createPinia()).use(router)
interface MenuBindingRecord { value: unknown; handler: (event: Event) => void }
const menuBindings = new WeakMap<HTMLElement, MenuBindingRecord>()
app.directive('contextmenu', {
  mounted(el: HTMLElement, binding) {
    const handler = (event: Event) => {
      const record = menuBindings.get(el)
      const source = record?.value
      const value = typeof source === 'function' ? (source as (event: Event) => unknown)(event) : source
      if (value) openContextMenu(event as MouseEvent, value as ContextMenuItem[])
    }
    menuBindings.set(el, { value: binding.value, handler })
    el.addEventListener('contextmenu', handler)
  },
  updated(el: HTMLElement, binding) {
    const record = menuBindings.get(el)
    if (record) record.value = binding.value
  },
  unmounted(el: HTMLElement) {
    const record = menuBindings.get(el)
    if (record) el.removeEventListener('contextmenu', record.handler)
    menuBindings.delete(el)
  },
})
app.mount('#app')

window.entDesktop?.onDeepLink?.(({ ticket, api }) => {
  void router.push({ path: '/connect', query: { ticket, api } })
})
