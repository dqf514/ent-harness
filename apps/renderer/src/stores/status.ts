import { reactive } from 'vue'

export type StatusTone = 'info' | 'success' | 'warning' | 'danger' | 'working'
export const operationStatus = reactive({ text: '', tone: 'info' as StatusTone, sequence: 0 })
let clearTimer: number | undefined

export function setOperationStatus(text: string, tone: StatusTone = 'info', timeout = 4500): void {
  if (clearTimer) window.clearTimeout(clearTimer)
  operationStatus.text = text
  operationStatus.tone = tone
  operationStatus.sequence += 1
  if (timeout > 0) {
    const sequence = operationStatus.sequence
    clearTimer = window.setTimeout(() => {
      if (operationStatus.sequence === sequence) operationStatus.text = ''
    }, timeout)
  }
}

export function clearOperationStatus(): void {
  if (clearTimer) window.clearTimeout(clearTimer)
  operationStatus.sequence += 1
  operationStatus.text = ''
  operationStatus.tone = 'info'
}
