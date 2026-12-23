<script setup lang="ts">
import { computed } from 'vue'
import type { Supplier, SupplierCategory } from '../types/api'

const props = withDefaults(defineProps<{
  modelValue: string
  suppliers: Supplier[]
  category?: SupplierCategory | null
  disabled?: boolean
  placeholder?: string
}>(), {
  category: null,
  disabled: false,
  placeholder: '选择供应商或直接输入',
})
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const activeNames = computed(() =>
  [
    ...new Set(
      props.suppliers
        .filter((item) => item.is_active && (!props.category || item.supplier_category === props.category))
        .map((item) => item.name),
    ),
  ],
)

function fetchSuggestions(query: string, callback: (items: Array<{ value: string }>) => void) {
  const key = query.trim().toLowerCase()
  const matches = activeNames.value.filter((name) => !key || name.toLowerCase().includes(key))
  callback(matches.slice(0, 50).map((name) => ({ value: name })))
}
</script>

<template>
  <el-autocomplete
    :model-value="modelValue"
    class="supplier-autocomplete full-width"
    :fetch-suggestions="fetchSuggestions"
    :trigger-on-focus="true"
    :placeholder="placeholder"
    :disabled="disabled"
    clearable
    @update:model-value="emit('update:modelValue', $event ?? '')"
  />
</template>

<style scoped>
.supplier-autocomplete {
  width: 100%;
}
</style>
