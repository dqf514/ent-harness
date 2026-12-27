export type ResearchMode = 'management' | 'sales' | 'knowledge' | 'web' | 'general'

export interface ResearchActivity {
  id: string
  type: 'thought' | 'tool' | 'web' | 'skill' | 'file'
  title: string
  detail: string
  status: string
  createdAt: number
  rawInput?: unknown
}
