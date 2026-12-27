import { formatDateTime } from '../utils/datetime'

function escapeHtml(value: string): string {
  return value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;')
}

function inline(text: string): string {
  let value = escapeHtml(text)
  value = value.replace(/`([^`]+)`/g, '<code>$1</code>')
  value = value.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  value = value.replace(/__([^_]+)__/g, '<strong>$1</strong>')
  value = value.replace(/~~([^~]+)~~/g, '<del>$1</del>')
  value = value.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>')
  value = value.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
  return value
}

export function markdownToSafeHtml(markdown: string): string {
  const lines = markdown.replaceAll('\r\n', '\n').split('\n')
  const output: string[] = []
  let list: 'ul' | 'ol' | null = null
  const closeList = () => { if (list) { output.push(`</${list}>`); list = null } }
  const cells = (line: string) => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(cell => cell.trim())
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]
    const trimmed = line.trim()
    if (/^```/.test(trimmed)) {
      closeList()
      const code: string[] = []
      index += 1
      while (index < lines.length && !lines[index].trim().startsWith('```')) { code.push(lines[index]); index += 1 }
      output.push(`<pre><code>${escapeHtml(code.join('\n'))}</code></pre>`)
      continue
    }
    if (!trimmed) { closeList(); continue }
    const heading = /^(#{1,4})\s+(.+)$/.exec(trimmed)
    if (heading) { closeList(); const level = heading[1].length; output.push(`<h${level}>${inline(heading[2])}</h${level}>`); continue }
    if (index + 1 < lines.length && trimmed.includes('|') && /^\|?\s*:?-{3,}/.test(lines[index + 1].trim())) {
      closeList()
      const headers = cells(trimmed)
      const rows: string[][] = []
      index += 2
      while (index < lines.length && lines[index].trim().includes('|')) { rows.push(cells(lines[index])); index += 1 }
      index -= 1
      output.push(`<table><thead><tr>${headers.map(cell => `<th>${inline(cell)}</th>`).join('')}</tr></thead><tbody>${rows.map(row => `<tr>${headers.map((_, cellIndex) => `<td>${inline(row[cellIndex] || '')}</td>`).join('')}</tr>`).join('')}</tbody></table>`)
      continue
    }
    const unordered = /^[-*]\s+(.+)$/.exec(trimmed)
    const ordered = /^\d+[.)]\s+(.+)$/.exec(trimmed)
    if (unordered || ordered) {
      const nextList = unordered ? 'ul' : 'ol'
      if (list !== nextList) { closeList(); output.push(`<${nextList}>`); list = nextList }
      output.push(`<li>${inline((unordered || ordered)![1])}</li>`)
      continue
    }
    const quote = /^>\s?(.*)$/.exec(trimmed)
    if (quote) { closeList(); output.push(`<blockquote><p>${inline(quote[1])}</p></blockquote>`); continue }
    if (/^---+$/.test(trimmed)) { closeList(); output.push('<hr>'); continue }
    closeList()
    output.push(`<p>${inline(trimmed)}</p>`)
  }
  closeList()
  return output.join('\n')
}

export function buildResearchReport(topic: string, markdown: string): string {
  const title = escapeHtml(topic || '企业研究报告')
  const body = markdownToSafeHtml(markdown)
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${title}</title><style>
  :root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#f3f5f9;color:#202b3f;font-family:Inter,"PingFang SC","Microsoft YaHei",system-ui,sans-serif;line-height:1.85}main{max-width:900px;margin:40px auto;padding:0 24px}.report{padding:52px 58px;border:1px solid #e0e5ee;border-radius:18px;background:#fff;box-shadow:0 18px 50px rgba(25,40,70,.06)}.brand{display:flex;align-items:center;gap:10px;margin-bottom:40px;color:#4565cf;font-size:12px;font-weight:700;letter-spacing:.12em}.mark{width:28px;height:28px;display:grid;place-items:center;border-radius:8px;background:#4265d8;color:#fff;font-size:15px}.eyebrow{margin-bottom:10px;color:#8792a7;font-size:10px;letter-spacing:.16em}h1{margin:0 0 20px;font-size:32px;line-height:1.3;letter-spacing:-.035em}h2{margin:34px 0 12px;padding-bottom:8px;border-bottom:1px solid #e6eaf1;font-size:20px}h3{margin:26px 0 10px;font-size:16px}p,li{font-size:14px}li{margin:6px 0}strong{color:#3458bd}code{padding:2px 5px;border-radius:4px;background:#eef2fa;color:#4b5e8c;font-family:ui-monospace,monospace;font-size:12px}a{color:#4265cf;text-decoration:none;word-break:break-all}hr{margin:30px 0;border:0;border-top:1px solid #e5e9f0}.meta{display:flex;justify-content:space-between;margin:24px 0 34px;padding:12px 0;border-top:1px solid #e7ebf2;border-bottom:1px solid #e7ebf2;color:#8b95a7;font-size:11px}.foot{margin-top:44px;padding-top:18px;border-top:1px solid #e7ebf2;color:#98a1b1;font-size:10px}@media(max-width:640px){main{margin:0;padding:0}.report{padding:30px 24px;border-radius:0}h1{font-size:26px}}@media print{body{background:#fff}main{margin:0;max-width:none}.report{padding:0;border:0;box-shadow:none}}</style></head><body><main><article class="report"><div class="brand"><span class="mark">W</span>WORKSPACE · RESEARCH</div><div class="eyebrow">ENTERPRISE RESEARCH REPORT</div><h1>${title}</h1><div class="meta"><span>由 智能体 企业研究工作台生成</span><span>${escapeHtml(formatDateTime(new Date()))}</span></div>${body}<footer class="foot">本报告基于研究时可访问的企业数据与知识生成，请结合原始业务单据和引用来源复核。</footer></article></main></body></html>`
}
