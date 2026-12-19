import type { AxiosResponse } from 'axios'
import { http } from './http'
import type {
  DeletionResult,
  ExpiryLot,
  InitialStockCreate,
  InboundDetail,
  IssueCreate,
  IssuePreview,
  IssueQuery,
  IssueRecord,
  IssueUpdate,
  LedgerFilters,
  LedgerEntry,
  LedgerQuery,
  LotDetail,
  ReturnCreate,
  ReturnOrder,
  ReturnUpdate,
  StockLot,
  StockLotQuery,
  StockPackage,
  StockPackageQuery,
  StockSummary,
  StockSummaryQuery,
  SystemConfig,
  UserCreate,
  UserRecord,
  UserUpdate,
} from '../types/api'

export async function previewIssue(material_id: number, requested_weight: string, issued_at: string | null): Promise<IssuePreview> {
  const response = await http.post<IssuePreview>('/api/issues/preview', { material_id, requested_weight, issued_at })
  return response.data
}

export async function fetchIssues(params: IssueQuery = {}): Promise<IssueRecord[]> {
  const response = await http.get<IssueRecord[]>('/api/issues', { params })
  return response.data
}

export async function fetchIssue(id: number): Promise<IssueRecord> {
  const response = await http.get<IssueRecord>(`/api/issues/${id}`)
  return response.data
}

export async function createIssue(payload: IssueCreate): Promise<IssueRecord> {
  const response = await http.post<IssueRecord>('/api/issues', payload)
  return response.data
}

export async function returnIssue(id: number, payload: ReturnCreate): Promise<IssueRecord> {
  const response = await http.post<IssueRecord>(`/api/issues/${id}/return`, payload)
  return response.data
}

export async function updateIssue(id: number, payload: IssueUpdate): Promise<IssueRecord> {
  const response = await http.patch<IssueRecord>(`/api/issues/${id}`, payload)
  return response.data
}

export async function deleteIssue(id: number): Promise<DeletionResult> {
  const response = await http.delete<DeletionResult>(`/api/issues/${id}`)
  return response.data
}

export async function fetchReturns(params: { pending_reentry?: boolean; material_id?: number; limit?: number } = {}): Promise<ReturnOrder[]> {
  const response = await http.get<ReturnOrder[]>('/api/returns', { params })
  return response.data
}

export async function updateReturn(id: number, payload: ReturnUpdate): Promise<IssueRecord> {
  const response = await http.patch<IssueRecord>(`/api/returns/${id}`, payload)
  return response.data
}

export async function deleteReturn(id: number): Promise<DeletionResult> {
  const response = await http.delete<DeletionResult>(`/api/returns/${id}`)
  return response.data
}

export async function fetchStockSummary(params: StockSummaryQuery = {}): Promise<StockSummary[]> {
  const response = await http.get<StockSummary[]>('/api/stocks/summary', { params })
  return response.data
}

export async function fetchStockLots(params: StockLotQuery = {}): Promise<StockLot[]> {
  const response = await http.get<StockLot[]>('/api/stocks/lots', { params })
  return response.data
}

export async function fetchStockPackages(params: StockPackageQuery = {}): Promise<StockPackage[]> {
  const response = await http.get<StockPackage[]>('/api/stocks/packages', { params })
  return response.data
}

export async function fetchLedger(params: LedgerQuery = {}): Promise<LedgerEntry[]> {
  const response = await http.get<LedgerEntry[]>('/api/ledger', { params })
  return response.data
}

export async function fetchTransactionVersions(requestId: string): Promise<LedgerEntry[]> {
  const response = await http.get<LedgerEntry[]>(`/api/ledger/transactions/${encodeURIComponent(requestId)}/versions`)
  return response.data
}

export async function exportLedger(params: LedgerFilters = {}): Promise<AxiosResponse<Blob>> {
  return http.get<Blob>('/api/ledger/export', { params, responseType: 'blob' })
}

export async function fetchExpiryLots(): Promise<ExpiryLot[]> {
  const response = await http.get<ExpiryLot[]>('/api/expiry')
  return response.data
}

export async function expireLot(lotId: number, payload: { request_id: string; expired_at: string | null; remark: string | null }): Promise<LotDetail> {
  const response = await http.post<LotDetail>(`/api/lots/${lotId}/expire`, payload)
  return response.data
}

export async function updateConfig(key: string, value: string): Promise<SystemConfig> {
  const response = await http.patch<SystemConfig>(`/api/configs/${key}`, { value })
  return response.data
}

export async function fetchUsers(is_active?: boolean): Promise<UserRecord[]> {
  const response = await http.get<UserRecord[]>('/api/users', { params: { is_active, limit: 200 } })
  return response.data
}

export async function createUser(payload: UserCreate): Promise<UserRecord> {
  const response = await http.post<UserRecord>('/api/users', payload)
  return response.data
}

export async function updateUser(id: number, payload: UserUpdate): Promise<UserRecord> {
  const response = await http.patch<UserRecord>(`/api/users/${id}`, payload)
  return response.data
}

export async function resetUserPassword(id: number, new_password: string): Promise<UserRecord> {
  const response = await http.post<UserRecord>(`/api/users/${id}/reset-password`, { new_password })
  return response.data
}

export async function createInitialStock(payload: InitialStockCreate): Promise<InboundDetail> {
  const response = await http.post<InboundDetail>('/api/initial-stocks', payload)
  return response.data
}
