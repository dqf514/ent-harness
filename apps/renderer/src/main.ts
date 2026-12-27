import { createApp } from 'vue'
import { createPinia } from 'pinia'

import '@ent/design-system/tokens.css'
import '@ent/design-system/base.css'
import './styles/app.css'

import App from './App.vue'
import { router } from './router'
import { openContextMenu, type ContextMenuItem } from './utils/contextMenu'

const app = createApp(App).use(createPinia()).use(router)
app.directive('contextmenu', {
  mounted(el, binding) {
    el.addEventListener('contextmenu', (event: MouseEvent) => {
      const value = typeof binding.value === 'function' ? binding.value(event) : binding.value
      if (value) openContextMenu(event, value as ContextMenuItem[])
    })
  },
})
app.mount('#app')

window.entDesktop?.onDeepLink?.(({ ticket, api }) => {
  void router.push({ path: '/connect', query: { ticket, api } })
})
