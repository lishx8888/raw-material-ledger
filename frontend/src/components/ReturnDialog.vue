<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import dayjs from 'dayjs'
import { ElMessage, ElMessageBox } from 'element-plus'
import { returnIssue } from '../api/operations'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import { useAuthStore } from '../stores/auth'
import type { IssueRecord } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { currentDateTimeValue, DATETIME_VALUE_FORMAT, defaultReturnDateTimeValue, disableAfterLimit, formatDateTime, formatWeight, isWeightGreaterThan, returnTimeLimit } from '../utils/format'
import IssueDetailContent from './IssueDetailContent.vue'

const props = defineProps<{ modelValue: boolean; issue: IssueRecord | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()
const auth = useAuthStore()
const remark = ref('')
const returnedAt = ref(currentDateTimeValue())
const saving = ref(false)
const error = ref('')
const result = ref<IssueRecord | null>(null)
const visible = computed({ get: () => props.modelValue, set: (value) => emit('update:modelValue', value) })
const canReturn = computed(() => auth.hasRole(['ADMIN', 'WAREHOUSE']) && props.issue?.status === 'ISSUED')
const returnLimit = computed(() => returnTimeLimit(props.issue?.issued_at))
const disabledDate = computed(() => disableAfterLimit(returnLimit.value))
const returnedAtError = computed(() => {
  if (!returnedAt.value) return ''
  const value = dayjs(returnedAt.value)
  if (!value.isValid()) return '退料时间格式不正确'
  if (props.issue?.issued_at && value.isBefore(dayjs(props.issue.issued_at))) return '退料时间不得早于原领用时间'
  if (value.isAfter(dayjs(returnLimit.value))) return props.issue?.issued_at ? '退料时间不得晚于原领用时间的次日' : '退料时间不得晚于当前时间'
  return ''
})
const isFutureReturn = computed(() => Boolean(returnedAt.value) && dayjs(returnedAt.value).isAfter(dayjs()))
const canSubmit = computed(() => canReturn.value && Boolean(returnedAt.value) && !returnedAtError.value && !saving.value)
const lastConsumed = computed(() => props.issue?.packages.filter((item) => isWeightGreaterThan(item.weight, '0')).at(-1) || null)
const lastLotExpired = computed(() => Boolean(lastConsumed.value?.expiry_date && returnedAt.value && dayjs(returnedAt.value).format('YYYY-MM-DD') > lastConsumed.value.expiry_date))
const { requestId, regenerate } = usePayloadRequestId(() => ({ issue_id: props.issue?.id, returned_at: returnedAt.value || null, remark: remark.value.trim() || null }), visible)

async function submit() {
  if (!props.issue || !canSubmit.value) return
  error.value = ''
  try {
    await ElMessageBox.confirm(
      `确认按业务时间 ${formatDateTime(returnedAt.value)}、应退重量 ${formatWeight(props.issue.expected_return_weight)} kg 完成退料？系统会重放历史并联动重排后续领退料。余料归入当前方案最后消耗批次 ${lastConsumed.value?.lot_number || '—'}，最终批次与数量以后端结果为准。${lastLotExpired.value ? '该时点批次已过期，将同时生成 EXPIRED 流水。' : ''}`,
      '确认退料过账',
      { confirmButtonText: '确认退料', cancelButtonText: '返回检查', type: 'warning' },
    )
  } catch { return }
  saving.value = true
  try {
    result.value = await returnIssue(props.issue.id, { request_id: requestId.value, returned_at: returnedAt.value || null, remark: remark.value.trim() || null })
    ElMessage.success('退料完成，以下为后端实际结果')
    regenerate()
    emit('saved')
  } catch (reason) {
    error.value = `${getErrorMessage(reason, '退料失败')}。相同内容重试保留请求标识，修改时间或备注后会自动更换。`
  } finally { saving.value = false }
}

function defaultReturnedAt(issue: IssueRecord | null): string {
  const candidate = dayjs(defaultReturnDateTimeValue(issue?.issued_at))
  const limit = dayjs(returnTimeLimit(issue?.issued_at))
  return (candidate.isAfter(limit) ? limit : candidate).format(DATETIME_VALUE_FORMAT)
}

watch(() => props.modelValue, (open) => {
  if (open) { remark.value = ''; returnedAt.value = defaultReturnedAt(props.issue); error.value = ''; result.value = null; regenerate() }
})
</script>

<template>
  <el-dialog v-model="visible" width="920px" :title="result ? '退料过账结果' : `退料登记 · ${issue?.order_no || ''}`" :close-on-click-modal="false">
    <template v-if="issue && !result">
      <el-alert type="info" title="退料量由后端按原领用单应退重量计算，界面不允许输入或修改退料量" show-icon :closable="false" class="return-alert" />
      <el-alert v-if="lastLotExpired" type="warning" :title="`最后消耗批次 ${lastConsumed?.lot_number} 已过期：确认后将生成 RETURN 与 EXPIRED 流水，余料不会回到可用库存`" show-icon :closable="false" class="return-alert" />
      <el-alert v-else type="info" :title="`跨批次余料统一归入最后消耗批次 ${lastConsumed?.lot_number || '—'}，不回到其他批次`" show-icon :closable="false" class="return-alert" />
      <IssueDetailContent :issue="issue" />
      <el-alert v-if="isFutureReturn" type="warning" title="退料时间晚于当前时间：该退料会立即计入当前库存余额与单据状态，余额由整条事件链重放得出，不区分未来时点。" show-icon :closable="false" class="return-alert" />
      <el-form label-position="top" class="return-form" @submit.prevent="submit">
        <el-form-item label="退料业务时间" required><el-date-picker v-model="returnedAt" type="datetime" :value-format="DATETIME_VALUE_FORMAT" :disabled-date="disabledDate" placeholder="不得早于原领用时间，也不得晚于原领用时间的次日" :disabled="saving" style="width: 100%" /></el-form-item>
        <el-alert type="info" title="可补录过去退料；后端按该时点重放并联动重排后续领退料，保留旧版本。退料时间不得早于原领用时间，最晚可登记到原领用时间的次日。" show-icon :closable="false" class="return-alert" />
        <el-form-item label="退料备注（选填）"><el-input v-model="remark" type="textarea" :rows="3" maxlength="500" show-word-limit :disabled="saving" /></el-form-item>
      </el-form>
      <el-alert v-if="returnedAtError" type="error" :title="returnedAtError" show-icon :closable="false" class="return-alert" />
      <el-alert v-if="!canReturn" type="warning" title="当前角色或单据状态不允许退料；仅 ADMIN/WAREHOUSE 可处理 ISSUED 状态领用单" show-icon :closable="false" />
      <el-alert v-if="error" type="error" :title="error" show-icon :closable="false" />
    </template>
    <template v-else-if="result">
      <el-alert type="success" :title="`真实退料单 ${result.return_order?.order_no || ''} 已生成，实际退料 ${formatWeight(result.return_order?.return_weight)} kg`" show-icon :closable="false" class="return-alert" />
      <IssueDetailContent :issue="result" />
    </template>
    <template #footer>
      <template v-if="!result"><el-button :disabled="saving" @click="visible = false">取消</el-button><el-button type="primary" :loading="saving" :disabled="!canSubmit" @click="submit">{{ saving ? '正在过账…' : '确认退料' }}</el-button></template>
      <el-button v-else type="primary" @click="visible = false">关闭并查看列表</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>.return-alert { margin-bottom: 12px; }.return-form { margin-top: 20px; padding-top: 16px; border-top: 1px solid var(--border-color); }</style>
