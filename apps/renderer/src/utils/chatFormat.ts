/** 聊天文本格式化：Markdown-lite（代码块、行内代码、加粗、链接）+ @提及高亮 + 换行。 */

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

export function renderChatHtml(content: string, mentionNames: string[] = []): string {
  if (!content) return ''
  let text = escapeHtml(content)
  const stash: string[] = []
  const keep = (html: string): string => {
    stash.push(html)
    return `\u0000${stash.length - 1}\u0000`
  }

  // 代码块 ```
  text = text.replace(/```([\s\S]*?)```/g, (_m, code: string) => {
    return keep(`<pre class="md-code"><code>${code.replace(/^\n+|\n+$/g, '')}</code></pre>`)
  })
  // 行内代码
  text = text.replace(/`([^`\n]+)`/g, (_m, code: string) => keep(`<code class="md-inline">${code}</code>`))
  // 加粗
  text = text.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
  // 链接（已转义的 & = &amp;）
  text = text.replace(/(https?:\/\/[^\s<]+)/g, (url: string) => {
    return `<a class="md-link" href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`
  })
  // @提及高亮
  for (const name of mentionNames) {
    if (!name) continue
    const escaped = escapeHtml(name)
    const pattern = new RegExp(`@${escaped.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`, 'g')
    text = text.replace(pattern, `<span class="md-mention">@${escaped}</span>`)
  }
  text = text.replace(/@(all|所有人)\b/g, '<span class="md-mention">@$1</span>')
  // 换行
  text = text.replace(/\n/g, '<br/>')
  // 还原占位
  text = text.replace(/\u0000(\d+)\u0000/g, (_m, idx: string) => stash[Number(idx)] ?? '')
  return text
}

export function formatTime(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  return `${hh}:${mm}`
}

export function formatListTime(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const now = new Date()
  const sameDay = d.toDateString() === now.toDateString()
  if (sameDay) return formatTime(iso)
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (d.toDateString() === yesterday.toDateString()) return '昨天'
  if (d.getFullYear() === now.getFullYear()) return `${d.getMonth() + 1}/${d.getDate()}`
  return `${d.getFullYear()}/${d.getMonth() + 1}/${d.getDate()}`
}

export function dateSeparator(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const now = new Date()
  if (d.toDateString() === now.toDateString()) return '今天'
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (d.toDateString() === yesterday.toDateString()) return '昨天'
  if (d.getFullYear() === now.getFullYear()) return `${d.getMonth() + 1}月${d.getDate()}日`
  return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日`
}

export function formatBytes(size: number): string {
  if (!size) return '0 B'
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

export function sameDay(a: string | null, b: string | null): boolean {
  if (!a && !b) return true
  if (!a || !b) return false
  return new Date(a).toDateString() === new Date(b).toDateString()
}
