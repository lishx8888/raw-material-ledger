<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { fetchIssue } from '../api/operations'
import type { IssueRecord } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import AsyncState from './AsyncState.vue'
import IssueDetailContent from './IssueDetailContent.vue'

const props = defineProps<{ modelValue: boolean; issueId: number | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()
const issue = ref<IssueRecord | null>(null)
const loading = ref(false)
const error = ref('')
let sequence = 0
const visible = computed({ get: () => props.modelValue, set: (value) => emit('update:modelValue', value) })

async function load() {
  if (!props.issueId) return
  const current = ++sequence
  loading.value = true
  error.value = ''
  issue.value = null
  try {
    const result = await fetchIssue(props.issueId)
    if (current === sequence) issue.value = result
  } catch (reason) {
    if (current === sequence) error.value = getErrorMessage(reason, '领用详情加载失败')
  } finally {
    if (current === sequence) loading.value = false
  }
}

watch(() => [props.modelValue, props.issueId] as const, ([open, id]) => {
  if (open && id) void load()
  if (!open) { sequence += 1; issue.value = null; error.value = '' }
})
</script>

<template>
  <el-drawer v-model="visible" size="860px" :title="issue ? `领用详情 · ${issue.order_no}` : '领用详情'">
    <AsyncState :loading="loading" :error="error" :empty="!loading && !error && !issue" empty-text="未选择领用单" loading-text="正在加载包装顺序与退料记录…" @retry="load">
      <IssueDetailContent v-if="issue" :issue="issue" />
    </AsyncState>
  </el-drawer>
</template>
