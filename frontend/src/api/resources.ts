import { http } from './http'
import type {
  DashboardData,
  DeletionResult,
  InboundCreate,
  InboundDetail,
  InboundListItem,
  InboundQuery,
  InboundUpdate,
  LotDetail,
  Material,
  MaterialCreate,
  MaterialUpdate,
  SampleCreate,
  SampleUpdate,
  SystemConfig,
} from '../types/api'

export async function fetchDashboard(): Promise<DashboardData> {
  const response = await http.get<DashboardData>('/api/dashboard')
  return response.data
}

export async function fetchMaterials(params: {
  keyword?: string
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

export async function fetchConfigs(): Promise<SystemConfig[]> {
  const response = await http.get<SystemConfig[]>('/api/configs')
  return response.data
}
