<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Download, Upload } from '@element-plus/icons-vue'
import { commitBulkImport, downloadBulkImportTemplate, exportIssuePickingList, fetchIssuePickingList, previewBulkImport } from '../api/operations'
import type { BulkImportCommitResponse, BulkImportOperation, BulkImportPreviewResponse, BulkImportRowPreview, IssuePickingRow } from '../types/api'
import { getBlobErrorMessage, getErrorMessage } from '../utils/errors'
import { formatWeight } from '../utils/format'
import { createRequestId } from '../utils/request'

const props = defineProps<{ modelValue: boolean; operation: BulkImportOperation }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; imported: [] }>()

const MAX_FILE_SIZE = 5 * 1024 * 1024
const fileInputRef = ref<HTMLInputElement | null>(null)
const selectedFile = ref<File | null>(null)
const preview = ref<BulkImportPreviewResponse | null>(null)
const previewing = ref(false)
const committing = ref(false)
const templateLoading = ref(false)
const previewError = ref('')
const commitError = ref('')
const batchId = ref('')
const commitResult = ref<BulkImportCommitResponse | null>(null)
const pickingRows = ref<IssuePickingRow[]>([])
const pickingLoading = ref(false)
const pickingError = ref('')
const exportingPicking = ref(false)
const resultMode = ref(false)
let previewSeq = 0

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
const OPERATION_LABELS: Record<BulkImportOperation, string> = {
  inbound: '入库',
  issue: '领用',
  material: '原料资料',
  supplier: '供应商',
  employee: '员工',
}
const operationLabel = computed(() => OPERATION_LABELS[props.operation])
const subjectLabel = computed(() => {
  if (props.operation === 'supplier') return '供应商'
  if (props.operation === 'employee') return '员工'
  return '物料'
})
const showOperatorColumn = computed(() => ['inbound', 'issue'].includes(props.operation))
const importHint = computed(() => {
  if (props.operation === 'inbound' || props.operation === 'issue') {
    return '支持 .xlsx / .csv，最大 5MB，单次最多 200 行；模板不区分物料类型，按物料资料自动识别'
  }
  return '支持 .xlsx / .csv，最大 5MB，单次最多 200 行；请使用下载模板填写，重复编码/名称/工号会逐行提示'
})
const canCommit = computed(() => Boolean(preview.value?.can_commit) && !previewing.value && !committing.value)
const resultSummary = computed(() => {
  const rows = commitResult.value?.rows || []
  const existing = rows.filter((row) => row.existing).length
  return { total: rows.length, created: rows.length - existing, existing }
})
const issuedOrderIds = computed(() =>
  (commitResult.value?.rows || [])
    .map((row) => row.order_id)
    .filter((id): id is number => typeof id === 'number'),
)

function resetState() {
  previewSeq += 1
  selectedFile.value = null
  preview.value = null
  previewing.value = false
  committing.value = false
  templateLoading.value = false
  previewError.value = ''
  commitError.value = ''
  batchId.value = ''
  commitResult.value = null
  pickingRows.value = []
  pickingLoading.value = false
  pickingError.value = ''
  exportingPicking.value = false
  resultMode.value = false
  if (fileInputRef.value) fileInputRef.value.value = ''
}

function beforeClose(done: () => void) {
  if (!committing.value && !exportingPicking.value) done()
}

function validateFile(file: File): string {
  const name = file.name.toLowerCase()
  if (!name.endsWith('.xlsx') && !name.endsWith('.csv')) return '仅支持 .xlsx 或 .csv 文件，请使用下载的操作模板'
  if (file.size === 0) return '导入文件不能为空'
  if (file.size > MAX_FILE_SIZE) return '导入文件不能超过 5MB'
  return ''
}

function extractFilename(disposition: string, fallback: string): string {
  const utf8Filename = /filename[*]=UTF-8''([^;]+)/i.exec(disposition)?.[1]
  let decodedFilename = ''
  if (utf8Filename) {
    try {
      decodedFilename = decodeURIComponent(utf8Filename.trim().replace(/^"|"$/g, ''))
    } catch {
      decodedFilename = ''
    }
  }
  return decodedFilename || /filename="?([^";]+)"?/i.exec(disposition)?.[1] || fallback
}

function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

async function downloadTemplate() {
  if (templateLoading.value || committing.value) return
  templateLoading.value = true
  try {
    const response = await downloadBulkImportTemplate(props.operation)
    const disposition = String(response.headers['content-disposition'] || '')
    triggerDownload(response.data, extractFilename(disposition, operationLabel.value + '批量导入模板.xlsx'))
    ElMessage.success(operationLabel.value + '模板已下载')
  } catch (error) {
    ElMessage.error(await getBlobErrorMessage(error, '模板下载失败'))
  } finally {
    templateLoading.value = false
  }
}

async function runPreview() {
  const file = selectedFile.value
  if (!file || committing.value) return
  const seq = ++previewSeq
  previewing.value = true
  previewError.value = ''
  commitError.value = ''
  try {
    const result = await previewBulkImport(props.operation, file)
    if (seq !== previewSeq) return
    preview.value = result
  } catch (error) {
    if (seq !== previewSeq) return
    preview.value = null
    previewError.value = getErrorMessage(error, '表格校验失败，请检查文件后重试')
  } finally {
    if (seq === previewSeq) previewing.value = false
  }
}

async function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] || null
  input.value = ''
  if (!file || committing.value) return
  const message = validateFile(file)
  if (message) {
    previewSeq += 1
    selectedFile.value = null
    preview.value = null
    previewing.value = false
    previewError.value = message
    commitError.value = ''
    return
  }
  selectedFile.value = file
  batchId.value = createRequestId()
  preview.value = null
  commitError.value = ''
  await runPreview()
}

function chooseFile() {
  if (previewing.value || committing.value) return
  fileInputRef.value?.click()
}

async function commit() {
  const file = selectedFile.value
  const current = preview.value
  if (!file || !current?.can_commit || committing.value || previewing.value) return
  if (!batchId.value) batchId.value = createRequestId()
  committing.value = true
  commitError.value = ''
  try {
    const result = await commitBulkImport(props.operation, file, batchId.value)
    const existing = result.rows.filter((row) => row.existing).length
    const created = result.rows.length - existing
    if (created > 0 && existing > 0) ElMessage.success('已入账 ' + created + ' 条，跳过已入账 ' + existing + ' 条')
    else if (created > 0) ElMessage.success('批量' + operationLabel.value + '入账成功，共 ' + created + ' 条')
    else ElMessage.success('该批次已入账，未重复生成单据（' + existing + ' 条）')
    emit('imported')
    if (props.operation === 'issue') {
      commitResult.value = result
      resultMode.value = true
      previewError.value = ''
      commitError.value = ''
      await loadPickingRows(result)
    } else {
      visible.value = false
    }
  } catch (error) {
    commitError.value = getErrorMessage(error, '确认入账失败')
  } finally {
    committing.value = false
  }
}

async function loadPickingRows(result: BulkImportCommitResponse) {
  pickingError.value = ''
  const orderIds = result.rows
    .map((row) => row.order_id)
    .filter((id): id is number => typeof id === 'number')
  if (!orderIds.length) {
    pickingRows.value = []
    pickingError.value = '未找到可展示的领用单明细'
    return
  }
  pickingLoading.value = true
  try {
    const response = await fetchIssuePickingList(orderIds)
    pickingRows.value = response.rows
  } catch (error) {
    pickingRows.value = []
    pickingError.value = getErrorMessage(error, '领料单明细加载失败')
  } finally {
    pickingLoading.value = false
  }
}

function retryPicking() {
  if (commitResult.value) void loadPickingRows(commitResult.value)
}

async function exportPicking() {
  const orderIds = issuedOrderIds.value
  if (!orderIds.length || exportingPicking.value) return
  exportingPicking.value = true
  try {
    const response = await exportIssuePickingList(orderIds)
    const disposition = String(response.headers['content-disposition'] || '')
    triggerDownload(response.data, extractFilename(disposition, '领料单明细.xlsx'))
    ElMessage.success('领料单明细已导出')
  } catch (error) {
    ElMessage.error(await getBlobErrorMessage(error, '领料单明细导出失败'))
  } finally {
    exportingPicking.value = false
  }
}

function rowSubjectPrimary(row: BulkImportRowPreview): string {
  const data = row.data || {}
  if (['material', 'supplier', 'employee'].includes(props.operation)) {
    return String(data.name || '—')
  }
  return String(data.material_name || '—')
}

function rowSubjectSecondary(row: BulkImportRowPreview): string {
  const data = row.data || {}
  if (props.operation === 'material') return String(data.code || '')
  if (props.operation === 'supplier') return String(data.category_label || '')
  if (props.operation === 'employee') return String(data.employee_no || '')
  return String(data.material_code || '')
}

function rowDetail(row: BulkImportRowPreview): string {
  const data = row.data || {}
  if (Object.keys(data).length === 0) return '—'
  if (props.operation === 'inbound') {
    return [
      '批号 ' + (data.lot_number || '—'),
      String(data.package_weight || '—') + ' × ' + String(data.package_count ?? '—') + ' 包',
      '供应商 ' + (data.supplier || '—'),
      '有效期 ' + (data.expiry_date || '—'),
      '入库时间 ' + (data.received_at || '—'),
    ].join(' · ')
  }
  if (props.operation === 'issue') {
    const lines = [
      '需求 ' + (data.requested_weight || '—'),
      '领用时间 ' + (data.issued_at || '—'),
    ]
    if (data.actual_weight) lines.push('预计领取 ' + String(data.actual_weight) + ' kg')
    if (data.expected_return_weight) lines.push('应退 ' + String(data.expected_return_weight) + ' kg')
    return lines.join(' · ')
  }
  if (props.operation === 'material') {
    return [
      '编码 ' + (data.code || '—'),
      '类别 ' + (data.category_label || '—'),
      data.packaging_kind_label ? '包材分类 ' + data.packaging_kind_label : '',
      '单位 ' + (data.unit || '—'),
      data.supplier ? '默认供应商 ' + data.supplier : '',
      '状态 ' + (data.status_label || '—'),
    ].filter(Boolean).join(' · ')
  }
  if (props.operation === 'supplier') {
    return [
      '类别 ' + (data.category_label || '—'),
      data.address ? '地址 ' + data.address : '',
      data.contact ? '联系方式 ' + data.contact : '',
      data.remark ? '备注 ' + data.remark : '',
      '状态 ' + (data.status_label || '—'),
    ].filter(Boolean).join(' · ')
  }
  if (props.operation === 'employee') {
    return [
      data.employee_no ? '工号 ' + data.employee_no : '',
      data.position ? '职位 ' + data.position : '',
      '入职 ' + (data.hire_date || '—'),
      data.leave_date ? '离职 ' + data.leave_date : '',
      '负责操作 ' + (data.operations_label || '未设置'),
    ].filter(Boolean).join(' · ')
  }
  return '—'
}

function statusLabel(status: BulkImportRowPreview['status']): string {
  if (status === 'valid') return '有效'
  if (status === 'error') return '错误'
  return '未校验'
}

function statusType(status: BulkImportRowPreview['status']): 'success' | 'danger' | 'info' {
  if (status === 'valid') return 'success'
  if (status === 'error') return 'danger'
  return 'info'
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) resetState()
    else {
      previewSeq += 1
      previewing.value = false
    }
  },
)
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="resultMode ? '批量领用入账结果' : '批量导入' + operationLabel"
    width="920px"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <template v-if="!resultMode">
    <div class="bulk-toolbar">
      <el-button :icon="Download" :loading="templateLoading" :disabled="committing" @click="downloadTemplate">下载{{ operationLabel }}模板</el-button>
      <input
        ref="fileInputRef"
        type="file"
        class="bulk-file-input"
        accept=".xlsx,.csv"
        :disabled="previewing || committing"
        @change="handleFileChange"
      />
      <el-button :icon="Upload" :disabled="previewing || committing" @click="chooseFile">{{ selectedFile ? '重新选择表格' : '上传表格并校验' }}</el-button>
      <span v-if="selectedFile" class="bulk-file-name" :title="selectedFile.name">{{ selectedFile.name }}</span>
      <span v-else class="panel-hint">{{ importHint }}</span>
    </div>

    <el-alert v-if="previewError" class="dialog-error" type="error" :title="previewError" show-icon :closable="false" />
    <el-alert v-if="commitError" class="dialog-error" type="error" :title="commitError" show-icon :closable="false" />

    <div v-if="preview" class="bulk-summary">
      <span class="bulk-summary__total">共 {{ preview.total_rows }} 行</span>
      <el-tag type="success" effect="plain">有效 {{ preview.valid_rows }}</el-tag>
      <el-tag v-if="preview.error_rows" type="danger" effect="plain">错误 {{ preview.error_rows }}</el-tag>
      <el-tag v-if="preview.unchecked_rows" type="info" effect="plain">未校验 {{ preview.unchecked_rows }}</el-tag>
      <span class="bulk-summary__file" :title="preview.filename">{{ preview.filename }}</span>
      <el-button text type="primary" size="small" :loading="previewing" :disabled="committing" @click="runPreview">重新校验</el-button>
    </div>

    <el-alert
      v-if="preview && !preview.can_commit"
      class="dialog-error"
      type="warning"
      title="存在校验错误或未校验行，请修正表格后重新上传或重新校验；当前不可确认入账。"
      show-icon
      :closable="false"
    />
    <el-alert
      v-else-if="preview && preview.can_commit"
      class="dialog-error"
      type="info"
      title="全部行校验通过。确认入账将按整批事务写入，任一行失败会全部回滚；同一批次重复提交不会重复生成单据。"
      show-icon
      :closable="false"
    />

    <div v-if="previewing" class="bulk-loading">正在校验表格并试算，请稍候…</div>
    <div v-else-if="preview" class="bulk-table-wrap">
      <el-table :data="preview.rows" size="small" border stripe max-height="360">
        <el-table-column label="行号" prop="row_number" width="58" align="center" />
        <el-table-column :label="subjectLabel" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="cell-primary">{{ rowSubjectPrimary(row) }}</span>
            <span v-if="rowSubjectSecondary(row)" class="cell-secondary">{{ rowSubjectSecondary(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="内容" min-width="270">
          <template #default="{ row }">
            <span class="bulk-row-detail">{{ rowDetail(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column v-if="showOperatorColumn" label="操作人" width="86" show-overflow-tooltip>
          <template #default="{ row }">{{ row.data.operator_name || '—' }}</template>
        </el-table-column>
        <el-table-column label="校验结果" min-width="220">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small" effect="plain">{{ statusLabel(row.status) }}</el-tag>
            <span v-if="row.errors.length" class="bulk-row-errors">{{ row.errors.join('；') }}</span>
            <span v-else-if="row.summary" class="bulk-row-summary">{{ row.summary }}</span>
          </template>
        </el-table-column>
      </el-table>
    </div>
    <el-empty v-else-if="!previewError" :image-size="60" description="选择填写好的表格后将在此显示逐行校验结果。" />
    </template>

    <template v-else>
      <el-alert
        class="dialog-error"
        type="success"
        :title="'批量领用已入账：共 ' + resultSummary.total + ' 单（新增 ' + resultSummary.created + '，跳过已入账 ' + resultSummary.existing + '）。以下为领料单红字明细，按批号拆分。'"
        show-icon
        :closable="false"
      />
      <div class="picking-summary">
        <span class="bulk-summary__total">共 {{ pickingRows.length }} 行</span>
        <span class="panel-hint">跨多个批次时按批号拆行，并按各批实际领用、退料数量显示；同一原料各批请领数量按实际消耗分配。</span>
      </div>
      <el-alert v-if="pickingError" class="dialog-error" type="error" :title="pickingError" show-icon :closable="false">
        <el-button text type="primary" size="small" :loading="pickingLoading" @click="retryPicking">重新加载明细</el-button>
      </el-alert>
      <div v-if="pickingLoading" class="bulk-loading">正在加载领料单明细，请稍候…</div>
      <div v-else-if="pickingRows.length" class="bulk-table-wrap">
        <el-table :data="pickingRows" size="small" border stripe max-height="380" row-key="index">
          <el-table-column prop="index" label="序号" width="56" align="center" />
          <el-table-column label="原料" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="cell-primary">{{ row.material_name }}</span>
              <span class="cell-secondary">{{ row.material_code }}</span>
            </template>
          </el-table-column>
          <el-table-column label="批号" min-width="130" show-overflow-tooltip>
            <template #default="{ row }"><span class="picking-red">{{ row.lot_number }}</span></template>
          </el-table-column>
          <el-table-column label="请领数量" width="110" align="right">
            <template #default="{ row }">
              <span class="numeric">{{ formatWeight(row.requested_weight, row.unit) }} {{ row.unit }}</span>
            </template>
          </el-table-column>
          <el-table-column label="该批领料数量" width="136" align="right">
            <template #default="{ row }">
              <span class="numeric picking-red">{{ formatWeight(row.issued_weight, row.unit) }} {{ row.unit }}</span>
            </template>
          </el-table-column>
          <el-table-column label="退料数量" width="120" align="right">
            <template #default="{ row }">
              <span class="numeric picking-red">{{ formatWeight(row.return_weight, row.unit) }} {{ row.unit }}</span>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <el-empty v-else-if="!pickingError" :image-size="60" description="没有可展示的领用单明细。" />
    </template>

    <template #footer>
      <div v-if="!resultMode" class="bulk-footer">
        <span v-if="preview && selectedFile" class="bulk-footer__hint">
          {{ preview.can_commit ? '校验通过，将入账 ' + preview.valid_rows + ' 行' : '请修正表格后重新校验' }}
        </span>
        <el-button :disabled="committing" @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="committing" :disabled="!canCommit" @click="commit">
          {{ committing ? '正在入账…' : '确认入账' }}
        </el-button>
      </div>
      <div v-else class="bulk-footer">
        <span class="bulk-footer__hint">{{ pickingRows.length ? '共 ' + pickingRows.length + ' 行，可按批号核对并导出 Excel' : '' }}</span>
        <el-button :disabled="committing || exportingPicking" @click="visible = false">关闭</el-button>
        <el-button type="primary" :icon="Download" :loading="exportingPicking" :disabled="!pickingRows.length || pickingLoading" @click="exportPicking">导出 Excel</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.bulk-file-input {
  display: none;
}

.bulk-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.bulk-file-name {
  max-width: 260px;
  overflow: hidden;
  color: var(--text-regular);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bulk-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.bulk-summary__total {
  color: var(--text-strong);
  font-size: 13px;
  font-weight: 600;
}

.bulk-summary__file {
  max-width: 240px;
  margin-left: auto;
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bulk-loading {
  padding: 28px 0;
  color: var(--text-muted);
  font-size: 13px;
  text-align: center;
}

.picking-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.picking-red {
  color: var(--color-danger);
  font-weight: 600;
}

.bulk-table-wrap {
  overflow: hidden;
  border: 1px solid var(--border-color);
  border-radius: 4px;
}

.bulk-row-detail {
  color: var(--text-regular);
  font-size: 12px;
  line-height: 1.5;
}

.bulk-row-errors {
  display: block;
  margin-top: 2px;
  color: var(--el-color-danger);
  font-size: 12px;
  line-height: 1.45;
}

.bulk-row-summary {
  display: block;
  margin-top: 2px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.45;
}

.bulk-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

.bulk-footer__hint {
  margin-right: auto;
  color: var(--text-muted);
  font-size: 12px;
}
</style>
