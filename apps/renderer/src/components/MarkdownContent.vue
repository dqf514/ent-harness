<script setup lang="ts">
import { computed } from 'vue'
import { markdownToSafeHtml } from './researchReport'

const props = defineProps<{ content: string }>()
const html = computed(() => markdownToSafeHtml(props.content))
</script>

<template>
  <div class="markdown-content" v-html="html" />
</template>

<style scoped>
.markdown-content { color: var(--text-primary); font-size: 13px; line-height: 1.85; word-break: break-word; }
.markdown-content > :first-child { margin-top: 0; }
.markdown-content > :last-child { margin-bottom: 0; }
.markdown-content :deep(h1), .markdown-content :deep(h2), .markdown-content :deep(h3), .markdown-content :deep(h4) { margin: 22px 0 10px; color: var(--text-primary); font-weight: 650; line-height: 1.45; letter-spacing: -.015em; }
.markdown-content :deep(h1) { font-size: 22px; }
.markdown-content :deep(h2) { padding-bottom: 7px; border-bottom: 1px solid var(--border-subtle); font-size: 18px; }
.markdown-content :deep(h3) { font-size: 15px; }
.markdown-content :deep(h4) { font-size: 13px; }
.markdown-content :deep(p) { margin: 9px 0; }
.markdown-content :deep(strong) { color: var(--text-primary); font-weight: 650; }
.markdown-content :deep(ul), .markdown-content :deep(ol) { margin: 9px 0; padding-left: 23px; }
.markdown-content :deep(li) { margin: 4px 0; padding-left: 2px; }
.markdown-content :deep(a) { color: var(--accent); text-decoration: none; }
.markdown-content :deep(a:hover) { text-decoration: underline; }
.markdown-content :deep(code) { padding: 2px 5px; border-radius: 4px; background: var(--bg-subtle); color: var(--accent); font: 11px/1.5 var(--font-mono); }
.markdown-content :deep(pre) { max-width: 100%; margin: 12px 0; overflow-x: auto; padding: 13px 15px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-subtle); }
.markdown-content :deep(pre code) { padding: 0; background: transparent; color: var(--text-primary); line-height: 1.7; }
.markdown-content :deep(blockquote) { margin: 12px 0; padding: 7px 13px; border-left: 3px solid var(--accent); background: var(--accent-soft); color: var(--text-secondary); }
.markdown-content :deep(blockquote p) { margin: 0; }
.markdown-content :deep(table) { width: 100%; margin: 12px 0; border-collapse: collapse; font-size: 12px; }
.markdown-content :deep(th), .markdown-content :deep(td) { padding: 8px 10px; border: 1px solid var(--border); text-align: left; }
.markdown-content :deep(th) { background: var(--bg-subtle); font-weight: 600; }
.markdown-content :deep(hr) { margin: 20px 0; border: 0; border-top: 1px solid var(--border); }
</style>
