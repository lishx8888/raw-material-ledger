<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import dayjs from 'dayjs'
import type { FormInstance, FormRules } from 'element-plus'
import { createIssue, previewIssue } from '../api/operations'
import { useOperationOperator } from '../composables/useOperationOperator'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import OperatorSelect from './OperatorSelect.vue'
import { useAuthStore } from '../stores/auth'
import type { IssuePreview, IssueRecord, Material, ReturnOrder } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { DATETIME_VALUE_FORMAT, defaultIssueDateTimeValue, disableFutureDate, formatDate, formatDateTime, formatWeight, isWeightGreaterThan, normalizeWeight, quantityMax, quantityMin, quantityPrecision } from '../utils/format'
import { effectivePackagingKind, groupMaterialsByName, issueOperationTypeForMaterial, materialUnit } from '../utils/materials'
import IssueDetailContent from './IssueDetailContent.vue'
import WeightMetrics from './WeightMetrics.vue'

const props = defineProps<{ modelValue: boolean; materials: Material[]; restoreReturn?: ReturnOrder | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()
const auth = useAuthStore()
const formRef = ref<FormInstance>()
const form = reactive({ material_id: null as number | null, requested_weight: null as number | null, issued_at: defaultIssueDateTimeValue(), remark: '' })
const preview = ref<IssuePreview | null>(null)
const previewLoading = ref(false)
const previewError = ref('')
const previewInvalidated = ref(false)
const saving = ref(false)
const submitError = ref('')
const created = ref<IssueRecord | null>(null)
function currentIssueOperationType() {
  const group = groupMaterialsByName(props.materials).find((item) =>
    item.members.some((member) => member.id === form.material_id),
  )
  return issueOperationTypeForMaterial(group?.representative || props.restoreReturn?.material || null)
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
const visible = computed({ get: () => props.modelValue, set: (value) => emit('update:modelValue', value) })
const activeGroups = computed(() => groupMaterialsByName(props.materials).filter((group) => group.active))
const selectedGroup = computed(() => activeGroups.value.find((group) => group.members.some((item) => item.id === form.material_id)) || null)
const selectedUnit = computed(() => materialUnit(preview.value?.material || selectedGroup.value?.representative))
const isPackaging = computed(() => (preview.value?.material || selectedGroup.value?.representative)?.material_category === 'PACKAGING')
const canPost = computed(() => auth.hasPermission('issue.create'))
const canPreview = computed(() => Boolean(form.material_id && form.requested_weight && form.requested_weight > 0 && form.issued_at && (!isPackaging.value || Number.isInteger(form.requested_weight))) && !previewLoading.value && !saving.value)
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
  const restored = props.restoreReturn
  const restoredGroup = restored
    ? groupMaterialsByName(props.materials).find((group) => group.members.some((item) => item.id === restored.material.id))
    : null
  form.material_id = restoredGroup?.representative.id ?? restored?.material.id ?? null
  form.requested_weight = restored?.issue_requested_weight ? Number(restored.issue_requested_weight) : null
  form.issued_at = restored?.issue_issued_at
    ? dayjs(restored.issue_issued_at).format(DATETIME_VALUE_FORMAT)
    : defaultIssueDateTimeValue(effectivePackagingKind(selectedGroup.value?.representative))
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
  } catch { return }
  saving.value = true
  try {
    created.value = await createIssue({
      request_id: requestId.value,
      material_id: form.material_id,
      requested_weight: normalizeWeight(form.requested_weight) as string,
      issued_at: form.issued_at || null,
      remark: form.remark.trim() || null,
      restore_return_id: props.restoreReturn?.id || null,
      ...operatorPayload(),
    })
    ElMessage.success('领用过账成功，以下为后端实际结果')
    regenerate()
    emit('saved')
  } catch (error) {
    submitError.value = `${getErrorMessage(error, '领用过账失败')}。相同内容可保留请求标识重试；修改内容后会自动更换。`
  } finally {
    saving.value = false
  }
}

watch(() => [form.material_id, form.requested_weight, form.issued_at], invalidatePreview)
watch(() => props.modelValue, (open) => { if (open) reset() })

onMounted(() => {
  void loadOperators()
})
</script>

<template>
  <el-drawer v-model="visible" size="960px" :title="created ? '领用过账结果' : (restoreReturn ? '补录领用并恢复退料' : '新建领用')" :close-on-click-modal="false">
    <template v-if="!created">
      <section class="issue-step">
        <div class="issue-step__heading"><span>01</span><div><h3>录入生产需求</h3><p>按原料名称统一领用；原料名称或需求量变化后，旧试算结果立即失效。</p></div></div>
        <el-alert type="info" title="领用按原料名称统一：同名不同编码的可用包装会一起按完整包装自动选包，无需指定具体编码；包装规格以批次实际规格为准。" show-icon :closable="false" />
        <el-alert v-if="restoreReturn" type="warning" :title="`将恢复原领用单号 ${restoreReturn.issue_order_no}，并重新关联退料单 ${restoreReturn.order_no}；退料数量按新领用方案自动重算。`" show-icon :closable="false" style="margin-bottom: 16px" />
        <el-alert v-if="!canPost" type="info" title="当前角色可试算和查看方案，但仅系统管理员、仓库管理员和生产/乳化员可确认过账" show-icon :closable="false" />
        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="runPreview">
          <div class="form-grid">
            <el-form-item label="启用原料名称" prop="material_id" required>
              <el-select v-model="form.material_id" class="full-control" filterable placeholder="选择领用原料名称（同名不同编码自动选包）" :disabled="Boolean(restoreReturn) || previewLoading || saving" @change="handleMaterialChange">
                <el-option v-for="group in activeGroups" :key="group.representative.id" :value="group.representative.id" :label="group.label" />
              </el-select>
            </el-form-item>
            <el-form-item :label="`生产需求量 D（${selectedUnit}）`" prop="requested_weight" required>
              <el-input-number v-model="form.requested_weight" class="full-control" :min="quantityMin(selectedUnit)" :max="quantityMax(selectedUnit)" :precision="quantityPrecision(selectedUnit)" :controls="false" :placeholder="isPackaging ? '实际生产使用数量（整数）' : '实际生产使用量'" :disabled="previewLoading || saving" />
            </el-form-item>
            <el-form-item label="领用业务时间" prop="issued_at" required class="form-grid__full">
              <el-date-picker v-model="form.issued_at" class="full-control" type="datetime" :value-format="DATETIME_VALUE_FORMAT" :disabled-date="disableFutureDate" placeholder="可补录过去时间，不允许未来时间" :disabled="previewLoading || saving" />
            </el-form-item>
            <el-form-item label="领用操作人" class="form-grid__full">
              <OperatorSelect
                v-model="operatorValue"
                :employees="operatorEmployees"
                :admin-name="operatorAdminName"
                :loading="operatorLoading"
                :disabled="previewLoading || saving"
                @change="handleOperatorChange"
              />
            </el-form-item>
            <el-form-item label="领用备注（选填）" prop="remark" class="form-grid__full">
              <el-input v-model="form.remark" type="textarea" :rows="2" maxlength="500" show-word-limit :disabled="saving" />
            </el-form-item>
          </div>
          <el-button type="primary" :loading="previewLoading" :disabled="!canPreview" @click="runPreview">{{ previewLoading ? '正在试算…' : '试算包装方案' }}</el-button>
        </el-form>
        <el-alert type="info" title="历史补录会按业务时点库存重放，自动重排后续领用并联动重算退料；旧版本保留用于审计，库存不足时整笔拒绝。" show-icon :closable="false" />
      </section>

      <el-alert v-if="previewError" type="error" :title="previewError" show-icon :closable="false" />
      <el-alert v-else-if="previewInvalidated" type="warning" title="原料或需求量已变化，旧方案不可再用于过账，请重新试算" show-icon :closable="false" />

      <section v-if="preview" class="issue-step issue-step--preview">
        <div class="issue-step__heading"><span>02</span><div><h3>核对试算方案</h3><p>同名各编码的可用包装一起按先进先出（入库时间先后）及包装规则生成，优先领用上次退料的同批次同包装，用完再开下一包装，W - D = R。</p></div></div>
        <WeightMetrics :unit="selectedUnit" :items="[
          { label: '需求量 D', value: preview.requested_weight, tone: 'primary' },
          { label: '实际领取 W', value: preview.actual_weight, tone: 'primary' },
          { label: '应退 R', value: preview.expected_return_weight, tone: 'warning' },
          { label: '时点可用量', value: preview.total_available_weight },
          { label: '库存缺口', value: preview.shortage_weight, tone: hasShortage ? 'danger' : 'neutral' },
        ]" />
        <el-alert v-if="hasShortage" class="preview-alert" type="error" :title="`可用库存不足，缺口 ${formatWeight(preview.shortage_weight, selectedUnit)} ${selectedUnit}，不能确认领用`" show-icon :closable="false" />
        <el-alert v-else class="preview-alert" type="success" title="该时点试算库存充足；正式过账仍由后端重新计算" show-icon :closable="false" />
        <el-alert v-if="preview.sample_adjustments.length" class="preview-alert" type="warning" :title="sampleAdjustmentText(preview.sample_adjustments)" show-icon :closable="false" />
        <el-table :data="preview.packages" row-key="package_id" size="small" max-height="400">
          <el-table-column prop="sequence_no" label="顺序" width="64" align="center" />
          <el-table-column label="原料 / 规格" min-width="170">
            <template #default="{ row }">
              <span class="cell-primary">{{ row.material_code }} / {{ row.material_name }}</span>
              <span class="cell-secondary">{{ formatWeight(row.package_weight, selectedUnit) }} {{ selectedUnit }}/包</span>
            </template>
          </el-table-column>
          <el-table-column prop="lot_number" label="批次" min-width="136" />
          <el-table-column label="入库时间" width="148"><template #default="{ row }"><span class="numeric">{{ formatDateTime(row.received_at) }}</span></template></el-table-column>
          <el-table-column label="有效期" width="112"><template #default="{ row }"><span class="numeric">{{ formatDate(row.expiry_date) }}</span></template></el-table-column>
          <el-table-column label="包装" width="88"><template #default="{ row }">第 {{ row.package_no }} 包</template></el-table-column>
          <el-table-column :label="`时点余量（${selectedUnit}）`" width="136" align="right"><template #default="{ row }"><span class="numeric">{{ formatWeight(row.current_weight, selectedUnit) }}</span></template></el-table-column>
          <el-table-column :label="`本次领取（${selectedUnit}）`" width="136" align="right"><template #default="{ row }"><span class="weight-value">{{ formatWeight(row.issue_weight, selectedUnit) }}</span></template></el-table-column>
          <el-table-column label="包装状态" width="88" align="center"><template #default="{ row }">{{ row.opened ? '已开封' : '未开封' }}</template></el-table-column>
          <template #empty><div class="empty-hint">当前没有可用于该需求的包装</div></template>
        </el-table>
      </section>

      <section v-if="preview" class="issue-confirm">
        <div><h3>03 确认过账</h3><p>请求标识与原料、需求量、备注绑定。后端会重新试算并锁定包装，前端不直接修改库存。</p></div>
        <el-button type="primary" :loading="saving" :disabled="!canConfirm" @click="confirmIssue">{{ saving ? '正在过账…' : '确认领用过账' }}</el-button>
      </section>
      <el-alert v-if="submitError" type="error" :title="submitError" show-icon :closable="false" />
    </template>

    <template v-else>
      <el-alert type="success" :title="`真实领用单 ${created.order_no} 已生成`" show-icon :closable="false" class="created-alert" />
      <el-alert v-if="created.sample_adjustments.length" type="warning" :title="sampleAdjustmentText(created.sample_adjustments)" show-icon :closable="false" class="created-alert" />
      <IssueDetailContent :issue="created" />
      <div class="created-actions"><el-button type="primary" @click="reset">继续新建领用</el-button><el-button @click="visible = false">关闭并查看列表</el-button></div>
    </template>
  </el-drawer>
</template>

<style scoped>
.full-control { width: 100%; }
.issue-step { padding-bottom: 20px; margin-bottom: 16px; border-bottom: 1px solid var(--border-color); }
.issue-step__heading { display: flex; align-items: flex-start; gap: 12px; margin-bottom: 16px; }
.issue-step__heading > span { display: grid; place-items: center; width: 32px; height: 32px; flex: 0 0 32px; border: 1px solid var(--color-primary); border-radius: 4px; color: var(--color-primary); font-family: Consolas, monospace; font-weight: 650; }
.issue-step__heading h3, .issue-confirm h3 { margin: 0; color: var(--text-strong); font-size: 16px; }
.issue-step__heading p, .issue-confirm p { margin: 2px 0 0; color: var(--text-muted); font-size: 12px; }
.issue-step .el-alert { margin-bottom: 16px; }
.issue-step--preview { margin-top: 16px; }
.preview-alert { margin: 12px 0; }
.issue-confirm { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 16px; padding: 16px; border-left: 4px solid var(--color-primary); background: var(--color-primary-soft); }
.created-alert { margin-bottom: 16px; }
.created-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 24px; padding-top: 16px; border-top: 1px solid var(--border-color); }
@media (max-width: 640px) { .issue-confirm { align-items: stretch; flex-direction: column; } }
</style>
