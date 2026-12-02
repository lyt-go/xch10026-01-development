/** 补录工作单场景接口封装：回次缺口台账、工单状态机、更正、放行与原终孔申请。 */
import { request } from './client'

export type ScenarioResult = {
  ok: boolean
  message?: string
  code?: string
  [key: string]: unknown
}

async function readJson<T>(response: Response): Promise<T> {
  const text = await response.text()
  const data = text ? (JSON.parse(text) as T) : ({} as T)
  if (!response.ok) {
    const detail = (data as { detail?: string }).detail
    throw new Error(detail || `接口返回 ${response.status}`)
  }
  return data
}

export async function scenarioGet<T = any>(path: string): Promise<T> {
  return readJson<T>(await request(path))
}

export async function scenarioPost<T = any>(path: string, body: Record<string, unknown> = {}): Promise<T> {
  return readJson<T>(
    await request(path, { method: 'POST', body: JSON.stringify(body) }),
  )
}

export const scenarioApi = {
  materials: (boreholeId: string) =>
    scenarioGet<any>(`/api/supplement/boreholes/${encodeURIComponent(boreholeId)}/materials`),
  originalOrder: (logId: number | string) =>
    scenarioGet<any>(`/api/supplement/drilling-logs/${logId}/original-order`),
  state: () => scenarioGet<any>('/api/supplement/scenario/state'),
  reset: () => scenarioPost<any>('/api/supplement/scenario/reset'),
  orderDetail: (orderId: number | string) =>
    scenarioGet<any>(`/api/supplement/orders/${orderId}`),
  dispatch: (payload: Record<string, unknown>) =>
    scenarioPost<ScenarioResult>('/api/supplement/orders/dispatch', payload),
  act: (orderId: number | string, action: string, payload: Record<string, unknown> = {}) =>
    scenarioPost<ScenarioResult>(`/api/supplement/orders/${orderId}/${action}`, payload),
  approveCorrection: (correctionId: number | string, payload: Record<string, unknown> = {}) =>
    scenarioPost<ScenarioResult>(`/api/supplement/corrections/${correctionId}/approve`, payload),
  deliverRelease: (releaseId: number | string) =>
    scenarioPost<ScenarioResult>(`/api/supplement/releases/${releaseId}/deliver`, {}),
  deliverAll: (boreholeId?: string) =>
    scenarioPost<ScenarioResult>('/api/supplement/releases/deliver-all', { 钻孔编号: boreholeId }),
  finalHole: (boreholeId: string, payload: Record<string, unknown>) =>
    scenarioPost<ScenarioResult & { receipt?: any; blocked_runs?: any[]; replayed?: boolean }>(
      `/api/borehole/${encodeURIComponent(boreholeId)}/final-hole`,
      payload,
    ),
}
