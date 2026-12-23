<script setup lang="ts">
import { computed } from 'vue'
import type { ReturnOrder } from '../types/api'
import ReturnDetailContent from './ReturnDetailContent.vue'

const props = defineProps<{ modelValue: boolean; returnOrder: ReturnOrder | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
</script>

<template>
  <el-drawer
    v-model="visible"
    size="760px"
    :title="returnOrder ? `退料详情 · ${returnOrder.order_no}` : '退料详情'"
  >
    <ReturnDetailContent v-if="returnOrder" :return-order="returnOrder" />
    <el-empty v-else :image-size="64" description="该单据尚未完成退料，暂无退料详情" />
  </el-drawer>
</template>
