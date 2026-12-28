<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Icon from './Icon.vue'

const props = defineProps<{ file: { url: string; name: string; docId?: string } | null; allowDelete?: boolean }>()
const emit = defineEmits<{ close: []; delete: []; askAi: [docId: string] }>()
const isImageFile = computed(() => Boolean(props.file && /\.(png|jpe?g|webp|bmp|gif|tiff?)$/i.test(props.file.name)))
const loading = ref(false), error = ref(''), result = ref<any>(null), externalOpened = ref(false)
const desktopAvailable = Boolean(window.entDesktop?.openFile)

function prepareSafeHtml(content: string): string {
  const slideDeck = /class=["'][^"']*slide[\s"']/i.test(content) && /class=["'][^"']*(?:deck|hud)[\s"']/i.test(content)
  const additions = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:;"><style>script,iframe,object,embed{display:none!important}${slideDeck ? 'html,body{height:auto!important}body{overflow:auto!important}.stage{position:static!important;display:block!important}.deck{position:relative!important;width:100%!important;height:auto!important;overflow:visible!important;transform:none!important;box-shadow:none!important}.slide{position:relative!important;inset:auto!important;width:100%!important;height:auto!important;min-height:720px!important;opacity:1!important;visibility:visible!important;transform:none!important;transition:none!important;page-break-after:always;break-after:page}.hud,.hint{display:none!important}' : ''}</style>`
  if (/<head[^>]*>/i.test(content)) return content.replace(/<head[^>]*>/i, match => `${match}${additions}`)
  return `${additions}${content}`
}

async function openWeb(mode: 'preview' | 'external'): Promise<void> {
  if (!props.file) return
  if (mode === 'external') {
    window.open(props.file.url, '_blank', 'noopener')
    result.value = { kind: 'external', name: props.file.name }
    externalOpened.value = true
    return
  }
  const extension = props.file.name.split('.').pop()?.toLowerCase() || ''
  if (['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'svg'].includes(extension)) {
    result.value = { kind: 'image', url: props.file.url, name: props.file.name }
    return
  }
  if (extension === 'pdf') {
    result.value = { kind: 'pdf', url: props.file.url, name: props.file.name }
    return
  }
  if (!['txt', 'md', 'json', 'csv', 'log', 'html', 'htm', 'xml'].includes(extension)) {
    throw new Error('该格式暂不支持网页预览，可在新标签页打开，或使用 Windows 客户端调用系统关联程序。')
  }
  const response = await fetch(props.file.url, { credentials: 'include' })
  if (!response.ok) throw new Error(`文件读取失败（HTTP ${response.status}）`)
  const content = await response.text()
  result.value = { kind: ['html', 'htm'].includes(extension) ? 'html' : 'text', content }
}

async function open(mode: 'preview' | 'external' = 'preview'): Promise<void> {
  if (!props.file) return
  loading.value = true; error.value = ''; externalOpened.value = false
  try {
    if (desktopAvailable) result.value = await window.entDesktop!.openFile!({ ...props.file, mode })
    else await openWeb(mode)
    if (result.value?.kind === 'html') result.value = { ...result.value, content: prepareSafeHtml(String(result.value.content || '')) }
    externalOpened.value = result.value?.kind === 'external'
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : '文件打开失败'
  } finally { loading.value = false }
}
watch(() => props.file, (file) => { result.value = null; error.value = ''; if (file) void open() }, { immediate: true })
</script>

<template>
  <Teleport to="body">
    <div v-if="file" class="modal-backdrop file-backdrop" @mousedown.self="emit('close')">
      <section class="file-preview">
        <header><div class="file-title"><span><Icon name="file-text" :size="17" /></span><div><b>{{ file.name }}</b><small>{{ result?.kind === 'external' ? (desktopAvailable ? '系统关联程序' : '浏览器新标签页') : (desktopAvailable ? '客户端安全预览' : '网页安全预览') }}</small></div></div><div class="file-actions"><button v-if="file.docId && isImageFile" class="btn btn-sm btn-primary" data-testid="preview-ask-ai" @click="emit('askAi', file.docId)"><Icon name="sparkles" :size="14" />用 AI 分析</button><button class="btn btn-sm" @click="open('external')"><Icon name="arrow-up-right" :size="14" />{{ desktopAvailable ? '外部程序打开' : '新标签页打开' }}</button><button class="icon-btn" @click="emit('close')"><Icon name="x" :size="16" /></button></div></header>
        <div class="preview-body">
          <div v-if="loading" class="preview-state"><Icon name="loader" :size="25" class="spin" /><p>正在读取并检查文件…</p></div>
          <div v-else-if="error" class="preview-state error"><Icon name="x" :size="26" /><p>{{ error }}</p><button class="btn" @click="open('external')">{{ desktopAvailable ? '尝试外部程序打开' : '在新标签页打开' }}</button></div>
          <div v-else-if="externalOpened" class="preview-state success"><Icon name="check-circle" :size="32" /><h3>{{ desktopAvailable ? '已调用系统关联程序' : '已在新标签页打开' }}</h3><p>{{ result?.name }} {{ desktopAvailable ? '已交给系统默认应用打开。' : '已交给浏览器打开。' }}</p></div>
          <div v-else-if="result?.kind === 'html'" class="html-preview-shell"><div class="html-static-note"><Icon name="shield-check" :size="13" />静态安全预览 · 演示稿全部页面连续展开 · 不执行附件脚本</div><iframe class="html-preview" :srcdoc="result.content" sandbox="" title="HTML 成果安全预览" /></div>
          <pre v-else-if="result?.kind === 'text'" class="text-preview">{{ result.content }}</pre>
          <iframe v-else-if="result?.kind === 'pdf'" class="pdf-preview" :src="result.url" sandbox="allow-scripts allow-same-origin" title="PDF 预览" />
          <div v-else-if="result?.kind === 'image'" class="image-preview"><img :src="result.url" :alt="result.name" /></div>
        </div>
        <footer><button v-if="allowDelete" class="btn btn-danger preview-delete" @click="emit('delete')"><Icon name="trash" :size="13" />删除附件</button><span class="preview-trust"><Icon name="shield-check" :size="13" />文件来自当前企业服务器 · 临时受控预览 · 不执行附件中的程序</span></footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.file-backdrop { z-index: 360; }
.file-preview { width: min(1100px, 96vw); height: 90vh; display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.file-preview > header { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px; border-bottom: 1px solid var(--border); }
.file-title { display: flex; align-items: center; gap: 10px; min-width: 0; }
.file-title > span { width: 32px; height: 32px; display: grid; place-items: center; border-radius: 8px; background: var(--accent-soft); color: var(--accent); }
.file-title > div { display: flex; min-width: 0; flex-direction: column; gap: 3px; }
.file-title b { overflow: hidden; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.file-title small { color: var(--text-tertiary); font-size: 10px; }
.file-actions { display: flex; align-items: center; gap: 8px; }
.preview-body { flex: 1; min-height: 0; overflow: hidden; background: var(--bg-subtle); }
.preview-state { height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 30px; color: var(--text-tertiary); text-align: center; }
.preview-state.error { color: var(--danger); }
.preview-state.success { color: var(--success); }
.preview-state h3 { margin: 16px 0 6px; color: var(--text-primary); }
.preview-state p { max-width: 500px; line-height: 1.7; }
.text-preview { height: 100%; overflow: auto; margin: 0; padding: 24px; background: var(--bg-surface); color: var(--text-primary); font-family: var(--font-mono); font-size: 12px; line-height: 1.75; white-space: pre-wrap; word-break: break-word; }
.pdf-preview,.html-preview { width: 100%; height: 100%; border: 0; background: #fff; }
.html-preview-shell { display: flex; height: 100%; min-height: 0; flex-direction: column; }
.html-static-note { display: flex; align-items: center; justify-content: center; gap: 5px; padding: 6px 10px; border-bottom: 1px solid var(--border-subtle); background: var(--bg-surface); color: var(--text-tertiary); font-size: 10px; }
.html-preview-shell .html-preview { flex: 1; min-height: 0; }
.image-preview { height: 100%; display: grid; place-items: center; padding: 20px; overflow: auto; }
.image-preview img { max-width: 100%; max-height: 100%; object-fit: contain; border-radius: var(--radius-md); box-shadow: var(--shadow-md); }
.file-preview > footer { display: flex; align-items: center; justify-content: center; gap: 5px; padding: 9px; border-top: 1px solid var(--border); color: var(--text-tertiary); font-size: 10px; }
.preview-delete { margin-right: auto; border-color: var(--danger); background: var(--danger-soft); color: var(--danger); }
.preview-trust { display: flex; align-items: center; justify-content: center; gap: 5px; margin: auto; }
</style>
