import { apiRequest } from './client'
import type {
  AIStatusOut,
  AnalysisOut,
  DashboardOut,
  DashboardRange,
  ExecuteRequestIn,
  ExecuteResponseOut,
  GenerateTestsOut,
  HistoryDetailOut,
  HistoryPageOut,
  HistoryQuery,
  RunOut,
  RunTestsIn,
  SettingsOut,
  SettingsUpdateIn,
  TestCaseOut,
  TestCaseUpdateIn,
} from './types'


export const executeRequest = (body: ExecuteRequestIn) =>
  apiRequest<ExecuteResponseOut>('/requests/execute', { method: 'POST', body })

export const listHistory = (query: HistoryQuery, signal?: AbortSignal) =>
  apiRequest<HistoryPageOut>('/requests', { query: { ...query }, signal })

export const getHistoryEntry = (id: number) => apiRequest<HistoryDetailOut>(`/requests/${id}`)

export const deleteHistoryEntry = (id: number) => apiRequest<void>(`/requests/${id}`, { method: 'DELETE' })

export const clearHistory = () =>
  apiRequest<{ deleted: number }>('/requests', { method: 'DELETE', query: { confirm: true } })


export const listTests = (requestId?: number) =>
  apiRequest<TestCaseOut[]>('/tests', { query: { request_id: requestId } })

export const updateTest = (id: number, change: TestCaseUpdateIn) =>
  apiRequest<TestCaseOut>(`/tests/${id}`, { method: 'PATCH', body: change })

export const approveTest = (id: number, confirmWrite = false) =>
  apiRequest<TestCaseOut>(`/tests/${id}/approve`, { method: 'POST', body: { confirm_write: confirmWrite } })

export const rejectTest = (id: number) => apiRequest<TestCaseOut>(`/tests/${id}/reject`, { method: 'POST' })

export const deleteTest = (id: number) => apiRequest<void>(`/tests/${id}`, { method: 'DELETE' })

export const runTests = (body: RunTestsIn) => apiRequest<RunOut>('/tests/run', { method: 'POST', body })


export const generateTests = (requestId: number) =>
  apiRequest<GenerateTestsOut>('/tests/generate', { method: 'POST', body: { request_id: requestId } })

export const analyzeResult = (resultId: number) =>
  apiRequest<AnalysisOut>(`/results/${resultId}/analyze`, { method: 'POST' })

export const getAiStatus = (check = false) => apiRequest<AIStatusOut>('/ai/status', { query: { check: check || undefined } })


export const getDashboard = (range: DashboardRange, utcOffsetMinutes: number, signal?: AbortSignal) =>
  apiRequest<DashboardOut>('/dashboard/stats', { query: { range, utc_offset_minutes: utcOffsetMinutes }, signal })

export const getSettings = () => apiRequest<SettingsOut>('/settings')

export const updateSettings = (change: SettingsUpdateIn) => apiRequest<SettingsOut>('/settings', { method: 'PUT', body: change })
