<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { updateInbound } from '../api/resources'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import type { InboundListItem, InboundUpdate } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { DATETIME_VALUE_FORMAT, disableFutureDate, formatWeight, normalizeWeight, toDateTimeValue } from '../utils/format'
import { DEFAULT_CORRECTION_REASON, packagingCountLabel } from '../utils/labels'

const props = defineProps<{ modelValue: boolean; inbound: InboundListItem | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

type InboundChanges = Omit<InboundUpdate, 'request_id' | 'reason'>

const formRef = ref<FormInstance>()
const saving = ref(false)
const serverError = ref('')
const form = reactive({
  received_at: '',
  package_weight: null as number | null,
  package_count: null as number | null,
  reason: DEFAULT_CORRECTION_REASON,
})
const origin = reactive({
  receivedAt: '',
  packageWeight: null as string | null,
  packageCount: null as number | null,
})

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
const isInitialInbound = computed(() => Boolean(props.inbound?.order_no.startsWith('INI')))

const changes = computed<InboundChanges>(() => {
  if (!props.inbound) return {}
  const result: InboundChanges = {}
  if (form.received_at && form.received_at !== origin.receivedAt) result.received_at = form.received_at
  const weight = normalizeWeight(form.package_weight)
  if (weight !== null && weight !== origin.packageWeight) result.package_weight = weight
  if (form.package_count !== null && form.package_count !== origin.packageCount) {
    result.package_count = form.package_count
  }
  return result
})
const hasChanges = computed(() => Object.keys(changes.value).length > 0)
const { requestId, regenerate } = usePayloadRequestId(
  () => ({ ...changes.value, reason: form.reason.trim() }),
  visible,
)

const rules: FormRules = {
  received_at: [{ required: true, message: '请选择入库时间', trigger: 'change' }],
  package_weight: [
    {
      required: true,
      validator: (_rule, value: number | null, callback) => {
        if (value === null || value <= 0) callback(new Error('请输入大于0的包装规格（kg/包）'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
  package_count: [
    {
      required: true,
      validator: (_rule, value: number | null, callback) => {
        if (!value || !Number.isInteger(value) || value <= 0) {
          callback(new Error('请输入大于0的整数包装数量'))
        } else callback()
      },
      trigger: 'blur',
    },
  ],
  reason: [
    {
      required: true,
      validator: (_rule, value: string, callback) => {
        if (!value || !value.trim()) callback(new Error('请填写更正原因'))
        else callback()
      },
      trigger: 'blur',
    },
    { max: 500, message: '更正原因不能超过500个字符', trigger: 'blur' },
  ],
}

function resetForm() {
  const inbound = props.inbound
  serverError.value = ''
  form.reason = DEFAULT_CORRECTION_REASON
  form.received_at = inbound ? toDateTimeValue(inbound.received_at) : ''
  origin.receivedAt = form.received_at
  form.package_weight = inbound ? Number(inbound.package_weight) : null
  form.package_count = inbound ? inbound.package_count : null
  origin.packageWeight = inbound ? normalizeWeight(inbound.package_weight) : null
  origin.packageCount = inbound ? inbound.package_count : null
  regenerate()
  formRef.value?.clearValidate()
}

async function submit() {
  if (saving.value || !props.inbound) return
  serverError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  if (!hasChanges.value) {
    ElMessage.warning('未修改任何字段，无需提交')
    return
  }
  const inbound = props.inbound
  const packageType = form.package_count ? packagingCountLabel(form.package_count) : '—'
  try {
    await ElMessageBox.confirm(
      `确认更正入库单 ${inbound.order_no}（${inbound.material.code} / ${inbound.material.name}，批号 ${inbound.lot_number}，包装 ${packageType}：${formatWeight(form.package_weight)} kg/包 × ${form.package_count ?? '—'} 包）？提交后将按新值重放该原料全部流水，后续领用/退料可能自动重排，旧版本保留用于审计。`,
      '确认更正入库单',
      { confirmButtonText: '确认更正', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await updateInbound(inbound.id, { request_id: requestId.value, reason: form.reason.trim(), ...changes.value })
    ElMessage.success('入库单已更正')
    visible.value = false
    emit('saved')
    regenerate()
  } catch (error) {
    serverError.value = getErrorMessage(error, '入库单更正失败')
  } finally {
    saving.value = false
  }
}

function beforeClose(done: () => void) {
  if (!saving.value) done()
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) resetForm()
  },
)
</script>

<template>
  <el-dialog
    v-model="visible"
    width="720px"
    :title="`编辑入库单 · ${inbound?.order_no || ''}`"
    :close-on-click-modal="false"
    :before-close="beforeClose"
  >
    <el-alert v-if="serverError" class="dialog-error" type="error" :title="serverError" show-icon :closable="false" />
    <el-alert
      v-if="isInitialInbound"
      class="dialog-error"
      type="warning"
      title="期初库存单（INI 开头）不支持编辑"
      show-icon
      :closable="false"
    />
    <template v-if="inbound">
      <el-alert
        class="dialog-error"
        type="warning"
        title="只提交本次修改的字段；包装数量为 1 视为单独包装，大于 1 视为整包装，保存后将按新值重放该原料全部流水，后续领用/退料可能自动重排，旧版本保留用于审计。"
        show-icon
        :closable="false"
      />
      <p class="edit-target">
        <span class="numeric">{{ inbound.order_no }}</span>
        · {{ inbound.material.code }} / {{ inbound.material.name }}
        · 原料/包材批号 {{ inbound.lot_number }}
        · {{ packagingCountLabel(inbound.package_count) }}
      </p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <div class="form-grid">
          <el-form-item label="入库时间" prop="received_at" class="form-grid__full">
            <el-date-picker
              v-model="form.received_at"
              class="full-width-control"
              type="datetime"
              :value-format="DATETIME_VALUE_FORMAT"
              :disabled-date="disableFutureDate"
              :clearable="false"
              placeholder="不得晚于当前时间"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="包装规格（kg/包）" prop="package_weight">
            <el-input-number
              v-model="form.package_weight"
              class="full-width-control"
              :min="0.001"
              :max="99999999999.999"
              :precision="3"
              :controls="false"
              :disabled="saving"
            />
          </el-form-item>
          <el-form-item label="包装数量（包）" prop="package_count">
            <el-input-number
              v-model="form.package_count"
              class="full-width-control"
              :min="1"
              :max="100000"
              :precision="0"
              :controls="false"
              :disabled="saving"
            />
          </el-form-item>
          <p class="form-help form-grid__full">
            包装数量改为 1 时批次为单独包装，大于 1 时为整包装；表单只提交发生变化的字段。
          </p>
          <el-form-item label="更正原因" prop="reason" class="form-grid__full">
            <el-input
              v-model="form.reason"
              type="textarea"
              :rows="3"
              maxlength="500"
              show-word-limit
              placeholder="默认“录入错误”，可补充具体原因（≤500 字）"
              :disabled="saving"
            />
          </el-form-item>
        </div>
      </el-form>
    </template>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="saving || !inbound || isInitialInbound || !hasChanges"
        @click="submit"
      >
        {{ saving ? '正在更正…' : '保存更正' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.full-width-control {
  width: 100%;
}

.edit-target {
  margin: 0 0 16px;
  color: var(--text-muted);
  font-size: 12px;
}
</style>
