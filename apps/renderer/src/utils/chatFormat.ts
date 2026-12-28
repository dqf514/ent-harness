import { getTimeZone, parseServerDate } from './datetime'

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

function dateKey(value: string | Date): string {
  const date = value instanceof Date ? value : new Date(/^\d{4}-\d{2}-\d{2}T/.test(value) && !/(Z|[+-]\d{2}:?\d{2})$/.test(value) ? `${value}Z` : value)
  return new Intl.DateTimeFormat('en-CA', { timeZone: getTimeZone(), year: 'numeric', month: '2-digit', day: '2-digit' }).format(date)
}

export function formatTime(iso: string | null): string {
  if (!iso) return ''
  const normalized = !/(Z|[+-]\d{2}:?\d{2})$/.test(iso) ? `${iso}Z` : iso
  return new Intl.DateTimeFormat('zh-CN', { timeZone: getTimeZone(), hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(normalized))
}

export function formatListTime(iso: string | null): string {
  if (!iso) return ''
  const date = parseServerDate(iso)
  const diff = Date.now() - date.getTime()
  if (diff >= 0 && diff < 60_000) return '刚刚'
  const key = dateKey(date)
  const now = new Date()
  if (key === dateKey(now)) return formatTime(iso)
  if (key === dateKey(new Date(now.getTime() - 86400000))) return '昨天'
  const dayStart = (value: string) => Date.parse(`${value}T00:00:00Z`)
  const dayDiff = Math.round((dayStart(dateKey(now)) - dayStart(key)) / 86_400_000)
  if (dayDiff >= 2 && dayDiff < 7) {
    return new Intl.DateTimeFormat('zh-CN', { timeZone: getTimeZone(), weekday: 'long' }).format(date)
  }
  if (key.slice(0, 4) === dateKey(now).slice(0, 4)) {
    return new Intl.DateTimeFormat('zh-CN', { timeZone: getTimeZone(), month: 'numeric', day: 'numeric' }).format(date)
  }
  return new Intl.DateTimeFormat('zh-CN', { timeZone: getTimeZone(), year: 'numeric', month: 'numeric', day: 'numeric' }).format(date)
}

export function dateSeparator(iso: string | null): string {
  if (!iso) return ''
  const key = dateKey(iso)
  const now = new Date()
  if (key === dateKey(now)) return '今天'
  if (key === dateKey(new Date(now.getTime() - 86400000))) return '昨天'
  return new Intl.DateTimeFormat('zh-CN', { timeZone: getTimeZone(), month: 'long', day: 'numeric', year: 'numeric' }).format(new Date(parseServerDate(iso)))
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
  return dateKey(a) === dateKey(b)
}
