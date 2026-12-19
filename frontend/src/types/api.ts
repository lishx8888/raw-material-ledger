export type Role = 'ADMIN' | 'WAREHOUSE' | 'SAMPLER' | 'PRODUCTION' | 'VIEWER'
export type MaterialType = 'FULL_PACKAGE' | 'BULK'
export type InboundStatus = 'PENDING_SAMPLE' | 'COMPLETED'
export type LotStatus = 'PENDING_SAMPLE' | 'ACTIVE' | 'CLOSED'
export type PackageStatus = 'PENDING_SAMPLE' | 'AVAILABLE' | 'ISSUED' | 'EMPTY' | 'EXPIRED'
export type IssueStatus = 'PENDING' | 'ISSUED' | 'PARTIALLY_RETURNED' | 'RETURNED' | 'CLOSED'
export type TransactionType = 'INBOUND' | 'SAMPLE' | 'ISSUE' | 'RETURN' | 'EXPIRED'
export type ExpiryStatus = 'EXPIRING' | 'EXPIRED_PENDING' | 'EXPIRED_PROCESSED'

export interface AuthenticatedUser {
  id: number
  username: string
  full_name: string
  role: Role
  is_active: boolean
}

export interface TokenResponse {
  access_token: string
  token_type: string
  expires_in: number
}

export interface Material {
  id: number
  code: string
  name: string
  default_package_weight: string | null
  specification: string | null
  supplier: string | null
  unit: string
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface MaterialCreate {
  code: string
  name: string
  default_package_weight: string | null
  specification: string | null
  supplier: string | null
  unit: string
  is_active: boolean
}

export type MaterialUpdate = Partial<MaterialCreate>

export interface DashboardData {
  pending_inbound_count: number
  pending_return_count: number
  expiring_lot_count: number
  expired_weight: string
  available_weight: string
}

export interface PackageInfo {
  id: number
  lot_id: number
  package_no: number
  initial_weight: string
  current_weight: string
  opened: boolean
  status: PackageStatus
}

export interface SampleInfo {
  id: number
  request_id: string
  lot_id: number
  package_id: number
  sample_weight: string
  sampled_at: string
  operator_id: number
  operator_name: string
  remark: string | null
  pending_reentry: boolean
}

export interface InboundListItem {
  id: number
  order_no: string
  request_id: string
  status: InboundStatus
  received_at: string
  remark: string | null
  operator_id: number
  operator_name: string
  created_at: string
  material: Material
  lot_id: number
  lot_number: string
  lot_status: LotStatus
  package_weight: string
  packaging_mode: MaterialType
  supplier: string | null
  production_date: string | null
  expiry_date: string | null
  total_weight: string
  current_weight: string
  package_count: number
}

export interface InboundDetail extends InboundListItem {
  packages: PackageInfo[]
  sample: SampleInfo | null
}

export interface InboundCreate {
  request_id: string
  material_id: number
  lot_number: string
  supplier: string
  production_date: string | null
  expiry_date: string
  received_at: string | null
  remark: string | null
  package_weight?: string | null
  package_count?: number | null
}

export interface InboundUpdate {
  request_id: string
  reason: string
  received_at?: string
  package_weight?: string
  package_count?: number
}

export interface SampleCreate {
  request_id: string
  package_id: number
  sampled_at: string | null
  remark: string | null
}

export interface SampleUpdate {
  request_id: string
  reason: string
  sampled_at?: string
  sample_weight?: string
  package_id?: number
}

export interface SystemConfig {
  key: string
  value: string
  default_value: string
  description: string
  is_configured: boolean
  updated_at: string | null
}

export interface InboundQuery {
  status?: InboundStatus
  material_id?: number
  lot_number?: string
  offset?: number
  limit?: number
}

export interface IssuePreviewPackage {
  sequence_no: number
  package_id: number
  package_no: number
  lot_id: number
  lot_number: string
  expiry_date: string
  received_at: string | null
  opened: boolean
  current_weight: string
  issue_weight: string
  material_id: number
  material_code: string
  material_name: string
  packaging_mode: MaterialType
  package_weight: string
}

export interface SampleAdjustment {
  sample_record_id: number
  lot_id: number
  lot_number: string
  previous_sampled_at: string
  adjusted_sampled_at: string
}

export interface IssuePreview {
  material: Material
  requested_weight: string
  total_available_weight: string
  actual_weight: string
  expected_return_weight: string
  shortage_weight: string
  can_issue: boolean
  packages: IssuePreviewPackage[]
  sample_adjustments: SampleAdjustment[]
}

export interface IssuePackage {
  sequence_no: number
  package_id: number
  package_no: number
  lot_id: number
  lot_number: string
  expiry_date: string | null
  weight: string
  current_weight: string
  opened: boolean
  status: PackageStatus
  material_id: number
  material_code: string
  material_name: string
  packaging_mode: MaterialType
  package_weight: string
}

export interface ReturnOrder {
  id: number
  order_no: string
  request_id: string
  issue_order_id: number | null
  issue_order_no: string
  issue_requested_weight: string | null
  issue_issued_at: string | null
  pending_reentry: boolean
  material: Material
  lot_id: number
  lot_number: string
  expiry_date: string | null
  return_weight: string
  returned_at: string
  operator_id: number
  operator_name: string
  remark: string | null
  returned_package: PackageInfo | null
}

export interface IssueRecord {
  id: number
  order_no: string
  request_id: string
  status: IssueStatus
  pending_reentry: boolean
  material: Material
  requested_weight: string
  actual_weight: string
  expected_return_weight: string
  returned_weight: string
  applicant_id: number
  applicant_name: string
  issuer_id: number | null
  issuer_name: string | null
  issued_at: string | null
  closed_at: string | null
  created_at: string
  updated_at: string
  remark: string | null
  packages: IssuePackage[]
  return_order: ReturnOrder | null
  sample_adjustments: SampleAdjustment[]
}

export interface IssueQuery {
  status?: IssueStatus
  material_id?: number
  order_no?: string
  offset?: number
  limit?: number
}

export interface IssueCreate {
  request_id: string
  material_id: number
  requested_weight: string
  issued_at: string | null
  remark: string | null
  restore_return_id?: number | null
}

export interface IssueUpdate {
  request_id: string
  reason: string
  issued_at?: string
  requested_weight?: string
}

export interface ReturnCreate {
  request_id: string
  returned_at: string | null
  remark: string | null
}

export interface ReturnUpdate {
  request_id: string
  reason: string
  returned_at?: string
}

export interface StockSummary {
  material: Material
  members: Material[]
  available_weight: string
  pending_sample_weight: string
  issued_unreturned_weight: string
  expired_weight: string
  total_weight: string
}

export interface StockLot {
  id: number
  lot_number: string
  status: LotStatus
  package_weight: string
  packaging_mode: MaterialType
  received_at: string | null
  supplier: string | null
  production_date: string | null
  expiry_date: string | null
  material: Material
  available_weight: string
  pending_sample_weight: string
  expired_weight: string
  stock_weight: string
  package_count: number
}

export interface StockPackage {
  id: number
  package_no: number
  lot_id: number
  lot_number: string
  expiry_date: string | null
  material: Material
  initial_weight: string
  current_weight: string
  opened: boolean
  status: PackageStatus
}

export interface StockSummaryQuery {
  material_id?: number
  group_by?: 'material' | 'name'
}

export interface StockLotQuery {
  material_id?: number
  material_name?: string
  lot_id?: number
  lot_number?: string
  status?: LotStatus
}

export interface StockPackageQuery {
  material_id?: number
  material_name?: string
  lot_id?: number
  lot_number?: string
  status?: PackageStatus
}

export interface LedgerPackageDetail {
  sequence_no: number
  lot_id: number
  lot_number: string
  package_id: number | null
  package_no: number | null
  initial_weight: string | null
  weight: string
}

export interface LedgerEntry {
  id: number
  transaction_no: string
  request_id: string
  root_transaction_id: number | null
  version_no: number
  is_current: boolean
  replay_run_id: number | null
  transaction_type: TransactionType
  action_code: string
  action_name: string
  material: Material
  quantity: string
  requested_weight: string | null
  expected_return_weight: string | null
  occurred_at: string
  operator_id: number
  operator_name: string
  related_order_no: string | null
  remark: string | null
  packages: LedgerPackageDetail[]
}

export interface LedgerFilters {
  date_from?: string
  date_to?: string
  material_id?: number
  lot_number?: string
  action_type?: TransactionType
  operator_id?: number
  operator_name?: string
  order_no?: string
}

export interface LedgerQuery extends LedgerFilters {
  offset?: number
  limit?: number
}

export interface ExpiryLot {
  lot: StockLot
  days_to_expiry: number
  expiry_status: ExpiryStatus
  pending_processing: boolean
}

export interface LotDetail {
  id: number
  inbound_order_id: number | null
  pending_order_no: string | null
  pending_reentry: boolean
  lot_number: string
  package_weight: string
  packaging_mode: MaterialType
  status: LotStatus
  supplier: string | null
  production_date: string | null
  expiry_date: string | null
  remark: string | null
  total_weight: string
  current_weight: string
  package_count: number
  material: Material
  inbound_order_no: string | null
  packages: PackageInfo[]
  sample: SampleInfo | null
}

export interface UserRecord {
  id: number
  username: string
  full_name: string
  role: Role
  is_active: boolean
  created_at: string
  updated_at: string
  last_login_at: string | null
}

export interface UserCreate {
  username: string
  full_name: string
  password: string
  role: Role
  is_active: boolean
}

export interface UserUpdate {
  full_name?: string
  role?: Role
  is_active?: boolean
}

export interface DeletionResult {
  message: string
  pending_inbound_count: number
  pending_sample_count: number
  pending_issue_count: number
  pending_return_count: number
}

export interface InitialStockPackage {
  weight: string
  opened: boolean
}

export interface InitialStockCreate {
  request_id: string
  material_id: number
  lot_number: string
  package_weight: string
  supplier: string
  production_date: string | null
  expiry_date: string
  received_at: string | null
  remark: string | null
  packages: InitialStockPackage[]
}
