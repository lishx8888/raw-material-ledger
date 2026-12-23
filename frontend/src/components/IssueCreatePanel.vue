<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { createIssue, previewIssue } from '../api/operations'
import { ISSUE_SCOPE_LABELS, useIssueScope } from '../composables/useIssueScope'
import { useOperationOperator } from '../composables/useOperationOperator'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import OperatorSelect from './OperatorSelect.vue'
import { useAuthStore } from '../stores/auth'
import type { IssuePreview, IssueRecord, Material } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import {
  DATETIME_VALUE_FORMAT,
  defaultIssueDateTimeValue,
  disableFutureDate,
  formatDate,
  formatDateTime,
  formatWeight,
  isWeightGreaterThan,
  normalizeWeight,
  quantityMax,
  quantityMin,
  quantityPrecision,
} from '../utils/format'
import { effectivePackagingKind, groupMaterialsByName, issueOperationTypeForMaterial, issueOperationTypeForScope, materialInScope, materialUnit } from '../utils/materials'

const props = defineProps<{
  materials: Material[]
  materialsError?: string
  materialsLoading?: boolean
}>()
const emit = defineEmits<{
  saved: []
  'reload-materials': []
}>()

const auth = useAuthStore()
const { scope: issueScope } = useIssueScope()
const formRef = ref<FormInstance>()
const materialSelectRef = ref()
const form = reactive({
  material_id: null as number | null,
  requested_weight: null as number | null,
  issued_at: defaultIssueDateTimeValue(issueScope.value === 'OUTER' ? 'OUTER' : null),
  remark: '',
})
const preview = ref<IssuePreview | null>(null)
const previewLoading = ref(false)
const previewError = ref('')
const previewInvalidated = ref(false)
const saving = ref(false)
const submitError = ref('')
const created = ref<IssueRecord | null>(null)
const scopeLabel = computed(() => ISSUE_SCOPE_LABELS[issueScope.value])
const scopedMaterials = computed(() =>
  props.materials.filter((item) => item.is_active && materialInScope(item, issueScope.value)),
)
const activeGroups = computed(() => groupMaterialsByName(scopedMaterials.value))
const selectedGroup = computed(() => activeGroups.value.find((group) => group.members.some((item) => item.id === form.material_id)) || null)

function currentIssueOperationType() {
  if (created.value) return issueOperationTypeForMaterial(created.value.material)
  if (preview.value) return issueOperationTypeForMaterial(preview.value.material)
  if (selectedGroup.value) return issueOperationTypeForMaterial(selectedGroup.value.representative)
  return issueOperationTypeForScope(issueScope.value)
}

const {
  value: operatorValue,
  employees: operatorEmployees,
  loading: operatorLoading,
  adminName: operatorAdminName,
  load: loadOperators,
  resetToDefault: resetOperatorDefault,
  payload: operatorPayload,
} = useOperationOperator(currentIssueOperationType, () => (form.issued_at ? dayjs(form.issued_at).format('YYYY-MM-DD') : ''))
const selectedUnit = computed(() => materialUnit(created.value?.material || preview.value?.material || selectedGroup.value?.representative))
const isPackaging = computed(() => (created.value?.material || preview.value?.material || selectedGroup.value?.representative)?.material_category === 'PACKAGING')
const canPost = computed(() => auth.hasPermission('issue.create'))
const canPreview = computed(
  () => Boolean(form.material_id && form.requested_weight && form.requested_weight > 0 && form.issued_at && (!isPackaging.value || Number.isInteger(form.requested_weight))) && !previewLoading.value && !saving.value,
)
const canConfirm = computed(() => Boolean(preview.value?.can_issue && canPost.value && form.issued_at && !saving.value))
const hasShortage = computed(() => Boolean(preview.value && isWeightGreaterThan(preview.value.shortage_weight, '0')))

function sampleAdjustmentText(items: Array<{ lot_number: string; previous_sampled_at: string; adjusted_sampled_at: string }>): string {
  const detail = items.map((item) => `${item.lot_number}：${formatDateTime(item.previous_sampled_at)} → ${formatDateTime(item.adjusted_sampled_at)}`).join('；')
  return `该批次取样登记晚于领用时间，系统将自动把取样时间前移（${detail}）并保留版本审计。`
}

const { requestId, regenerate } = usePayloadRequestId(() => ({
  material_id: form.material_id,
  requested_weight: normalizeWeight(form.requested_weight),
  issued_at: form.issued_at || null,
  remark: form.remark.trim() || null,
  ...operatorPayload(),
}))

const rules: FormRules = {
  material_id: [{ required: true, message: '请选择启用原料名称', trigger: 'change' }],
  requested_weight: [
    { required: true, message: '请输入生产需求量', trigger: 'blur' },
    {
      validator: (_rule, value: number | null, callback) => {
        if (isPackaging.value && value !== null && value > 0 && !Number.isInteger(value)) callback(new Error('包材领用数量必须为整数'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  issued_at: [{ required: true, message: '请选择领用业务时间', trigger: 'change' }],
  remark: [{ max: 500, message: '备注不能超过500个字符', trigger: 'blur' }],
}

function reset() {
  if (saving.value) return
  form.material_id = null
  form.requested_weight = null
  form.issued_at = defaultIssueDateTimeValue(issueScope.value === 'OUTER' ? 'OUTER' : null)
  form.remark = ''
  preview.value = null
  previewError.value = ''
  previewInvalidated.value = false
  submitError.value = ''
  created.value = null
  resetOperatorDefault()
  formRef.value?.clearValidate()
  regenerate()
}

watch(issueScope, () => {
  form.material_id = null
  form.requested_weight = null
  form.issued_at = defaultIssueDateTimeValue(issueScope.value === 'OUTER' ? 'OUTER' : null)
  form.remark = ''
  preview.value = null
  previewError.value = ''
  previewInvalidated.value = false
  submitError.value = ''
  created.value = null
  resetOperatorDefault()
  formRef.value?.clearValidate()
  regenerate()
})

function handleMaterialChange() {
  form.issued_at = defaultIssueDateTimeValue(effectivePackagingKind(selectedGroup.value?.representative))
}

function handleOperatorChange() {
  submitError.value = ''
}

function invalidatePreview() {
  if (preview.value) previewInvalidated.value = true
  preview.value = null
  previewError.value = ''
  submitError.value = ''
  created.value = null
}

async function runPreview() {
  if (!canPreview.value || !form.material_id || !form.requested_weight) return
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  previewLoading.value = true
  previewError.value = ''
  previewInvalidated.value = false
  submitError.value = ''
  try {
    preview.value = await previewIssue(form.material_id, normalizeWeight(form.requested_weight) as string, form.issued_at || null)
  } catch (error) {
    preview.value = null
    previewError.value = getErrorMessage(error, '领用方案试算失败')
  } finally {
    previewLoading.value = false
  }
}

async function confirmIssue() {
  if (!canConfirm.value || !preview.value || !form.material_id) return
  submitError.value = ''
  try {
    await ElMessageBox.confirm(
      `业务时间 ${formatDateTime(form.issued_at)}：本次需求 ${formatWeight(preview.value.requested_weight, selectedUnit.value)} ${selectedUnit.value}，预计领取 ${formatWeight(preview.value.actual_weight, selectedUnit.value)} ${selectedUnit.value}，应退 ${formatWeight(preview.value.expected_return_weight, selectedUnit.value)} ${selectedUnit.value}。后端将按该时点重放库存并自动重排后续领退料，旧版本保留用于审计。`,
      '确认领用过账',
      { confirmButtonText: '确认过账', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    created.value = await createIssue({
      request_id: requestId.value,
      material_id: form.material_id,
      requested_weight: normalizeWeight(form.requested_weight) as string,
      issued_at: form.issued_at || null,
      remark: form.remark.trim() || null,
      ...operatorPayload(),
    })
    ElMessage.success('领用过账成功，右侧领用记录已刷新')
    regenerate()
    emit('saved')
  } catch (error) {
    submitError.value = `${getErrorMessage(error, '领用过账失败')}。相同内容可保留请求标识重试；修改内容后会自动更换。`
  } finally {
    saving.value = false
  }
}

watch(() => [form.material_id, form.requested_weight, form.issued_at], invalidatePreview)

async function focus() {
  await nextTick()
  materialSelectRef.value?.focus?.()
}

onMounted(() => {
  void loadOperators()
})

defineExpose({ focus })
</script>

<template>
  <section class="workspace-panel workspace-panel--fill" aria-label="新建领用与试算">
    <div class="workspace-panel__header">
      <div>
        <h2>新建领用 / 试算</h2>
        <span class="workspace-panel__sub">按原料名称统一领用，先试算再确认过账</span>
      </div>
      <el-button v-if="!created" text :disabled="saving || previewLoading" @click="reset">清空</el-button>
    </div>

    <template v-if="created">
      <div class="workspace-panel__body">
        <el-alert type="success" :title="`真实领用单 ${created.order_no} 已生成`" show-icon :closable="false" class="result-alert" />
        <el-alert
          v-if="created.sample_adjustments.length"
          class="result-alert"
          type="warning"
          :title="sampleAdjustmentText(created.sample_adjustments)"
          show-icon
          :closable="false"
        />
        <div class="result-summary">
          <div><span>原料</span><strong>{{ created.material.name }}</strong></div>
          <div><span>领用单号</span><span class="numeric">{{ created.order_no }}</span></div>
          <div><span>领用人</span><strong>{{ created.applicant_name }}</strong></div>
          <div><span>需求量 D</span><span class="numeric">{{ formatWeight(created.requested_weight, selectedUnit) }} {{ selectedUnit }}</span></div>
          <div><span>实际领取 W</span><span class="numeric">{{ formatWeight(created.actual_weight, selectedUnit) }} {{ selectedUnit }}</span></div>
          <div><span>应退 R</span><span class="numeric">{{ formatWeight(created.expected_return_weight, selectedUnit) }} {{ selectedUnit }}</span></div>
          <div><span>领用时间</span><span class="numeric">{{ formatDateTime(created.issued_at) }}</span></div>
        </div>
        <p class="panel-hint summary-hint">右侧领用记录已刷新，可点击“详情”查看包装消耗顺序与退料记录。</p>
      </div>
      <div class="workspace-panel__footer">
        <el-button type="primary" class="full-width" @click="reset">继续新建同类领用</el-button>
      </div>
    </template>

    <template v-else>
      <div class="workspace-panel__body">
        <el-alert
          v-if="materialsError"
          class="result-alert"
          type="warning"
          title="物料选项加载失败"
          show-icon
          :closable="false"
        >
          <p class="panel-hint">{{ materialsError }}</p>
          <el-button text type="primary" size="small" @click="emit('reload-materials')">重新加载物料</el-button>
        </el-alert>
        <div v-else-if="materialsLoading" class="panel-loading">正在加载物料选项…</div>
        <el-alert
          v-else-if="!activeGroups.length"
          class="result-alert"
          type="warning"
          :title="`当前类型（${scopeLabel}）暂无启用物料，请先在原料资料中创建或启用对应物料`"
          show-icon
          :closable="false"
        />
        <p v-if="!canPost" class="panel-hint permission-hint">当前角色可试算和查看方案，仅系统管理员、仓库管理员和生产/乳化员可确认过账。</p>

        <el-form
          ref="formRef"
          class="compact-form"
          :model="form"
          :rules="rules"
          label-position="top"
          @submit.prevent="runPreview"
        >
          <el-form-item :label="`启用${scopeLabel}名称`" prop="material_id" required>
            <el-select
              ref="materialSelectRef"
              v-model="form.material_id"
              class="full-width"
              filterable
              :placeholder="`选择${scopeLabel}名称（同名不同编码自动选包）`"
              :disabled="previewLoading || saving"
              @change="handleMaterialChange"
            >
              <el-option v-for="group in activeGroups" :key="group.representative.id" :value="group.representative.id" :label="group.label" />
            </el-select>
          </el-form-item>
          <el-form-item :label="`生产需求量 D（${selectedUnit}）`" prop="requested_weight" required>
            <el-input-number
              v-model="form.requested_weight"
              class="full-width"
              :min="quantityMin(selectedUnit)"
              :max="quantityMax(selectedUnit)"
              :precision="quantityPrecision(selectedUnit)"
              :controls="false"
              :placeholder="isPackaging ? '实际生产使用数量（整数）' : '实际生产使用量'"
              :disabled="previewLoading || saving"
            />
          </el-form-item>
          <el-form-item label="领用业务时间" prop="issued_at" required>
            <el-date-picker
              v-model="form.issued_at"
              class="full-width"
              type="datetime"
              :value-format="DATETIME_VALUE_FORMAT"
              :disabled-date="disableFutureDate"
              placeholder="可补录过去时间，不允许未来时间"
              :disabled="previewLoading || saving"
            />
          </el-form-item>
          <el-form-item label="领用操作人">
            <OperatorSelect
              v-model="operatorValue"
              :employees="operatorEmployees"
              :admin-name="operatorAdminName"
              :loading="operatorLoading"
              :disabled="previewLoading || saving"
              @change="handleOperatorChange"
            />
          </el-form-item>
          <el-form-item label="领用备注（选填）" prop="remark">
            <el-input v-model="form.remark" type="textarea" :rows="1" maxlength="500" resize="none" :disabled="saving" />
          </el-form-item>
        </el-form>

        <el-alert v-if="previewError" class="result-alert" type="error" :title="previewError" show-icon :closable="false" />
        <el-alert
          v-else-if="previewInvalidated"
          class="result-alert"
          type="warning"
          title="原料、需求量或业务时间已变化，旧方案已失效，请重新试算"
          show-icon
          :closable="false"
        />

        <section v-if="preview" class="preview-section" aria-label="试算方案">
          <div class="preview-heading">
            <span>试算方案</span>
            <el-tag :type="preview.can_issue ? 'success' : 'danger'" effect="plain" size="small">
              {{ preview.can_issue ? '库存充足' : '存在缺口' }}
            </el-tag>
          </div>
          <div class="preview-metrics">
            <div class="metric metric--primary">
              <span>需求量 D</span>
              <strong class="numeric">{{ formatWeight(preview.requested_weight, selectedUnit) }} <small>{{ selectedUnit }}</small></strong>
            </div>
            <div class="metric metric--primary">
              <span>实际领取 W</span>
              <strong class="numeric">{{ formatWeight(preview.actual_weight, selectedUnit) }} <small>{{ selectedUnit }}</small></strong>
            </div>
            <div class="metric metric--warning">
              <span>应退 R</span>
              <strong class="numeric">{{ formatWeight(preview.expected_return_weight, selectedUnit) }} <small>{{ selectedUnit }}</small></strong>
            </div>
            <div class="metric">
              <span>时点可用量</span>
              <strong class="numeric">{{ formatWeight(preview.total_available_weight, selectedUnit) }} <small>{{ selectedUnit }}</small></strong>
            </div>
            <div v-if="hasShortage" class="metric metric--full metric--danger">
              <span>库存缺口</span>
              <strong class="numeric">{{ formatWeight(preview.shortage_weight, selectedUnit) }} <small>{{ selectedUnit }}</small></strong>
            </div>
          </div>
          <el-alert
            v-if="hasShortage"
            class="result-alert preview-alert"
            type="error"
            :title="`可用库存不足，缺口 ${formatWeight(preview.shortage_weight, selectedUnit)} ${selectedUnit}，不能确认领用`"
            show-icon
            :closable="false"
          />
          <el-alert
            v-if="preview.sample_adjustments.length"
            class="result-alert preview-alert"
            type="warning"
            :title="sampleAdjustmentText(preview.sample_adjustments)"
            show-icon
            :closable="false"
          />

          <div class="preview-section-title">
            <span>包装领取顺序</span>
            <span>{{ preview.packages.length }} 个包装</span>
          </div>
          <div v-if="preview.packages.length" class="preview-package-list">
            <el-tooltip
              v-for="row in preview.packages"
              :key="row.package_id"
              placement="left"
              :show-after="150"
              :hide-after="0"
            >
              <template #content>
                <div class="preview-tooltip">
                  <div><span>原料：</span>{{ row.material_code }} / {{ row.material_name }}</div>
                  <div><span>批次：</span>{{ row.lot_number }}</div>
                  <div><span>规格：</span>{{ formatWeight(row.package_weight, selectedUnit) }} {{ selectedUnit }}/包</div>
                  <div><span>入库时间：</span>{{ formatDateTime(row.received_at) }}</div>
                  <div><span>有效期：</span>{{ formatDate(row.expiry_date) }}</div>
                  <div><span>时点余量：</span>{{ formatWeight(row.current_weight, selectedUnit) }} {{ selectedUnit }}</div>
                  <div><span>本次领取：</span>{{ formatWeight(row.issue_weight, selectedUnit) }} {{ selectedUnit }}</div>
                  <div><span>包装状态：</span>{{ row.opened ? '已开封' : '未开封' }} · 第 {{ row.package_no }} 包</div>
                </div>
              </template>
              <div class="preview-package-row">
                <div class="preview-package-row__main">
                  <span class="preview-seq numeric">{{ row.sequence_no }}</span>
                  <span class="preview-name">{{ row.material_name }}</span>
                  <span class="preview-weight numeric">{{ formatWeight(row.issue_weight, selectedUnit) }} {{ selectedUnit }}</span>
                </div>
                <div class="preview-package-row__sub">
                  <span class="preview-lot numeric">{{ row.lot_number }}</span>
                  <span class="numeric">第 {{ row.package_no }} 包 · {{ row.opened ? '已开封' : '未开封' }}</span>
                </div>
              </div>
            </el-tooltip>
          </div>
          <p v-else class="panel-hint">当前没有可用于该需求的包装</p>
          <p class="panel-hint preview-note">
            按上次退料同批次同包装优先 → 批次入库时间升序 → 同批次已开封优先自动选包；W - D = R。
          </p>
        </section>
      </div>

      <div class="workspace-panel__footer">
        <el-alert v-if="submitError" class="result-alert" type="error" :title="submitError" show-icon :closable="false" />
        <p v-if="preview" class="panel-hint">确认后由后端按该时点重新计算并锁定包装，旧版本保留用于审计。</p>
        <el-button
          v-if="!preview"
          type="primary"
          class="full-width"
          :loading="previewLoading"
          :disabled="!canPreview"
          @click="runPreview"
        >
          {{ previewLoading ? '正在试算…' : '试算包装方案' }}
        </el-button>
        <el-button
          v-else
          type="primary"
          class="full-width"
          :loading="saving"
          :disabled="!canConfirm"
          @click="confirmIssue"
        >
          {{ saving ? '正在过账…' : '确认领用过账' }}
        </el-button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.panel-loading {
  margin-bottom: 8px;
  color: var(--text-muted);
  font-size: 12px;
}

.permission-hint {
  margin-bottom: 8px;
  color: var(--color-warning);
}

.preview-section {
  margin-top: 4px;
  padding-top: 10px;
  border-top: 1px solid var(--border-color);
}

.preview-heading,
.preview-section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
  color: var(--text-strong);
  font-size: 12px;
  font-weight: 650;
}

.preview-section-title {
  margin-top: 10px;
  color: var(--text-muted);
  font-weight: 600;
}

.preview-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}

.metric {
  min-width: 0;
  padding: 6px 8px;
  border: 1px solid var(--border-color);
  border-top: 2px solid transparent;
  border-radius: 4px;
  background: #fff;
}

.metric span {
  display: block;
  color: var(--text-muted);
  font-size: 11px;
}

.metric strong {
  display: block;
  margin-top: 1px;
  color: var(--text-strong);
  font-size: 14px;
  line-height: 1.35;
}

.metric small {
  color: var(--text-muted);
  font-family: "Microsoft YaHei", sans-serif;
  font-size: 10px;
  font-weight: 500;
}

.metric--full {
  grid-column: 1 / -1;
}

.metric--primary {
  border-top-color: var(--color-primary);
}

.metric--primary strong {
  color: var(--color-primary-dark);
}

.metric--warning {
  border-top-color: var(--color-warning);
}

.metric--warning strong {
  color: var(--color-warning);
}

.metric--danger {
  border-top-color: var(--color-danger);
}

.metric--danger strong {
  color: var(--color-danger);
}

.preview-alert {
  margin-top: 8px;
  margin-bottom: 0;
}

.preview-package-list {
  border: 1px solid var(--border-color);
  border-radius: 4px;
  overflow: hidden;
}

.preview-package-row {
  padding: 4px 8px;
  border-bottom: 1px solid var(--border-color);
  font-size: 12px;
}

.preview-package-row:last-child {
  border-bottom: 0;
}

.preview-package-row:hover {
  background: var(--surface-muted);
}

.preview-package-row__main,
.preview-package-row__sub {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.preview-package-row__sub {
  justify-content: space-between;
  margin-top: 1px;
  color: var(--text-muted);
  font-size: 11px;
}

.preview-seq {
  display: inline-grid;
  place-items: center;
  width: 16px;
  height: 16px;
  flex: 0 0 16px;
  border-radius: 50%;
  background: var(--color-primary-soft);
  color: var(--color-primary-dark);
  font-size: 10px;
  font-weight: 650;
}

.preview-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  color: var(--text-strong);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.preview-weight {
  flex: 0 0 auto;
  color: var(--color-primary-dark);
  font-weight: 650;
}

.preview-lot {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.preview-note {
  margin-top: 6px;
}

.preview-tooltip {
  display: flex;
  flex-direction: column;
  gap: 2px;
  line-height: 1.5;
}

.preview-tooltip span {
  color: rgba(255, 255, 255, 0.72);
}

.result-summary {
  margin-top: 4px;
  border: 1px solid var(--border-color);
  border-radius: 4px;
}

.result-summary > div {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding: 5px 8px;
  border-bottom: 1px solid var(--border-color);
  font-size: 12px;
}

.result-summary > div:last-child {
  border-bottom: 0;
}

.result-summary span {
  color: var(--text-muted);
}

.result-summary strong,
.result-summary > div > .numeric {
  color: var(--text-strong);
  font-weight: 600;
  text-align: right;
  overflow-wrap: anywhere;
}

.summary-hint {
  margin-top: 8px;
}
</style>
