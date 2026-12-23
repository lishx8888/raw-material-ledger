import type { AxiosResponse } from 'axios'
import { http } from './http'
import type {
  BatchReturnCreate,
  BatchReturnResponse,
  BulkImportCommitResponse,
  BulkImportOperation,
  BulkImportPreviewResponse,
  DeletionResult,
  ExpiryLot,
  InitialStockCreate,
  InboundDetail,
  IssuablePackage,
  IssueCreate,
  IssueMaterialScope,
  IssuePickingListResponse,
  IssuePreview,
  IssueQuery,
  IssueRecord,
  IssueUpdate,
  LedgerFilters,
  LatestLedgerMaterial,
  LedgerEntry,
  LedgerQuery,
  LotDetail,
  OperatorPayload,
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

export async function batchReturnIssues(payload: BatchReturnCreate): Promise<BatchReturnResponse> {
  const response = await http.post<BatchReturnResponse>('/api/returns/batch', payload, { timeout: 120000 })
  return response.data
}

export async function fetchIssuePickingList(orderIds: number[]): Promise<IssuePickingListResponse> {
  const response = await http.post<IssuePickingListResponse>('/api/issues/picking-list', { order_ids: orderIds }, { timeout: 60000 })
  return response.data
}

export async function exportIssuePickingList(orderIds: number[]): Promise<AxiosResponse<Blob>> {
  return http.post<Blob>('/api/issues/picking-list/export', { order_ids: orderIds }, { responseType: 'blob', timeout: 60000 })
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

export async function fetchIssuablePackages(): Promise<IssuablePackage[]> {
  const response = await http.get<IssuablePackage[]>('/api/stocks/issuable-packages')
  return response.data
}

export async function fetchStockLots(params: StockLotQuery = {}): Promise<StockLot[]> {
  const response = await http.get<StockLot[]>('/api/stocks/lots', { params })
  return response.data
}

export async function deleteLot(id: number): Promise<{ message: string }> {
  const response = await http.delete<{ message: string }>(`/api/lots/${id}`)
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

export async function fetchLatestLedgerMaterial(
  materialScope?: IssueMaterialScope,
): Promise<LatestLedgerMaterial | null> {
  const response = await http.get<LatestLedgerMaterial | null>('/api/ledger/latest-material', {
    params: materialScope ? { material_scope: materialScope } : undefined,
  })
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

export async function expireLot(lotId: number, payload: OperatorPayload & { request_id: string; expired_at: string | null; remark: string | null }): Promise<LotDetail> {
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

export async function downloadBulkImportTemplate(operation: BulkImportOperation): Promise<AxiosResponse<Blob>> {
  return http.get<Blob>('/api/bulk-imports/templates/' + operation, { responseType: 'blob' })
}

export async function previewBulkImport(operation: BulkImportOperation, file: File): Promise<BulkImportPreviewResponse> {
  const form = new FormData()
  form.append('file', file)
  const response = await http.post<BulkImportPreviewResponse>('/api/bulk-imports/' + operation + '/preview', form, { timeout: 120000 })
  return response.data
}

export async function commitBulkImport(operation: BulkImportOperation, file: File, batchId: string): Promise<BulkImportCommitResponse> {
  const form = new FormData()
  form.append('file', file)
  form.append('batch_id', batchId)
  const response = await http.post<BulkImportCommitResponse>('/api/bulk-imports/' + operation + '/commit', form, { timeout: 120000 })
  return response.data
}
