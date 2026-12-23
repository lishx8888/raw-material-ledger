<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { deleteSample, fetchInboundDetail } from '../api/resources'
import { useAuthStore } from '../stores/auth'
import type { InboundDetail } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import AsyncState from './AsyncState.vue'
import InboundDetailContent from './InboundDetailContent.vue'
import InboundEditDialog from './InboundEditDialog.vue'
import SampleEditDialog from './SampleEditDialog.vue'

const props = defineProps<{ modelValue: boolean; inboundId: number | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; changed: [] }>()
const auth = useAuthStore()
const canDelete = computed(() => auth.hasPermission('inbound.delete'))
const canEditInbound = computed(() => {
  const value = detail.value
  return Boolean(value && !value.order_no.startsWith('INI') && auth.hasPermission('inbound.edit'))
})
const canEditSample = computed(() => Boolean(detail.value?.sample && auth.hasPermission('sample.edit')))
const editInboundOpen = ref(false)
const editSampleOpen = ref(false)
const removing = ref(false)
const detail = ref<InboundDetail | null>(null)
const loading = ref(false)
const loadError = ref('')
let requestSequence = 0

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

async function loadDetail() {
  if (!props.inboundId) return
  const sequence = ++requestSequence
  loading.value = true
  loadError.value = ''
  detail.value = null
  try {
    const result = await fetchInboundDetail(props.inboundId)
    if (sequence === requestSequence) detail.value = result
  } catch (error) {
    if (sequence === requestSequence) loadError.value = getErrorMessage(error, '入库详情加载失败')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function handleEdited() {
  emit('changed')
  void loadDetail()
}

async function removeSample() {
  if (!detail.value?.sample || !canDelete.value) return
  try {
    await ElMessageBox.confirm(
      '将物理删除该取样记录及其全部流水版本。关联领用、退料不会删除；无法重算的记录会标记为“待补录”并暂停计入库存。重新取样后会自动恢复重算。',
      '确认删除错误取样',
      { confirmButtonText: '物理删除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch { return }
  removing.value = true
  try {
    const result = await deleteSample(detail.value.sample.id)
    ElMessage.success(result.message)
    emit('changed')
    await loadDetail()
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '删除取样失败'))
  } finally {
    removing.value = false
  }
}

watch(
  () => [props.modelValue, props.inboundId] as const,
  ([open, id]) => {
    if (open && id) void loadDetail()
    if (!open) {
      requestSequence += 1
      detail.value = null
      loadError.value = ''
    }
  },
)
</script>

<style scoped>
.drawer-edit-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border-color);
  color: var(--text-muted);
  font-size: 12px;
}

.drawer-danger-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid var(--border-color);
  color: var(--text-muted);
  font-size: 12px;
}
</style>

<template>
  <el-drawer v-model="visible" size="760px" :title="detail ? `入库详情 · ${detail.order_no}` : '入库详情'">
    <AsyncState
      :loading="loading"
      :error="loadError"
      :empty="!loading && !loadError && !detail"
      empty-text="未选择入库单"
      loading-text="正在加载包装与取样明细…"
      @retry="loadDetail"
    >
      <InboundDetailContent v-if="detail" :detail="detail" />
      <div v-if="detail && (canEditInbound || (detail.sample && canEditSample))" class="drawer-edit-actions">
        <span>纠错编辑将按新值重放该原料全部流水，旧版本保留用于审计。</span>
        <div class="inline-actions">
          <el-button v-if="canEditInbound" type="primary" plain @click="editInboundOpen = true">编辑入库单</el-button>
          <el-button v-if="detail.sample && canEditSample" type="primary" plain @click="editSampleOpen = true">编辑取样记录</el-button>
        </div>
      </div>
      <div v-if="detail?.sample && canDelete" class="drawer-danger-actions">
        <span>仅用于纠正错误录入，关联后续记录会保留。</span>
        <el-button type="danger" plain :loading="removing" @click="removeSample">删除取样记录</el-button>
      </div>
    </AsyncState>
    <InboundEditDialog v-model="editInboundOpen" :inbound="detail" @saved="handleEdited" />
    <SampleEditDialog v-model="editSampleOpen" :inbound="detail" @saved="handleEdited" />
  </el-drawer>
</template>
