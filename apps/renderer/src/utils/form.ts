export interface FormField {
  key: string
  label: string
  type: string
  required?: boolean
  width?: number
  options?: string[]
  data_source?: any
  expression?: string
  precision?: number
  fields?: FormField[]
  content?: string
  accept?: string
  min_rows?: number
  max_rows?: number
  show_summary?: boolean
  summary?: boolean
  default_value?: unknown
}

export function createExpenseDetailColumns(): FormField[] {
  return [
    { key: 'name', label: '费用项目', type: 'text', required: true },
    { key: 'category', label: '费用类别', type: 'select', options: ['差旅费', '办公费', '业务招待费', '其他'], required: true },
    { key: 'quantity', label: '数量', type: 'number', required: true, default_value: 1 },
    { key: 'price', label: '单价', type: 'money', required: true },
    { key: 'amount', label: '金额', type: 'formula', expression: 'quantity * price', precision: 2, summary: true },
    { key: 'receipt', label: '票据附件', type: 'attachment', accept: '.pdf,image/*' },
  ]
}

export function emptyCell(field: FormField): unknown {
  if (field.default_value !== undefined) return field.default_value
  if (field.type === 'attachment') return []
  if (field.type === 'boolean') return false
  if (['number', 'money', 'duration'].includes(field.type)) return null
  return ''
}

export function evaluateExpression(expression: string, values: Record<string, unknown>, detailRows: Record<string, unknown>[] = []): number {
  if (!expression) return 0
  const rows = detailRows.length ? detailRows : [values]
  const results = rows.map(row => evaluateRow(expression, row))
  return results.reduce((sum, value) => sum + value, 0)
}

function evaluateRow(expression: string, values: Record<string, unknown>): number {
  const tokens = expression.replace(/[A-Za-z_]\w*/g, match => ` ${match} `).replace(/([()+\-*/])/g, ' $1 ').trim().split(/\s+/).map(token => {
    if (/^[A-Za-z_]\w*$/.test(token)) return Number(values[token] || 0)
    if (/^[()+\-*/]$/.test(token)) return token
    return Number(token)
  })
  const output: Array<number | string> = [], operators: string[] = []
  const precedence = (op: string) => op === '*' || op === '/' ? 2 : 1
  const apply = () => {
    const right = Number(output.pop() || 0), left = Number(output.pop() || 0), op = operators.pop()
    output.push(op === '+' ? left + right : op === '-' ? left - right : op === '*' ? left * right : right === 0 ? 0 : left / right)
  }
  for (const token of tokens) {
    if (typeof token === 'number') output.push(Number.isFinite(token) ? token : 0)
    else if (token === '(') operators.push(token)
    else if (token === ')') {
      while (operators.length && operators.at(-1) !== '(') apply()
      operators.pop()
    } else {
      while (operators.length && operators.at(-1) !== '(' && precedence(operators.at(-1)!) >= precedence(token)) apply()
      operators.push(token)
    }
  }
  while (operators.length) apply()
  const result = Number(output[0] || 0)
  return Number.isFinite(result) ? Math.round(result * 100) / 100 : 0
}

export function formulaValue(field: FormField, values: Record<string, unknown>): number {
  return evaluateExpression(field.expression || '', values)
}

export function moneyText(value: unknown): string {
  const number = Number(value || 0)
  return new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number.isFinite(number) ? number : 0)
}
