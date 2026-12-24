<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { api, ApiError } from '../api/client'
import Icon from './Icon.vue'
import { useSessionStore } from '../stores/session'

type NodeKind = 'start' | 'approver' | 'handler' | 'cc' | 'condition' | 'end'

interface NodeConfig {
  title?: string
  apv_rel?: string
  assignee_ids?: string[]
  branches?: Array<{ priority: number; expr: { field: string; op: string; value: unknown }; target: string }>
  default_target?: string
  [key: string]: unknown
}

interface FlowNode {
  id: string
  type: NodeKind
  x: number
  y: number
  config: NodeConfig
}

interface FlowEdge {
  source: string
  target: string
}

interface FormField {
  key: string
  label: string
  type: string
  required?: boolean
  options?: string[]
}

interface Definition {
  id: string
  name: string
  description: string
  category: string
  status: string
  version: number
  graph: { nodes?: FlowNode[]; edges?: FlowEdge[] }
  form_schema?: FormField[]
  created_at: string | null
  updated_at: string | null
}

interface UserItem {
  id: string
  username: string
  display_name: string
  is_active: boolean
}

interface HistoryEntry {
  nodes: FlowNode[]
  edges: FlowEdge[]
}

interface Point {
  x: number
  y: number
}

const emit = defineEmits<{ saved: [definition: Definition] }>()
const session = useSessionStore()
const definitions = ref<Definition[]>([])
const users = ref<UserItem[]>([])
const current = ref<Definition | null>(null)
const nodes = ref<FlowNode[]>([])
const edges = ref<FlowEdge[]>([])
const meta = ref({ name: '', description: '', category: '通用' })
const formFields = ref<FormField[]>([])
const selectedIds = ref<string[]>([])
const selectedEdgeIndex = ref(-1)
const original = ref('')
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const toast = ref('')

const canvasRef = ref<HTMLElement | null>(null)
const scale = ref(1)
const connectDraft = ref<{ source: string; from: Point; to: Point } | null>(null)
const connectHoverId = ref('')
const linkSourceId = ref('')
const contextMenu = ref<{ kind: 'node' | 'edge' | 'canvas'; x: number; y: number; nodeId?: string; edgeIndex?: number } | null>(null)
const lastCanvasPoint = ref<Point>({ x: 200, y: 180 })
const marquee = ref<{ from: Point; to: Point } | null>(null)
const dragState = ref<{
  from: Point
  originals: Record<string, Point>
  moved: boolean
} | null>(null)
const clipboard = ref<HistoryEntry | null>(null)
const historyPast = ref<HistoryEntry[]>([])
const historyFuture = ref<HistoryEntry[]>([])
const formModal = ref(false)
const formDraft = ref<FormField>({ key: '', label: '', type: 'text', required: false, options: [] })
let resizeObserver: ResizeObserver | null = null
let idSequence = 0

const CANVAS_WIDTH = 1600
const CANVAS_HEIGHT = 1000
const GRID = 20

const canDesign = computed(() => {
  const actor = session.actor
  return Boolean(actor?.is_system_admin || ['edit', 'owner'].includes(actor?.permissions['workflow.design'] || 'none'))
})
const primarySelectedId = computed(() => selectedIds.value[selectedIds.value.length - 1] || '')
const selectedNode = computed(() => nodes.value.find((n) => n.id === primarySelectedId.value) || null)
const isDirty = computed(() => JSON.stringify(serialize()) !== original.value)
const canUndo = computed(() => historyPast.value.length > 0)
const canRedo = computed(() => historyFuture.value.length > 0)
const hasMultipleSelection = computed(() => selectedIds.value.length > 1)
const contentStyle = computed(() => ({
  width: `${CANVAS_WIDTH}px`,
  height: `${CANVAS_HEIGHT}px`,
  transform: `scale(${scale.value})`,
  transformOrigin: '0 0',
}))
const marqueeStyle = computed(() => {
  if (!marquee.value) return {}
  const a = marquee.value.from
  const b = marquee.value.to
  return {
    left: `${Math.min(a.x, b.x)}px`,
    top: `${Math.min(a.y, b.y)}px`,
    width: `${Math.abs(a.x - b.x)}px`,
    height: `${Math.abs(a.y - b.y)}px`,
  }
})
const connectPath = computed(() => {
  if (!connectDraft.value) return ''
  return curvedPath(connectDraft.value.from, connectDraft.value.to)
})
const nodeTypes: Array<{ type: NodeKind; label: string; icon: string; desc: string }> = [
  { type: 'approver', label: '审批', icon: 'clipboard-check', desc: '或签 / 会签 / 依次' },
  { type: 'handler', label: '办理', icon: 'edit', desc: '指定人员办理' },
  { type: 'condition', label: '条件分支', icon: 'git-branch', desc: '按表单字段分流' },
  { type: 'cc', label: '抄送', icon: 'users', desc: '自动抄送继续流转' },
  { type: 'end', label: '结束', icon: 'check-circle', desc: '流程完成' },
]
const typeLabels: Record<NodeKind, string> = {
  start: '开始', approver: '审批', handler: '办理', cc: '抄送', condition: '条件分支', end: '结束',
}
const ops = [
  { value: 'eq', label: '等于' }, { value: 'ne', label: '不等于' },
  { value: 'gt', label: '大于' }, { value: 'gte', label: '大于等于' },
  { value: 'lt', label: '小于' }, { value: 'lte', label: '小于等于' },
  { value: 'contains', label: '包含' }, { value: 'in', label: '属于集合' },
]

function notify(message: string): void {
  toast.value = message
  window.setTimeout(() => (toast.value = ''), 2400)
}

function fail(message: string): void {
  error.value = message
  window.setTimeout(() => {
    if (error.value === message) error.value = ''
  }, 4200)
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

function snapshot(): HistoryEntry {
  return clone({ nodes: nodes.value, edges: edges.value })
}

function checkpoint(): void {
  historyPast.value.push(snapshot())
  if (historyPast.value.length > 60) historyPast.value.shift()
  historyFuture.value = []
}

function applySnapshot(entry: HistoryEntry): void {
  nodes.value = clone(entry.nodes)
  edges.value = clone(entry.edges)
  const ids = new Set(nodes.value.map((n) => n.id))
  selectedIds.value = selectedIds.value.filter((id) => ids.has(id))
  selectedEdgeIndex.value = -1
}

function undo(): void {
  const previous = historyPast.value.pop()
  if (!previous) return
  historyFuture.value.push(snapshot())
  applySnapshot(previous)
}

function redo(): void {
  const next = historyFuture.value.pop()
  if (!next) return
  historyPast.value.push(snapshot())
  applySnapshot(next)
}

function serialize() {
  return {
    name: meta.value.name.trim(),
    description: meta.value.description,
    category: meta.value.category,
    graph: { nodes: nodes.value, edges: edges.value },
    form_schema: clone(formFields.value),
  }
}

function newId(type: NodeKind): string {
  idSequence += 1
  return `${type}_${Date.now().toString(36)}_${idSequence}`
}

function nextPoint(): Point {
  const count = nodes.value.length
  return snapPoint({ x: 70 + (count % 4) * 230, y: 90 + Math.floor(count / 4) * 160 })
}

function snap(value: number): number {
  return Math.round(value / GRID) * GRID
}

function snapPoint(point: Point): Point {
  return { x: Math.max(20, snap(point.x)), y: Math.max(20, snap(point.y)) }
}

function newDefinition(): void {
  current.value = null
  meta.value = { name: '新流程模板', description: '', category: '通用' }
  formFields.value = [{ key: 'amount', label: '金额', type: 'number', required: true }]
  nodes.value = [
    { id: 'start', type: 'start', x: 60, y: 180, config: { title: '发起申请' } },
    { id: 'approve_1', type: 'approver', x: 360, y: 180, config: { title: '审批人', apv_rel: 'or', assignee_ids: [] } },
    { id: 'end', type: 'end', x: 680, y: 180, config: { title: '流程结束' } },
  ]
  edges.value = [
    { source: 'start', target: 'approve_1' },
    { source: 'approve_1', target: 'end' },
  ]
  selectedIds.value = ['approve_1']
  selectedEdgeIndex.value = -1
  historyPast.value = []
  historyFuture.value = []
  original.value = ''
  fitGraph()
}

function selectDefinition(definition: Definition): void {
  current.value = definition
  meta.value = { name: definition.name, description: definition.description, category: definition.category || '通用' }
  formFields.value = clone(definition.form_schema || [])
  nodes.value = clone(definition.graph.nodes || [])
  edges.value = clone(definition.graph.edges || [])
  nodes.value.forEach((node, index) => {
    if (!node.config || typeof node.config !== 'object') node.config = {}
    if (typeof node.x !== 'number') node.x = 60 + (index % 4) * 250
    if (typeof node.y !== 'number') node.y = 80 + Math.floor(index / 4) * 150
  })
  selectedIds.value = nodes.value[0] ? [nodes.value[0].id] : []
  selectedEdgeIndex.value = -1
  historyPast.value = []
  historyFuture.value = []
  original.value = JSON.stringify(serialize())
  fitGraph()
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [definitionResult, userResult] = await Promise.all([
      api<{ items: Definition[] }>('/workflow/definitions'),
      api<{ items: UserItem[] }>('/iam/users'),
    ])
    definitions.value = definitionResult.items
    users.value = userResult.items
    if (current.value) {
      const updated = definitions.value.find((d) => d.id === current.value?.id)
      if (updated) selectDefinition(updated)
      else if (definitions.value.length) selectDefinition(definitions.value[0])
      else newDefinition()
    } else if (definitions.value.length) {
      selectDefinition(definitions.value[0])
    } else {
      newDefinition()
    }
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '加载流程模板失败'
  } finally {
    loading.value = false
  }
}

function nodeWidth(node: FlowNode): number {
  if (node.type === 'start' || node.type === 'end') return 124
  if (node.type === 'condition') return 156
  return 178
}

function nodeHeight(node: FlowNode): number {
  return node.type === 'condition' ? 108 : 78
}

function portPoint(node: FlowNode, side: 'input' | 'output'): Point {
  return {
    x: node.x + (side === 'output' ? nodeWidth(node) : 0),
    y: node.y + nodeHeight(node) / 2,
  }
}

function curvedPath(from: Point, to: Point): string {
  const distance = Math.max(45, Math.abs(to.x - from.x) / 2)
  return `M ${from.x} ${from.y} C ${from.x + distance} ${from.y}, ${to.x - distance} ${to.y}, ${to.x} ${to.y}`
}

function edgePath(edge: FlowEdge): string {
  const source = nodes.value.find((n) => n.id === edge.source)
  const target = nodes.value.find((n) => n.id === edge.target)
  if (!source || !target) return ''
  return curvedPath(portPoint(source, 'output'), portPoint(target, 'input'))
}

function nodeAtPoint(point: Point): FlowNode | undefined {
  for (let index = nodes.value.length - 1; index >= 0; index -= 1) {
    const node = nodes.value[index]
    if (
      point.x >= node.x - 10 &&
      point.x <= node.x + nodeWidth(node) + 10 &&
      point.y >= node.y - 10 &&
      point.y <= node.y + nodeHeight(node) + 10
    ) {
      return node
    }
  }
  return undefined
}

function canvasPoint(event: PointerEvent | MouseEvent | DragEvent): Point {
  const rect = canvasRef.value?.getBoundingClientRect()
  if (!rect) return { x: 0, y: 0 }
  return {
    x: (event.clientX - rect.left) / scale.value,
    y: (event.clientY - rect.top) / scale.value,
  }
}

function selectNode(id: string, additive = false): void {
  selectedEdgeIndex.value = -1
  if (additive) {
    selectedIds.value = selectedIds.value.includes(id)
      ? selectedIds.value.filter((item) => item !== id)
      : [...selectedIds.value, id]
  } else {
    selectedIds.value = [id]
  }
}

function selectEdge(index: number): void {
  selectedEdgeIndex.value = index
  selectedIds.value = []
}

function clearSelection(): void {
  selectedIds.value = []
  selectedEdgeIndex.value = -1
}

function startDrag(event: PointerEvent, node: FlowNode): void {
  if (!canDesign.value || event.button !== 0) return
  if (linkSourceId.value) {
    if (linkSourceId.value !== node.id) addConnection(linkSourceId.value, node.id)
    linkSourceId.value = ''
    event.preventDefault()
    return
  }
  if ((event.target as HTMLElement).closest('button, input, select, textarea, .port, .canvas-controls, .minimap')) return
  event.preventDefault()
  selectNode(node.id, event.ctrlKey || event.metaKey)
  const ids = selectedIds.value.includes(node.id) ? selectedIds.value : [node.id]
  dragState.value = {
    from: canvasPoint(event),
    originals: Object.fromEntries(ids.map((id) => {
      const item = nodes.value.find((n) => n.id === id)!
      return [id, { x: item.x, y: item.y }]
    })),
    moved: false,
  }
  window.addEventListener('pointermove', onDragMove)
  window.addEventListener('pointerup', stopDrag, { once: true })
}

function onDragMove(event: PointerEvent): void {
  if (!dragState.value) return
  const point = canvasPoint(event)
  const dx = point.x - dragState.value.from.x
  const dy = point.y - dragState.value.from.y
  if (!dragState.value.moved && Math.abs(dx) + Math.abs(dy) < 4) return
  if (!dragState.value.moved) {
    checkpoint()
    dragState.value.moved = true
  }
  for (const [id, originalPoint] of Object.entries(dragState.value.originals)) {
    const node = nodes.value.find((n) => n.id === id)
    if (!node) continue
    node.x = Math.max(0, originalPoint.x + dx)
    node.y = Math.max(0, originalPoint.y + dy)
  }
}

function stopDrag(): void {
  if (dragState.value?.moved) {
    for (const node of nodes.value) {
      if (dragState.value.originals[node.id]) {
        node.x = snap(node.x)
        node.y = snap(node.y)
      }
    }
  }
  dragState.value = null
  window.removeEventListener('pointermove', onDragMove)
}

function startMarquee(event: PointerEvent): void {
  if (event.button !== 0 || (event.target as HTMLElement).closest('.flow-node, .port, .canvas-controls, .minimap, .context-menu')) return
  const point = canvasPoint(event)
  lastCanvasPoint.value = point
  marquee.value = { from: point, to: point }
  window.addEventListener('pointermove', moveMarquee)
  window.addEventListener('pointerup', finishMarquee, { once: true })
}

function moveMarquee(event: PointerEvent): void {
  if (!marquee.value) return
  marquee.value.to = canvasPoint(event)
}

function finishMarquee(event: PointerEvent): void {
  if (!marquee.value) return
  const from = marquee.value.from
  const to = canvasPoint(event)
  const x1 = Math.min(from.x, to.x)
  const x2 = Math.max(from.x, to.x)
  const y1 = Math.min(from.y, to.y)
  const y2 = Math.max(from.y, to.y)
  if (x2 - x1 > 6 || y2 - y1 > 6) {
    selectedIds.value = nodes.value
      .filter((node) => {
        const cx = node.x + nodeWidth(node) / 2
        const cy = node.y + nodeHeight(node) / 2
        return cx >= x1 && cx <= x2 && cy >= y1 && cy <= y2
      })
      .map((node) => node.id)
  } else {
    clearSelection()
  }
  marquee.value = null
  window.removeEventListener('pointermove', moveMarquee)
}

function beginConnect(event: PointerEvent, node: FlowNode): void {
  if (!canDesign.value || node.type === 'end') return
  event.preventDefault()
  event.stopPropagation()
  const from = portPoint(node, 'output')
  connectDraft.value = { source: node.id, from, to: from }
  connectHoverId.value = ''
  selectedIds.value = [node.id]
  window.addEventListener('pointermove', moveConnect)
  window.addEventListener('pointerup', finishConnect, { once: true })
}

function moveConnect(event: PointerEvent): void {
  if (!connectDraft.value) return
  const point = canvasPoint(event)
  connectDraft.value.to = point
  connectHoverId.value = nodeAtPoint(point)?.id || ''
}

function finishConnect(event: PointerEvent): void {
  const draft = connectDraft.value
  const target = nodeAtPoint(canvasPoint(event))
  if (draft && target) addConnection(draft.source, target.id)
  connectDraft.value = null
  connectHoverId.value = ''
  window.removeEventListener('pointermove', moveConnect)
}

function adjacency(): Map<string, string[]> {
  const result = new Map<string, string[]>()
  for (const node of nodes.value) result.set(node.id, [])
  for (const edge of edges.value) result.get(edge.source)?.push(edge.target)
  for (const node of nodes.value) {
    for (const branch of node.config.branches || []) result.get(node.id)?.push(branch.target)
    if (node.config.default_target) result.get(node.id)?.push(node.config.default_target)
  }
  return result
}

function createsCycle(source: string, target: string): boolean {
  const map = adjacency()
  const visited = new Set<string>()
  function walk(id: string): boolean {
    if (id === source) return true
    if (visited.has(id)) return false
    visited.add(id)
    return (map.get(id) || []).some(walk)
  }
  return walk(target)
}

function addConnection(source: string, target: string): void {
  if (source === target) {
    fail('不能连接到节点自身')
    return
  }
  if (target === 'start' || nodes.value.find((n) => n.id === target)?.type === 'start') {
    fail('开始节点不能作为连线的目标')
    return
  }
  if (nodes.value.find((n) => n.id === source)?.type === 'end') {
    fail('结束节点不能再向外连线')
    return
  }
  if (edges.value.some((edge) => edge.source === source && edge.target === target)) {
    notify('这条连线已存在')
    return
  }
  if (createsCycle(source, target)) {
    fail('该连线会形成循环，请调整节点连接关系')
    return
  }
  checkpoint()
  edges.value.push({ source, target })
  selectedEdgeIndex.value = -1
}

function addNode(type: NodeKind, point?: Point): void {
  if (!canDesign.value) return
  checkpoint()
  const id = newId(type)
  const config: NodeConfig = { title: typeLabels[type] }
  if (type === 'approver' || type === 'handler') Object.assign(config, { apv_rel: 'or', assignee_ids: [] })
  if (type === 'condition') {
    Object.assign(config, {
      branches: [{ priority: 1, expr: { field: 'form.amount', op: 'gt', value: 1000 }, target: '' }],
      default_target: '',
    })
  }
  nodes.value.push({ id, type, ...snapPoint(point || nextPoint()), config })
  selectedIds.value = [id]
  selectedEdgeIndex.value = -1
  contextMenu.value = null
}

function deleteSelection(): void {
  if (!selectedIds.value.length) return
  checkpoint()
  const removed = new Set(selectedIds.value)
  nodes.value = nodes.value.filter((node) => !removed.has(node.id))
  edges.value = edges.value.filter((edge) => !removed.has(edge.source) && !removed.has(edge.target))
  for (const node of nodes.value) {
    if (node.config.branches) node.config.branches = node.config.branches.filter((branch) => !removed.has(branch.target))
    if (removed.has(node.config.default_target || '')) node.config.default_target = ''
  }
  selectedIds.value = []
}

function duplicateSelection(): void {
  if (!selectedIds.value.length) return
  checkpoint()
  const idMap = new Map<string, string>()
  const copies: FlowNode[] = []
  for (const id of selectedIds.value) {
    const source = nodes.value.find((n) => n.id === id)
    if (!source) continue
    const newNodeId = newId(source.type)
    idMap.set(id, newNodeId)
    copies.push({ ...clone(source), id: newNodeId, x: source.x + 40, y: source.y + 40 })
  }
  const newEdges: FlowEdge[] = []
  for (const edge of edges.value) {
    if (idMap.has(edge.source) && idMap.has(edge.target)) {
      newEdges.push({ source: idMap.get(edge.source)!, target: idMap.get(edge.target)! })
    }
  }
  for (const node of copies) {
    if (node.config.branches) {
      node.config.branches = node.config.branches.map((branch) => ({ ...branch, target: idMap.get(branch.target) || '' }))
    }
    if (node.config.default_target) node.config.default_target = idMap.get(node.config.default_target) || ''
  }
  nodes.value.push(...copies)
  edges.value.push(...newEdges)
  selectedIds.value = copies.map((node) => node.id)
  contextMenu.value = null
}

function copySelection(): void {
  if (!selectedIds.value.length) return
  const ids = new Set(selectedIds.value)
  clipboard.value = clone({
    nodes: nodes.value.filter((node) => ids.has(node.id)),
    edges: edges.value.filter((edge) => ids.has(edge.source) && ids.has(edge.target)),
  })
  notify(`已复制 ${ids.size} 个节点，Ctrl+V 粘贴`)
  contextMenu.value = null
}

function pasteClipboard(): void {
  if (!clipboard.value) return
  const sourceIds = clipboard.value.nodes.map((node) => node.id)
  const idMap = new Map<string, string>()
  checkpoint()
  const anchor = lastCanvasPoint.value
  const minX = Math.min(...clipboard.value.nodes.map((n) => n.x))
  const minY = Math.min(...clipboard.value.nodes.map((n) => n.y))
  const copies = clipboard.value.nodes.map((node) => {
    const id = newId(node.type)
    idMap.set(node.id, id)
    return { ...clone(node), id, x: anchor.x + node.x - minX, y: anchor.y + node.y - minY }
  })
  for (const node of copies) {
    if (node.config.branches) {
      node.config.branches = node.config.branches.map((branch) => ({ ...branch, target: idMap.get(branch.target) || '' }))
    }
    if (node.config.default_target) node.config.default_target = idMap.get(node.config.default_target) || ''
  }
  const newEdges = clipboard.value.edges.map((edge) => ({ source: idMap.get(edge.source)!, target: idMap.get(edge.target)! }))
  nodes.value.push(...copies)
  edges.value.push(...newEdges)
  selectedIds.value = copies.map((node) => node.id)
  contextMenu.value = null
  notify(`已粘贴 ${copies.length} 个节点`)
}

function alignSelection(kind: 'left' | 'top' | 'horizontal' | 'vertical' | 'distribute-h' | 'distribute-v'): void {
  const selected = nodes.value.filter((node) => selectedIds.value.includes(node.id))
  if (selected.length < 2) return
  checkpoint()
  if (kind === 'left') {
    const x = Math.min(...selected.map((n) => n.x))
    selected.forEach((n) => { n.x = x })
  } else if (kind === 'top') {
    const y = Math.min(...selected.map((n) => n.y))
    selected.forEach((n) => { n.y = y })
  } else if (kind === 'horizontal') {
    const y = selected.reduce((sum, n) => sum + n.y, 0) / selected.length
    selected.forEach((n) => { n.y = snap(y) })
  } else if (kind === 'vertical') {
    const x = selected.reduce((sum, n) => sum + n.x, 0) / selected.length
    selected.forEach((n) => { n.x = snap(x) })
  } else if (kind === 'distribute-h') {
    selected.sort((a, b) => a.x - b.x)
    const start = selected[0].x
    const totalWidth = selected[selected.length - 1].x - start
    const step = totalWidth / (selected.length - 1)
    selected.forEach((node, index) => { node.x = snap(start + step * index) })
  } else {
    selected.sort((a, b) => a.y - b.y)
    const start = selected[0].y
    const totalHeight = selected[selected.length - 1].y - start
    const step = totalHeight / (selected.length - 1)
    selected.forEach((node, index) => { node.y = snap(start + step * index) })
  }
  contextMenu.value = null
}

function autoLayout(): void {
  if (!nodes.value.length) return
  checkpoint()
  const start = nodes.value.find((n) => n.type === 'start') || nodes.value[0]
  const map = adjacency()
  const depth = new Map<string, number>([[start.id, 0]])
  const queue = [start.id]
  while (queue.length) {
    const id = queue.shift()!
    const currentDepth = depth.get(id) || 0
    for (const target of map.get(id) || []) {
      if (!depth.has(target)) {
        depth.set(target, currentDepth + 1)
        queue.push(target)
      }
    }
  }
  const groups = new Map<number, FlowNode[]>()
  for (const node of nodes.value) {
    const d = depth.get(node.id) ?? Math.max(...depth.values()) + 1
    if (!groups.has(d)) groups.set(d, [])
    groups.get(d)!.push(node)
  }
  for (const [d, group] of [...groups.entries()].sort((a, b) => a[0] - b[0])) {
    group.forEach((node, index) => {
      node.x = 70 + d * 260
      node.y = 70 + index * 150
    })
  }
  fitGraph()
  contextMenu.value = null
}

function fitGraph(): void {
  const width = canvasRef.value?.clientWidth || 960
  const maxX = Math.max(920, ...nodes.value.map((node) => node.x + nodeWidth(node) + 100))
  scale.value = Math.min(1.1, Math.max(0.35, (width - 30) / maxX))
}

function zoom(delta: number): void {
  scale.value = Math.min(2, Math.max(0.25, Math.round((scale.value + delta) * 10) / 10))
}

function zoomReset(): void {
  scale.value = 1
}

function openNodeMenu(event: MouseEvent, node: FlowNode): void {
  event.preventDefault()
  event.stopPropagation()
  selectedIds.value = [node.id]
  contextMenu.value = { kind: 'node', nodeId: node.id, x: Math.min(event.clientX, window.innerWidth - 210), y: event.clientY }
}

function openCanvasMenu(event: MouseEvent): void {
  if ((event.target as HTMLElement).closest('.flow-node, .context-menu, .canvas-controls')) return
  event.preventDefault()
  lastCanvasPoint.value = canvasPoint(event)
  contextMenu.value = { kind: 'canvas', x: Math.min(event.clientX, window.innerWidth - 210), y: event.clientY }
}

function openEdgeMenu(event: MouseEvent, index: number): void {
  event.preventDefault()
  event.stopPropagation()
  selectedEdgeIndex.value = index
  selectedIds.value = []
  contextMenu.value = { kind: 'edge', edgeIndex: index, x: Math.min(event.clientX, window.innerWidth - 210), y: event.clientY }
}

function deleteEdge(index: number): void {
  if (index < 0 || index >= edges.value.length) return
  checkpoint()
  edges.value.splice(index, 1)
  selectedEdgeIndex.value = -1
  contextMenu.value = null
}

function beginConnectFromMenu(): void {
  const node = selectedNode.value
  contextMenu.value = null
  if (!node) return
  linkSourceId.value = node.id
  notify('连线模式：点击另一个节点完成连接，按 Esc 取消')
}

function addEdgeFromInspector(target: string): void {
  if (!selectedNode.value || !target) return
  addConnection(selectedNode.value.id, target)
}

function outgoing(nodeId: string): FlowEdge[] {
  return edges.value.filter((edge) => edge.source === nodeId)
}

function removeOutgoing(edge: FlowEdge): void {
  const index = edges.value.findIndex((item) => item.source === edge.source && item.target === edge.target)
  if (index >= 0) deleteEdge(index)
}

function addBranch(): void {
  const branches = selectedNode.value?.config.branches
  if (!branches) return
  checkpoint()
  branches.push({ priority: branches.length + 1, expr: { field: 'form.amount', op: 'gt', value: 1000 }, target: '' })
}

function removeBranch(index: number): void {
  checkpoint()
  selectedNode.value?.config.branches?.splice(index, 1)
}

function nodeTargets(excludeId = ''): FlowNode[] {
  return nodes.value.filter((node) => node.id !== excludeId && node.type !== 'start')
}

function toggleAssignee(id: string): void {
  if (!selectedNode.value) return
  checkpoint()
  const ids = [...(selectedNode.value.config.assignee_ids || [])]
  selectedNode.value.config.assignee_ids = ids.includes(id) ? ids.filter((item) => item !== id) : [...ids, id]
}

function validateLocal(): string[] {
  const errors: string[] = []
  if (!meta.value.name.trim()) errors.push('请填写流程名称')
  if (nodes.value.filter((n) => n.type === 'start').length !== 1) errors.push('必须且只能有一个开始节点')
  if (!nodes.value.some((n) => n.type === 'end')) errors.push('至少需要一个结束节点')
  const ids = new Set(nodes.value.map((n) => n.id))
  for (const edge of edges.value) {
    if (!ids.has(edge.source) || !ids.has(edge.target)) errors.push(`连线指向不存在的节点：${edge.source} → ${edge.target}`)
  }
  for (const node of nodes.value) {
    if (node.type === 'condition') {
      const branches = node.config.branches || []
      if (!branches.length) errors.push(`条件节点「${node.config.title}」至少需要一个分支`)
      for (const branch of branches) {
        if (!branch.target) errors.push(`条件节点「${node.config.title}」有分支未指定目标`)
        if (!branch.expr.field) errors.push(`条件节点「${node.config.title}」有分支未填写判断字段`)
      }
    }
  }
  return errors
}

async function save(status?: string): Promise<void> {
  if (!canDesign.value || saving.value) return
  const errors = validateLocal()
  if (errors.length) {
    fail(errors.join('；'))
    return
  }
  saving.value = true
  error.value = ''
  try {
    const payload = { ...serialize(), status: status || current.value?.status || 'draft' }
    const result = current.value
      ? await api<Definition>(`/workflow/definitions/${current.value.id}`, { method: 'PUT', body: JSON.stringify(payload) })
      : await api<Definition>('/workflow/definitions', { method: 'POST', body: JSON.stringify(payload) })
    current.value = result
    original.value = JSON.stringify(serialize())
    historyPast.value = []
    historyFuture.value = []
    notify(status === 'published' ? '流程已保存并发布，可发起申请' : '流程已保存')
    emit('saved', result)
    await load()
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function duplicateDefinition(): Promise<void> {
  if (!current.value) return
  try {
    const result = await api<Definition>('/workflow/definitions', {
      method: 'POST',
      body: JSON.stringify({
        name: `${current.value.name} 副本`,
        description: current.value.description,
        category: current.value.category,
        graph: current.value.graph,
        form_schema: current.value.form_schema || [],
        status: 'draft',
      }),
    })
    notify('已复制为草稿')
    await load()
    selectDefinition(result)
  } catch (exc) {
    error.value = exc instanceof ApiError ? exc.message : '复制失败'
  }
}

function addFormField(): void {
  const field = formDraft.value
  if (!field.key.trim() || !field.label.trim()) {
    error.value = '表单字段需要填写显示名和标识'
    return
  }
  if (formFields.value.some((item) => item.key === field.key.trim())) {
    error.value = `字段标识 ${field.key} 重复`
    return
  }
  formFields.value.push({ ...field, key: field.key.trim(), label: field.label.trim() })
  formDraft.value = { key: '', label: '', type: 'text', required: false, options: [] }
  error.value = ''
}

function removeFormField(index: number): void {
  formFields.value.splice(index, 1)
}

function moveFormField(index: number, direction: number): void {
  const target = index + direction
  if (target < 0 || target >= formFields.value.length) return
  const fields = formFields.value
  ;[fields[index], fields[target]] = [fields[target], fields[index]]
}

function onKeydown(event: KeyboardEvent): void {
  const target = event.target as HTMLElement
  if (target.closest('input, textarea, select, [contenteditable="true"]') || formModal.value) return
  const command = event.ctrlKey || event.metaKey
  if (command && event.key.toLowerCase() === 's') {
    event.preventDefault()
    void save()
  } else if (command && event.key.toLowerCase() === 'z') {
    event.preventDefault()
    if (event.shiftKey) redo()
    else undo()
  } else if (command && event.key.toLowerCase() === 'y') {
    event.preventDefault()
    redo()
  } else if (command && event.key.toLowerCase() === 'c') {
    event.preventDefault()
    copySelection()
  } else if (command && event.key.toLowerCase() === 'v') {
    event.preventDefault()
    pasteClipboard()
  } else if (command && event.key.toLowerCase() === 'd') {
    event.preventDefault()
    duplicateSelection()
  } else if (command && event.key.toLowerCase() === 'a') {
    event.preventDefault()
    selectedIds.value = nodes.value.map((node) => node.id)
  } else if (event.key === 'Delete' || event.key === 'Backspace') {
    if (selectedIds.value.length) {
      event.preventDefault()
      deleteSelection()
    } else if (selectedEdgeIndex.value >= 0) {
      event.preventDefault()
      deleteEdge(selectedEdgeIndex.value)
    }
  } else if (event.key === 'Escape') {
    contextMenu.value = null
    linkSourceId.value = ''
    connectDraft.value = null
    connectHoverId.value = ''
    clearSelection()
  }
}

function onDocumentPointerDown(event: PointerEvent): void {
  if (!(event.target as HTMLElement).closest('.context-menu')) contextMenu.value = null
}

function miniNodeColor(type: NodeKind): string {
  return ({ start: '#16a34a', end: '#dc2626', condition: '#d97706', approver: '#2563eb', handler: '#7c3aed', cc: '#0891b2' } as Record<NodeKind, string>)[type]
}

function miniPoint(node: FlowNode): Point {
  return { x: node.x / 10, y: node.y / 10 }
}

function miniEdgePath(edge: FlowEdge): string {
  const source = nodes.value.find((n) => n.id === edge.source)
  const target = nodes.value.find((n) => n.id === edge.target)
  if (!source || !target) return ''
  const a = miniPoint(source)
  const b = miniPoint(target)
  return `M ${a.x} ${a.y} L ${b.x} ${b.y}`
}

onMounted(() => {
  void load()
  resizeObserver = new ResizeObserver(fitGraph)
  if (canvasRef.value) resizeObserver.observe(canvasRef.value)
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('pointerdown', onDocumentPointerDown)
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('pointerdown', onDocumentPointerDown)
  window.removeEventListener('pointermove', onDragMove)
  window.removeEventListener('pointermove', moveMarquee)
  window.removeEventListener('pointermove', moveConnect)
})
</script>

<template>
  <div class="designer advanced-designer">
    <aside class="card template-sidebar">
      <div class="template-head">
        <strong>流程模板</strong>
        <button v-if="canDesign" class="icon-btn" title="新建模板" @click="newDefinition"><Icon name="plus" :size="16" /></button>
      </div>
      <div class="template-tools">
        <button class="icon-btn" :disabled="!canUndo" title="撤销 Ctrl+Z" @click="undo">↶</button>
        <button class="icon-btn" :disabled="!canRedo" title="重做 Ctrl+Y" @click="redo">↷</button>
      </div>
      <div v-if="loading" class="state">加载中…</div>
      <button
        v-for="def in definitions"
        :key="def.id"
        class="template-item"
        :class="{ active: current?.id === def.id }"
        @click="selectDefinition(def)"
      >
        <span class="template-name">{{ def.name }}</span>
        <span class="template-meta">{{ def.graph.nodes?.length || 0 }} 节点 · v{{ def.version }}</span>
        <span class="chip" :class="def.status === 'published' ? 'chip-success' : 'chip-neutral'">
          {{ def.status === 'published' ? '已发布' : '草稿' }}
        </span>
      </button>
      <div v-if="!definitions.length" class="state">还没有模板</div>
    </aside>

    <section class="designer-main">
      <div class="card designer-toolbar">
        <div class="meta-fields">
          <input v-model="meta.name" class="name-input" :disabled="!canDesign" placeholder="流程名称 *" />
          <input v-model="meta.description" class="desc-input" :disabled="!canDesign" placeholder="描述（可选）" />
        </div>
        <div class="toolbar-actions">
          <span v-if="current?.status === 'published'" class="chip chip-success">已发布</span>
          <span v-else class="chip chip-neutral">草稿</span>
          <span v-if="isDirty" class="dirty">未保存</span>
          <button v-if="canDesign" class="btn btn-sm" @click="formModal = true">申请表单</button>
          <button v-if="canDesign" class="btn btn-sm" @click="autoLayout">自动布局</button>
          <button v-if="canDesign && current" class="btn btn-sm" @click="duplicateDefinition">复制</button>
          <button v-if="canDesign" class="btn btn-sm" :disabled="saving" @click="save()">保存</button>
          <button v-if="canDesign" class="btn btn-primary btn-sm" :disabled="saving" @click="save('published')">
            {{ saving ? '保存中…' : current?.status === 'published' ? '更新并发布' : '保存并发布' }}
          </button>
        </div>
      </div>

      <div v-if="error" class="alert">{{ error }}</div>

      <div class="designer-workspace">
        <div class="node-palette card">
          <div class="palette-title">节点库</div>
          <button
            v-for="item in nodeTypes"
            :key="item.type"
            class="palette-item"
            :disabled="!canDesign"
            draggable="true"
            @dragstart="($event as DragEvent).dataTransfer?.setData('application/x-ent-flow-node', item.type)"
            @click="addNode(item.type)"
          >
            <Icon :name="item.icon" :size="16" />
            <span><strong>{{ item.label }}</strong><small>{{ item.desc }}</small></span>
            <Icon name="plus" :size="13" />
          </button>
          <div class="palette-help">
            拖动右侧端口连线<br />右键打开快捷菜单<br />框选后可对齐 / 复制 / 删除
          </div>
        </div>

        <div
          ref="canvasRef"
          class="flow-canvas card"
          @pointerdown="startMarquee"
          @contextmenu="openCanvasMenu"
          @dragover.prevent
          @drop="addNode(($event as DragEvent).dataTransfer?.getData('application/x-ent-flow-node') as NodeKind, canvasPoint($event))"
        >
          <div class="canvas-controls">
            <button title="缩小" @click="zoom(-0.1)">−</button>
            <span>{{ Math.round(scale * 100) }}%</span>
            <button title="放大" @click="zoom(0.1)">+</button>
            <button title="100%" @click="zoomReset">1:1</button>
            <button title="适应画布" @click="fitGraph">适应</button>
          </div>
          <div class="flow-content" :style="contentStyle">
            <svg class="edge-layer" :width="CANVAS_WIDTH" :height="CANVAS_HEIGHT">
              <defs>
                <marker id="flow-arrow" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto">
                  <path d="M0,0 L9,4.5 L0,9 z" fill="var(--accent)" />
                </marker>
              </defs>
              <template v-for="(edge, index) in edges" :key="`${edge.source}-${edge.target}-${index}`">
                <path
                  :d="edgePath(edge)"
                  class="flow-edge"
                  :class="{ selected: selectedEdgeIndex === index }"
                  marker-end="url(#flow-arrow)"
                  @pointerdown.stop="selectEdge(index)"
                  @contextmenu="openEdgeMenu($event, index)"
                />
                <path
                  :d="edgePath(edge)"
                  class="edge-hit-area"
                  @pointerdown.stop="selectEdge(index)"
                  @contextmenu="openEdgeMenu($event, index)"
                />
              </template>
              <path v-if="connectDraft" :d="connectPath" class="connect-draft" />
            </svg>

            <div
              v-for="node in nodes"
              :key="node.id"
              class="flow-node"
              :class="[
                `type-${node.type}`,
                {
                  selected: selectedIds.includes(node.id),
                  primary: primarySelectedId === node.id,
                  'connect-hover': connectHoverId === node.id,
                  'link-source': linkSourceId === node.id,
                },
              ]"
              :style="{ left: `${node.x}px`, top: `${node.y}px`, width: `${nodeWidth(node)}px`, minHeight: `${nodeHeight(node)}px` }"
              @pointerdown="startDrag($event, node)"
              @contextmenu="openNodeMenu($event, node)"
            >
              <span v-if="node.type !== 'start'" class="port input-port" :class="{ active: connectHoverId === node.id }" title="输入端口" />
              <div class="node-top">
                <Icon :name="nodeTypes.find((item) => item.type === node.type)?.icon || (node.type === 'start' ? 'arrow-right' : 'check-circle')" :size="14" />
                <span class="node-type">{{ typeLabels[node.type] }}</span>
                <button v-if="node.type !== 'start' && canDesign" class="node-delete" title="删除节点" @click.stop="selectedIds = [node.id]; deleteSelection()">
                  <Icon name="x" :size="11" />
                </button>
              </div>
              <div class="node-title">{{ node.config.title || typeLabels[node.type] }}</div>
              <div v-if="node.config.apv_rel" class="node-sub">
                {{ node.config.apv_rel === 'and' ? '会签' : node.config.apv_rel === 'sequential' ? '依次' : '或签' }} ·
                {{ (node.config.assignee_ids || []).length ? `${node.config.assignee_ids?.length} 人` : '发起人' }}
              </div>
              <div v-else-if="node.type === 'condition'" class="node-sub">{{ node.config.branches?.length || 0 }} 个分支</div>
              <button
                v-if="node.type !== 'end' && canDesign"
                class="port output-port"
                title="拖动连线"
                @pointerdown="beginConnect($event, node)"
              />
            </div>
            <div v-if="marquee" class="selection-marquee" :style="marqueeStyle" />
          </div>

          <div class="minimap">
            <svg viewBox="0 0 160 100">
              <template v-for="(edge, index) in edges" :key="`mini-${index}`">
                <path :d="miniEdgePath(edge)" class="mini-edge" />
              </template>
              <template v-for="node in nodes" :key="`mini-${node.id}`">
                <rect
                  :x="miniPoint(node).x"
                  :y="miniPoint(node).y"
                  :width="Math.max(5, nodeWidth(node) / 10)"
                  :height="Math.max(4, nodeHeight(node) / 10)"
                  :fill="miniNodeColor(node.type)"
                  rx="1.5"
                />
              </template>
            </svg>
          </div>
        </div>

        <aside v-if="!hasMultipleSelection && selectedNode" class="card inspector">
          <div class="inspector-head">
            <div>
              <span class="chip chip-accent">{{ typeLabels[selectedNode.type] }}</span>
              <h3>{{ selectedNode.config.title || '节点属性' }}</h3>
            </div>
            <button v-if="selectedNode.type !== 'start' && canDesign" class="icon-btn danger-hover" title="删除节点" @click="deleteSelection">
              <Icon name="trash" :size="15" />
            </button>
          </div>
          <div class="inspector-body">
            <label class="field"><span>节点名称</span><input v-model="selectedNode.config.title" :disabled="!canDesign" /></label>

            <template v-if="selectedNode.type === 'approver' || selectedNode.type === 'handler'">
              <label class="field">
                <span>审批方式</span>
                <select v-model="selectedNode.config.apv_rel" :disabled="!canDesign">
                  <option value="or">或签（任一人通过）</option>
                  <option value="and">会签（全部通过）</option>
                  <option value="sequential">依次审批</option>
                </select>
              </label>
              <div class="field">
                <span>处理人（不选则默认发起人）</span>
                <div class="assignee-list">
                  <label v-for="user in users.filter((u) => u.is_active)" :key="user.id" class="assignee-item">
                    <input type="checkbox" :checked="selectedNode.config.assignee_ids?.includes(user.id)" :disabled="!canDesign" @change="toggleAssignee(user.id)" />
                    <span>{{ user.display_name }}</span>
                    <small>@{{ user.username }}</small>
                  </label>
                </div>
              </div>
            </template>

            <template v-if="selectedNode.type === 'condition'">
              <div class="field">
                <div class="section-row"><span>条件分支</span><button class="btn btn-sm" @click="addBranch">添加分支</button></div>
                <div v-for="(branch, index) in selectedNode.config.branches" :key="index" class="branch-card">
                  <div class="branch-head"><strong>分支 {{ index + 1 }}</strong><button class="icon-btn small" @click="removeBranch(index)"><Icon name="x" :size="13" /></button></div>
                  <div class="branch-expr">
                    <input v-model="branch.expr.field" placeholder="字段，如 form.amount" />
                    <select v-model="branch.expr.op"><option v-for="op in ops" :key="op.value" :value="op.value">{{ op.label }}</option></select>
                    <input v-model="branch.expr.value" placeholder="比较值" />
                  </div>
                  <label class="field"><span>优先级</span><input v-model.number="branch.priority" type="number" min="1" /></label>
                  <label class="field">
                    <span>目标节点</span>
                    <select v-model="branch.target">
                      <option value="">请选择</option>
                      <option v-for="target in nodeTargets(selectedNode.id)" :key="target.id" :value="target.id">{{ target.config.title }}（{{ target.id }}）</option>
                    </select>
                  </label>
                </div>
                <label class="field">
                  <span>默认分支目标（可选）</span>
                  <select v-model="selectedNode.config.default_target">
                    <option value="">不指定</option>
                    <option v-for="target in nodeTargets(selectedNode.id)" :key="target.id" :value="target.id">{{ target.config.title }}（{{ target.id }}）</option>
                  </select>
                </label>
              </div>
            </template>

            <template v-if="selectedNode.type !== 'condition' && selectedNode.type !== 'end'">
              <div class="field">
                <span>后续连线</span>
                <div v-for="edge in outgoing(selectedNode.id)" :key="`${edge.source}-${edge.target}`" class="edge-row">
                  <Icon name="arrow-right" :size="13" />
                  <span>{{ nodes.find((n) => n.id === edge.target)?.config.title || edge.target }}</span>
                  <button class="icon-btn small" title="删除连线" @click="removeOutgoing(edge)"><Icon name="x" :size="13" /></button>
                </div>
                <select class="add-edge" :disabled="!canDesign" @change="addEdgeFromInspector(($event.target as HTMLSelectElement).value); ($event.target as HTMLSelectElement).value = ''">
                  <option value="">+ 添加后续节点</option>
                  <option v-for="target in nodeTargets(selectedNode.id)" :key="target.id" :value="target.id">{{ target.config.title }}（{{ target.id }}）</option>
                </select>
              </div>
            </template>
          </div>
        </aside>
        <aside v-else-if="hasMultipleSelection" class="card inspector">
          <div class="inspector-head"><h3>已选择 {{ selectedIds.length }} 个节点</h3></div>
          <div class="inspector-body">
            <button class="btn btn-sm" @click="alignSelection('left')">左对齐</button>
            <button class="btn btn-sm" @click="alignSelection('top')">顶部对齐</button>
            <button class="btn btn-sm" @click="alignSelection('horizontal')">水平居中对齐</button>
            <button class="btn btn-sm" @click="alignSelection('vertical')">垂直居中对齐</button>
            <button class="btn btn-sm" @click="alignSelection('distribute-h')">水平等间距分布</button>
            <button class="btn btn-sm" @click="alignSelection('distribute-v')">垂直等间距分布</button>
            <button class="btn btn-sm" @click="copySelection">复制选中</button>
            <button class="btn btn-sm" @click="duplicateSelection">快速复制</button>
            <button class="btn btn-sm danger" @click="deleteSelection">删除选中</button>
          </div>
        </aside>
        <aside v-else class="card inspector"><div class="state">点击节点编辑属性；框选多个节点可批量对齐</div></aside>
      </div>
    </section>

    <div v-if="contextMenu" class="context-menu" :style="{ left: `${contextMenu.x}px`, top: `${contextMenu.y}px` }" @pointerdown.stop>
      <template v-if="contextMenu.kind === 'node'">
        <button @click="beginConnectFromMenu"><Icon name="git-branch" :size="14" />从该节点连线</button>
        <button @click="duplicateSelection"><Icon name="copy" :size="14" />复制节点 <kbd>Ctrl+D</kbd></button>
        <button @click="copySelection"><Icon name="clipboard-check" :size="14" />复制到剪贴板 <kbd>Ctrl+C</kbd></button>
        <div class="menu-separator" />
        <button class="danger" @click="deleteSelection"><Icon name="trash" :size="14" />删除节点 <kbd>Delete</kbd></button>
      </template>
      <template v-else-if="contextMenu.kind === 'edge'">
        <button class="danger" @click="deleteEdge(contextMenu.edgeIndex ?? -1)"><Icon name="trash" :size="14" />删除连线</button>
      </template>
      <template v-else>
        <button v-for="item in nodeTypes" :key="item.type" @click="addNode(item.type, lastCanvasPoint)">
          <Icon :name="item.icon" :size="14" />添加{{ item.label }}节点
        </button>
        <div class="menu-separator" />
        <button :disabled="!clipboard" @click="pasteClipboard"><Icon name="clipboard-check" :size="14" />粘贴 <kbd>Ctrl+V</kbd></button>
        <button @click="selectedIds = nodes.map((n) => n.id)"><Icon name="check-circle" :size="14" />全选 <kbd>Ctrl+A</kbd></button>
        <button @click="autoLayout"><Icon name="layout-grid" :size="14" />自动布局</button>
        <button @click="fitGraph(); contextMenu = null"><Icon name="search" :size="14" />适应画布</button>
      </template>
    </div>

    <Teleport to="body">
      <div v-if="formModal" class="modal-backdrop" @mousedown.self="formModal = false">
        <div class="modal">
          <div class="modal-head">
            <h2>申请表单字段</h2>
            <button class="icon-btn" @click="formModal = false"><Icon name="x" :size="16" /></button>
          </div>
          <div class="modal-body">
            <p class="form-help">发起申请时按这些字段渲染表单，条件分支可通过 form.字段标识 引用。</p>
            <div v-for="(field, index) in formFields" :key="`${field.key}-${index}`" class="form-field-row">
              <div class="form-field-main">
                <input v-model="field.label" placeholder="显示名" />
                <input v-model="field.key" placeholder="标识" />
                <select v-model="field.type">
                  <option value="text">单行文本</option><option value="textarea">多行文本</option>
                  <option value="number">数字</option><option value="date">日期</option>
                  <option value="datetime">日期时间</option><option value="select">下拉选择</option><option value="boolean">是 / 否</option>
                </select>
              </div>
              <label class="check"><input v-model="field.required" type="checkbox" />必填</label>
              <button class="icon-btn small" @click="moveFormField(index, -1)">↑</button>
              <button class="icon-btn small" @click="moveFormField(index, 1)">↓</button>
              <button class="icon-btn small danger-hover" @click="removeFormField(index)"><Icon name="x" :size="14" /></button>
            </div>
            <div class="form-draft">
              <input v-model="formDraft.label" placeholder="显示名，如：报销金额" />
              <input v-model="formDraft.key" placeholder="标识，如：amount" />
              <select v-model="formDraft.type">
                <option value="text">单行文本</option><option value="textarea">多行文本</option>
                <option value="number">数字</option><option value="date">日期</option>
                <option value="datetime">日期时间</option><option value="select">下拉选择</option><option value="boolean">是 / 否</option>
              </select>
              <label class="check"><input v-model="formDraft.required" type="checkbox" />必填</label>
              <input
                v-if="formDraft.type === 'select'"
                :value="(formDraft.options || []).join(',')"
                placeholder="选项，逗号分隔"
                @input="formDraft.options = ($event.target as HTMLInputElement).value.split(',').map((s) => s.trim()).filter(Boolean)"
              />
              <button class="btn btn-sm" @click="addFormField">添加字段</button>
            </div>
          </div>
          <div class="modal-foot">
            <span class="faint">{{ formFields.length }} 个字段</span>
            <button class="btn btn-primary" @click="formModal = false">完成</button>
          </div>
        </div>
      </div>
    </Teleport>

    <Transition name="toast"><div v-if="toast" class="toast">{{ toast }}</div></Transition>
  </div>
</template>

<style scoped>
.advanced-designer { display: grid; grid-template-columns: 220px minmax(0, 1fr); gap: 14px; height: 100%; min-height: 0; }
.template-sidebar { position: relative; padding: 10px 8px; overflow-y: auto; }
.template-head { display: flex; align-items: center; justify-content: space-between; padding: 4px 6px 8px; }
.template-tools { position: absolute; top: 40px; right: 12px; display: flex; gap: 2px; }
.template-tools .icon-btn { width: 24px; height: 24px; color: var(--text-tertiary); font-size: 16px; }
.template-tools .icon-btn:disabled { opacity: 0.3; }
.template-item { display: flex; flex-direction: column; align-items: flex-start; gap: 3px; width: 100%; border: 0; border-radius: var(--radius-md); background: transparent; padding: 10px; text-align: left; color: var(--text-secondary); }
.template-item:hover { background: var(--bg-hover); }
.template-item.active { background: var(--accent-soft); color: var(--accent); }
.template-name { font-weight: 600; }
.template-meta { color: var(--text-tertiary); font-size: var(--text-xs); }
.template-item .chip { margin-top: 4px; }
.designer-main { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.designer-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 14px; }
.meta-fields { display: flex; flex: 1; gap: 10px; min-width: 0; }
.meta-fields input { border: 0; border-bottom: 1px solid var(--border); background: transparent; padding: 6px 2px; color: var(--text-primary); outline: none; }
.name-input { width: 220px; font-weight: 650; }
.desc-input { flex: 1; min-width: 100px; color: var(--text-secondary) !important; }
.toolbar-actions { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.dirty { color: var(--warning); font-size: var(--text-xs); }
.alert { padding: 9px 12px; border-radius: var(--radius-md); background: var(--danger-soft); color: var(--danger); }
.designer-workspace { display: grid; grid-template-columns: 164px minmax(400px, 1fr) 280px; gap: 12px; min-height: 600px; }
.node-palette { padding: 12px 8px; }
.palette-title { padding: 0 6px 8px; color: var(--text-secondary); font-size: var(--text-sm); font-weight: 600; }
.palette-item { display: flex; align-items: center; gap: 7px; width: 100%; border: 1px solid transparent; border-radius: var(--radius-md); background: transparent; padding: 9px 7px; text-align: left; color: var(--text-secondary); cursor: grab; }
.palette-item:hover { border-color: var(--border); background: var(--bg-hover); color: var(--accent); }
.palette-item span { display: flex; flex: 1; flex-direction: column; }
.palette-item small { color: var(--text-tertiary); font-size: 10px; }
.palette-help { margin-top: 16px; padding: 0 6px; color: var(--text-tertiary); font-size: 11px; line-height: 1.8; }
.flow-canvas { position: relative; min-height: 600px; overflow: hidden; background-image: radial-gradient(var(--border) 0.65px, transparent 0.65px); background-size: 20px 20px; }
.flow-content { position: absolute; inset: 0; }
.canvas-controls { position: absolute; z-index: 5; top: 10px; right: 10px; display: flex; align-items: center; gap: 3px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); padding: 3px; box-shadow: var(--shadow-sm); font-size: 11px; }
.canvas-controls button { border: 0; border-radius: var(--radius-sm); background: transparent; padding: 3px 7px; color: var(--text-secondary); }
.canvas-controls button:hover { background: var(--bg-hover); color: var(--accent); }
.canvas-controls span { min-width: 34px; text-align: center; color: var(--text-tertiary); }
.edge-layer { position: absolute; inset: 0; overflow: visible; }
.flow-edge { fill: none; stroke: var(--accent); stroke-width: 1.8; pointer-events: stroke; cursor: pointer; }
.flow-edge.selected { stroke-width: 3.5; filter: drop-shadow(0 0 3px var(--accent)); }
.edge-hit-area { fill: none; stroke: transparent; stroke-width: 14; pointer-events: stroke; cursor: context-menu; }
.connect-draft { fill: none; stroke: var(--accent); stroke-width: 2; stroke-dasharray: 6 5; pointer-events: none; }
.flow-node { position: absolute; z-index: 2; border: 1px solid var(--border); border-radius: 12px; background: var(--bg-surface); padding: 9px 12px; box-shadow: var(--shadow-sm); cursor: grab; user-select: none; touch-action: none; transition: box-shadow 120ms ease, border-color 120ms ease; }
.flow-node:active { cursor: grabbing; }
.flow-node.selected { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-soft); }
.flow-node.primary { box-shadow: 0 0 0 2px var(--accent-soft), 0 4px 14px rgb(37 99 235 / 12%); }
.flow-node.connect-hover { border-color: var(--success); box-shadow: 0 0 0 3px var(--success-soft); }
.flow-node.link-source { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.flow-node.type-start { border-radius: 999px; border-color: var(--success); background: var(--success-soft); }
.flow-node.type-end { border-radius: 999px; border-color: var(--danger); background: var(--danger-soft); }
.flow-node.type-condition { border: 0; border-radius: 0; background: transparent; box-shadow: none; clip-path: polygon(50% 0, 100% 50%, 50% 100%, 0 50%); background-color: var(--warning-soft); padding-top: 18px; padding-bottom: 18px; }
.flow-node.type-condition.selected, .flow-node.type-condition.primary { border: 0; box-shadow: none; filter: drop-shadow(0 0 4px var(--accent)); }
.flow-node.type-handler { border-radius: 12px 28px 12px 28px; }
.flow-node.type-cc { border-radius: 999px; }
.node-top { display: flex; align-items: center; gap: 5px; color: var(--text-tertiary); }
.node-type { flex: 1; font-size: 10px; }
.type-start .node-top { color: var(--success); }
.type-end .node-top { color: var(--danger); }
.type-condition .node-top { color: var(--warning); justify-content: center; }
.node-title { margin-top: 5px; font-size: var(--text-sm); font-weight: 650; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.type-condition .node-title, .type-condition .node-sub { text-align: center; }
.node-sub { margin-top: 3px; color: var(--text-tertiary); font-size: 10px; }
.node-delete { border: 0; background: transparent; color: var(--text-tertiary); padding: 0; }
.node-delete:hover { color: var(--danger); }
.port { position: absolute; z-index: 4; width: 12px; height: 12px; border: 2px solid var(--bg-surface); border-radius: 50%; background: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
.input-port { left: -6px; top: calc(50% - 6px); }
.output-port { right: -6px; top: calc(50% - 6px); padding: 0; cursor: crosshair; }
.output-port:hover, .input-port.active { width: 16px; height: 16px; background: var(--success); box-shadow: 0 0 0 3px var(--success-soft); }
.selection-marquee { position: absolute; z-index: 4; border: 1px dashed var(--accent); background: var(--accent-soft); pointer-events: none; }
.minimap { position: absolute; z-index: 5; bottom: 12px; left: 12px; width: 160px; height: 100px; border: 1px solid var(--border); border-radius: var(--radius-md); background: color-mix(in srgb, var(--bg-surface) 88%, transparent); padding: 4px; box-shadow: var(--shadow-sm); }
.minimap svg { width: 100%; height: 100%; }
.mini-edge { fill: none; stroke: var(--text-tertiary); stroke-width: 0.7; }
.inspector { overflow-y: auto; }
.inspector-head { display: flex; align-items: flex-start; justify-content: space-between; padding: 14px 14px 10px; border-bottom: 1px solid var(--border-subtle); }
.inspector-head h3 { margin: 7px 0 0; font-size: var(--text-base); }
.inspector-body { display: flex; flex-direction: column; gap: 12px; padding: 14px; }
.field { display: flex; flex-direction: column; gap: 6px; color: var(--text-secondary); font-size: var(--text-sm); }
.field > span { font-weight: 550; }
.field input, .field select { width: 100%; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg-surface); padding: 7px 9px; color: var(--text-primary); font-size: var(--text-sm); }
.assignee-list { max-height: 180px; overflow-y: auto; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); padding: 4px; }
.assignee-item { display: flex; align-items: center; gap: 6px; padding: 6px; font-size: var(--text-sm); }
.assignee-item small { color: var(--text-tertiary); }
.section-row { display: flex; align-items: center; justify-content: space-between; }
.branch-card { display: flex; flex-direction: column; gap: 7px; border: 1px solid var(--border-subtle); border-radius: var(--radius-md); background: var(--bg-subtle); padding: 9px; }
.branch-head { display: flex; align-items: center; justify-content: space-between; }
.branch-expr { display: grid; grid-template-columns: 1.3fr 0.8fr 0.8fr; gap: 4px; }
.branch-expr input, .branch-expr select { min-width: 0; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--bg-surface); padding: 5px; color: var(--text-primary); font-size: 11px; }
.edge-row { display: flex; align-items: center; gap: 5px; padding: 4px 0; }
.edge-row span { flex: 1; }
.add-edge { margin-top: 5px; }
.context-menu { position: fixed; z-index: 100; width: 198px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-surface); padding: 5px; box-shadow: var(--shadow-lg); }
.context-menu button { display: flex; align-items: center; gap: 8px; width: 100%; border: 0; border-radius: var(--radius-md); background: transparent; padding: 8px 9px; text-align: left; color: var(--text-primary); font-size: var(--text-sm); }
.context-menu button:hover { background: var(--accent-soft); color: var(--accent); }
.context-menu button:disabled { opacity: 0.4; }
.context-menu .danger { color: var(--danger); }
.context-menu kbd { margin-left: auto; color: var(--text-tertiary); font-size: 10px; font-family: inherit; }
.menu-separator { height: 1px; margin: 4px 5px; background: var(--border-subtle); }
.state { padding: 32px 12px; text-align: center; color: var(--text-tertiary); }
.danger { color: var(--danger); }
.danger-hover:hover { color: var(--danger); }
.icon-btn.small { width: 24px; height: 24px; }
.modal-backdrop { position: fixed; inset: 0; z-index: 80; display: grid; place-items: center; padding: 20px; background: rgb(0 0 0 / 35%); }
.modal { width: min(700px, 100%); max-height: 85vh; overflow-y: auto; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg-surface); box-shadow: var(--shadow-lg); }
.modal-head, .modal-foot { display: flex; align-items: center; justify-content: space-between; padding: 14px 18px; }
.modal-head { border-bottom: 1px solid var(--border-subtle); }
.modal-head h2 { margin: 0; font-size: var(--text-lg); }
.modal-body { display: flex; flex-direction: column; gap: 10px; padding: 16px 18px; }
.modal-foot { border-top: 1px solid var(--border-subtle); }
.form-help { margin: 0; color: var(--text-secondary); font-size: var(--text-sm); }
.form-field-row { display: flex; align-items: center; gap: 6px; border-bottom: 1px solid var(--border-subtle); padding: 6px 0; }
.form-field-main { display: grid; flex: 1; grid-template-columns: 1.2fr 1fr 130px; gap: 6px; }
.form-field-main input, .form-field-main select, .form-draft input, .form-draft select { min-width: 0; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--bg-surface); padding: 6px 8px; color: var(--text-primary); }
.form-draft { display: grid; grid-template-columns: 1.2fr 1fr 130px auto; gap: 6px; border-top: 1px dashed var(--border); padding-top: 12px; }
.form-draft > input:last-of-type, .form-draft > button { grid-column: 1 / -1; }
.check { display: inline-flex; align-items: center; gap: 5px; color: var(--text-secondary); font-size: var(--text-sm); white-space: nowrap; }
.toast { position: fixed; z-index: 110; bottom: 24px; left: 50%; transform: translateX(-50%); border-radius: var(--radius-full); background: var(--text-primary); padding: 8px 18px; color: var(--bg-surface); box-shadow: var(--shadow-md); }
@media (max-width: 1400px) { .designer-workspace { grid-template-columns: 150px minmax(360px, 1fr) 250px; } }
@media (max-width: 1100px) { .advanced-designer { grid-template-columns: 180px minmax(0, 1fr); } .designer-workspace { grid-template-columns: minmax(360px, 1fr) 250px; } .node-palette { display: none; } }
</style>
