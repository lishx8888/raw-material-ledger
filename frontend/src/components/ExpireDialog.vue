<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { expireLot } from '../api/operations'
import { usePayloadRequestId } from '../composables/usePayloadRequestId'
import type { ExpiryLot, LotDetail } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { addWeight, currentDateTimeValue, DATETIME_VALUE_FORMAT, disableFutureDate, formatDateTime, formatWeight } from '../utils/format'

const props = defineProps<{ modelValue: boolean; item: ExpiryLot | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [result: LotDetail] }>()
const remark = ref('')
const expiredAt = ref(currentDateTimeValue())
const saving = ref(false)
const error = ref('')
const visible = computed({ get: () => props.modelValue, set: (value) => emit('update:modelValue', value) })
const processWeight = computed(() => props.item ? addWeight(props.item.lot.available_weight, props.item.lot.pending_sample_weight) : null)
const { requestId, regenerate } = usePayloadRequestId(() => ({ lot_id: props.item?.lot.id, expired_at: expiredAt.value || null, remark: remark.value.trim() || null }), visible)

async function submit() {
  if (!props.item || saving.value || !expiredAt.value || props.item.expiry_status !== 'EXPIRED_PENDING') return
  error.value = ''
  try {
    await ElMessageBox.confirm(
      `确认按业务时间 ${formatDateTime(expiredAt.value)} 处理批次 ${props.item.lot.lot_number}？当前待处理参考量为 ${formatWeight(processWeight.value)} kg；后端会按历史时点重算并重排后续领退料，实际数量以重放结果为准。`,
      '确认过期处理',
      { confirmButtonText: '确认过期处理', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch { return }
  saving.value = true
  try {
    const result = await expireLot(props.item.lot.id, { request_id: requestId.value, expired_at: expiredAt.value || null, remark: remark.value.trim() || null })
    ElMessage.success('过期处理完成')
    regenerate()
    visible.value = false
    emit('saved', result)
  } catch (reason) {
    error.value = `${getErrorMessage(reason, '过期处理失败')}。相同内容重试保留请求标识，修改时间或备注后会自动更换。`
  } finally { saving.value = false }
}

watch(() => props.modelValue, (open) => { if (open) { remark.value = ''; expiredAt.value = currentDateTimeValue(); error.value = ''; regenerate() } })
</script>

<template>
  <el-dialog v-model="visible" title="确认批次过期处理" width="560px" :close-on-click-modal="false">
    <template v-if="item">
      <el-descriptions :column="1" border size="small">
        <el-descriptions-item label="原料">{{ item.lot.material.code }} / {{ item.lot.material.name }}</el-descriptions-item>
        <el-descriptions-item label="批次">{{ item.lot.lot_number }}</el-descriptions-item>
        <el-descriptions-item label="当前待处理参考量"><span class="weight-value">{{ formatWeight(processWeight) }} kg</span></el-descriptions-item>
      </el-descriptions>
      <el-alert type="warning" title="仅处理可用与待取样包装；已领出、已空或已处理包装不会重复计算。过期不等于实物销毁。" show-icon :closable="false" class="expire-note" />
      <el-form label-position="top" @submit.prevent="submit"><el-form-item label="过期处理业务时间" required><el-date-picker v-model="expiredAt" type="datetime" :value-format="DATETIME_VALUE_FORMAT" :disabled-date="disableFutureDate" placeholder="可选择过去时间，不允许未来时间" :disabled="saving" style="width: 100%" /></el-form-item><el-alert type="info" title="实际历史处理数量由后端按该时点重放计算；若导致后续需求库存不足，整笔处理会拒绝。" show-icon :closable="false" class="expire-note" /><el-form-item label="处理备注（选填）"><el-input v-model="remark" type="textarea" :rows="3" maxlength="500" show-word-limit :disabled="saving" /></el-form-item></el-form>
      <el-alert v-if="error" type="error" :title="error" show-icon :closable="false" />
    </template>
    <template #footer><el-button :disabled="saving" @click="visible = false">取消</el-button><el-button type="danger" :loading="saving" :disabled="saving || !item || !expiredAt" @click="submit">{{ saving ? '正在处理…' : '确认过期处理' }}</el-button></template>
  </el-dialog>
</template>

<style scoped>.expire-note { margin: 16px 0; }</style>
