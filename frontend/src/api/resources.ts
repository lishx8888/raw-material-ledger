import type { AxiosResponse } from 'axios'
import { http } from './http'
import type {
  BatchSampleCreate,
  BatchSampleResponse,
  DashboardData,
  DeletionResult,
  EffectiveOperationDefault,
  Employee,
  EmployeeCreate,
  EmployeeUpdate,
  InboundCreate,
  InboundDetail,
  InboundListItem,
  InboundQuery,
  InboundUpdate,
  LotDetail,
  Material,
  MaterialCategory,
  MaterialCreate,
  MaterialUpdate,
  OperationDefaultItem,
  OperationDefaultsUpdate,
  OperationType,
  SampleCreate,
  SampleRecordItem,
  SampleUpdate,
  Supplier,
  SupplierCategory,
  SupplierCreate,
  SupplierUpdate,
  SystemConfig,
} from '../types/api'

export async function fetchDashboard(): Promise<DashboardData> {
  const response = await http.get<DashboardData>('/api/dashboard')
  return response.data
}

export async function fetchMaterials(params: {
  keyword?: string
  material_category?: MaterialCategory
  is_active?: boolean
  limit?: number
  offset?: number
} = {}): Promise<Material[]> {
  const response = await http.get<Material[]>('/api/materials', { params })
  return response.data
}

export async function createMaterial(payload: MaterialCreate): Promise<Material> {
  const response = await http.post<Material>('/api/materials', payload)
  return response.data
}

export async function updateMaterial(id: number, payload: MaterialUpdate): Promise<Material> {
  const response = await http.patch<Material>(`/api/materials/${id}`, payload)
  return response.data
}

export async function deleteMaterial(id: number): Promise<{ message: string }> {
  const response = await http.delete<{ message: string }>(`/api/materials/${id}`)
  return response.data
}

export async function fetchSuppliers(params: {
  keyword?: string
  supplier_category?: SupplierCategory
  is_active?: boolean
  limit?: number
  offset?: number
} = {}): Promise<Supplier[]> {
  const response = await http.get<Supplier[]>('/api/suppliers', { params })
  return response.data
}

export async function createSupplier(payload: SupplierCreate): Promise<Supplier> {
  const response = await http.post<Supplier>('/api/suppliers', payload)
  return response.data
}

export async function updateSupplier(id: number, payload: SupplierUpdate): Promise<Supplier> {
  const response = await http.patch<Supplier>(`/api/suppliers/${id}`, payload)
  return response.data
}

export async function deleteSupplier(id: number): Promise<{ message: string }> {
  const response = await http.delete<{ message: string }>(`/api/suppliers/${id}`)
  return response.data
}

export async function exportSuppliers(params: {
  keyword?: string
  supplier_category?: SupplierCategory
  is_active?: boolean
} = {}): Promise<AxiosResponse<Blob>> {
  return http.get<Blob>('/api/suppliers/export', { params, responseType: 'blob' })
}

export async function uploadSupplierLicense(id: number, file: File): Promise<Supplier> {
  const form = new FormData()
  form.append('license', file)
  const response = await http.post<Supplier>(`/api/suppliers/${id}/license`, form)
  return response.data
}

export async function deleteSupplierLicense(id: number): Promise<Supplier> {
  const response = await http.delete<Supplier>(`/api/suppliers/${id}/license`)
  return response.data
}

export async function fetchSupplierLicense(id: number): Promise<Blob> {
  const response = await http.get<Blob>(`/api/suppliers/${id}/license`, { responseType: 'blob' })
  return response.data
}

export async function fetchEmployees(params: {
  keyword?: string
  limit?: number
  offset?: number
} = {}): Promise<Employee[]> {
  const response = await http.get<Employee[]>('/api/employees', { params })
  return response.data
}

export async function createEmployee(payload: EmployeeCreate): Promise<Employee> {
  const response = await http.post<Employee>('/api/employees', payload)
  return response.data
}

export async function updateEmployee(id: number, payload: EmployeeUpdate): Promise<Employee> {
  const response = await http.patch<Employee>(`/api/employees/${id}`, payload)
  return response.data
}

export async function deleteEmployee(id: number): Promise<{ message: string }> {
  const response = await http.delete<{ message: string }>(`/api/employees/${id}`)
  return response.data
}

export async function fetchOperationDefaults(): Promise<OperationDefaultItem[]> {
  const response = await http.get<OperationDefaultItem[]>('/api/operation-defaults')
  return response.data
}

export async function fetchEffectiveOperationDefaults(
  onDate: string,
  operationType?: OperationType,
): Promise<EffectiveOperationDefault[]> {
  const response = await http.get<EffectiveOperationDefault[]>('/api/operation-defaults/effective', {
    params: { on_date: onDate, operation_type: operationType },
  })
  return response.data
}

export async function saveOperationDefaults(payload: OperationDefaultsUpdate): Promise<OperationDefaultItem[]> {
  const response = await http.put<OperationDefaultItem[]>('/api/operation-defaults', payload)
  return response.data
}

export async function fetchInbounds(params: InboundQuery = {}): Promise<InboundListItem[]> {
  const response = await http.get<InboundListItem[]>('/api/inbounds', { params })
  return response.data
}

export async function fetchInboundDetail(id: number): Promise<InboundDetail> {
  const response = await http.get<InboundDetail>(`/api/inbounds/${id}`)
  return response.data
}

export async function createInbound(payload: InboundCreate): Promise<InboundDetail> {
  const response = await http.post<InboundDetail>('/api/inbounds', payload)
  return response.data
}

export async function sampleInbound(id: number, payload: SampleCreate): Promise<InboundDetail> {
  const response = await http.post<InboundDetail>(`/api/inbounds/${id}/sample`, payload)
  return response.data
}

export async function batchSampleInbounds(payload: BatchSampleCreate): Promise<BatchSampleResponse> {
  const response = await http.post<BatchSampleResponse>('/api/inbounds/samples/batch', payload, { timeout: 120000 })
  return response.data
}

export async function updateInbound(id: number, payload: InboundUpdate): Promise<InboundDetail> {
  const response = await http.patch<InboundDetail>(`/api/inbounds/${id}`, payload)
  return response.data
}

export async function updateSample(id: number, payload: SampleUpdate): Promise<InboundDetail> {
  const response = await http.patch<InboundDetail>(`/api/inbounds/samples/${id}`, payload)
  return response.data
}

export async function deleteInbound(id: number): Promise<DeletionResult> {
  const response = await http.delete<DeletionResult>(`/api/inbounds/${id}`)
  return response.data
}

export async function deleteSample(id: number): Promise<DeletionResult> {
  const response = await http.delete<DeletionResult>(`/api/inbounds/samples/${id}`)
  return response.data
}

export async function fetchPendingSamples(): Promise<LotDetail[]> {
  const response = await http.get<LotDetail[]>('/api/inbounds/samples/pending-reentry')
  return response.data
}

export async function fetchSampledRecords(): Promise<SampleRecordItem[]> {
  const response = await http.get<SampleRecordItem[]>('/api/inbounds/samples')
  return response.data
}

export async function fetchConfigs(): Promise<SystemConfig[]> {
  const response = await http.get<SystemConfig[]>('/api/configs')
  return response.data
}
