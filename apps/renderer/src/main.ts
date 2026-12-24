import { createApp } from 'vue'
import { createPinia } from 'pinia'

import '@ent/design-system/tokens.css'
import '@ent/design-system/base.css'
import './styles/app.css'

import App from './App.vue'
import { router } from './router'

createApp(App).use(createPinia()).use(router).mount('#app')
