/** 修复接收工作台与修复工序接单接口封装。 */
import { request } from './client'

export type ApiResult = Record<string, any>

async function call<T = ApiResult>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  let data: any = null
  try {
    data = await response.json()
  } catch {
    data = {}
  }
  if (!response.ok && data?.ok !== false) {
    throw new Error(`接口返回 ${response.status}，数据未更新`)
  }
  return data as T
}

function postJson(path: string, body: Record<string, unknown>): Promise<ApiResult> {
  return call(path, { method: 'POST', body: JSON.stringify(body) })
}

export interface WorkbenchGroup {
  古籍编号: string
  损坏种类: string
  损坏类型: string
  page_count: number
  pages: Array<{
    page: number | string
    label: string
    state: string
    active_basis: boolean
    occupied: boolean
    sources: Array<Record<string, any>>
    tasks: Array<Record<string, any>>
  }>
  pending_pages: Array<number | string>
  occupied_pages: Array<number | string>
  reports: Array<Record<string, any>>
  items: Array<Record<string, any>>
}

export interface Workbench {
  ok: boolean
  books: string[]
  groups: WorkbenchGroup[]
  orders: Array<Record<string, any>>
  claim_list: Array<Record<string, any>>
  summary: Record<string, number>
  claim_list_path: string
}

export interface TaskListResult {
  ok: boolean
  items: Array<Record<string, any>>
  total: number
}

export const intakeApi = {
  workbench(book?: string, kind?: string): Promise<Workbench> {
    const query = new URLSearchParams()
    if (book) query.set('古籍编号', book)
    if (kind) query.set('损坏类型', kind)
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return call<Workbench>(`/api/intake/workbench${suffix}`)
  },

  confirmedDamage(book?: string): Promise<{ ok: boolean; items: Array<Record<string, any>> }> {
    const suffix = book ? `?古籍编号=${encodeURIComponent(book)}` : ''
    return call(`/api/damage/confirmed${suffix}`)
  },

  createOrder(payload: Record<string, unknown>): Promise<ApiResult> {
    return postJson('/api/intake/orders', payload)
  },

  listOrders(params: Record<string, string> = {}): Promise<{ ok: boolean; items: any[]; total: number }> {
    const query = new URLSearchParams(params).toString()
    return call(`/api/intake/orders${query ? `?${query}` : ''}`)
  },

  orderDetail(ref: number | string): Promise<ApiResult> {
    return call(`/api/intake/orders/${ref}`)
  },

  dispatchOrder(orderId: number | string): Promise<ApiResult> {
    return postJson(`/api/intake/orders/${orderId}/dispatch`, {})
  },

  orderAction(orderId: number | string, action: string, extra: Record<string, unknown> = {}): Promise<ApiResult> {
    return postJson(`/api/intake/orders/${orderId}/actions`, { action, ...extra })
  },

  listTasks(params: Record<string, string> = {}): Promise<TaskListResult> {
    const query = new URLSearchParams({ size: '200', ...params }).toString()
    return call(`/api/repair-tasks?${query}`)
  },

  claimList(book?: string): Promise<{ ok: boolean; claim_list: any[] }> {
    const suffix = book ? `?古籍编号=${encodeURIComponent(book)}` : ''
    return call(`/api/repair-tasks/claim-list${suffix}`)
  },

  taskDetail(taskId: number | string): Promise<ApiResult> {
    return call(`/api/repair-tasks/${taskId}`)
  },

  taskEvents(taskId: number | string): Promise<ApiResult> {
    return call(`/api/repair-tasks/${taskId}/events`)
  },

  claimTask(taskId: number | string, master: string): Promise<ApiResult> {
    return postJson(`/api/repair-tasks/${taskId}/claim`, { 修复师: master })
  },

  startTask(taskId: number | string, payload: Record<string, unknown>): Promise<ApiResult> {
    return postJson(`/api/repair-tasks/${taskId}/start`, payload)
  },

  registerResult(taskId: number | string, payload: Record<string, unknown>): Promise<ApiResult> {
    return postJson(`/api/repair-tasks/${taskId}/results`, payload)
  },

  reinspect(taskId: number | string, payload: Record<string, unknown>): Promise<ApiResult> {
    return postJson(`/api/repair-tasks/${taskId}/reinspect`, payload)
  },

  taskAction(taskId: number | string, action: string, extra: Record<string, unknown> = {}): Promise<ApiResult> {
    return postJson(`/api/repair-tasks/${taskId}/actions`, { action, ...extra })
  },

  withdrawDamage(damageId: number | string): Promise<ApiResult> {
    return postJson(`/api/damage/${damageId}/actions`, { action: '撤回记录' })
  },

  loadDemo(reset = false): Promise<ApiResult> {
    return postJson('/api/intake/demo-scenario', { reset })
  },
}
