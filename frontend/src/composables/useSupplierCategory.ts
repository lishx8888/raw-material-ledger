import { ref } from 'vue'
import type { SupplierCategory } from '../types/api'

export type SupplierCategoryFilter = SupplierCategory | 'ALL'

export const SUPPLIER_CATEGORY_OPTIONS: Array<{ value: SupplierCategoryFilter; label: string }> = [
  { value: 'ALL', label: '全部' },
  { value: 'RAW', label: '原料' },
  { value: 'PACKAGING', label: '包材' },
]

export const SUPPLIER_CATEGORY_LABELS: Record<SupplierCategoryFilter, string> = {
  ALL: '全部',
  RAW: '原料',
  PACKAGING: '包材',
}

const STORAGE_KEY = 'raw-material-ledger.supplier-category'

function initialCategory(): SupplierCategoryFilter {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'ALL' || saved === 'RAW' || saved === 'PACKAGING') return saved
  } catch {
    // localStorage 不可用时默认显示全部供应商
  }
  return 'ALL'
}

const supplierCategory = ref<SupplierCategoryFilter>(initialCategory())

export function useSupplierCategory() {
  function setCategory(next: SupplierCategoryFilter) {
    supplierCategory.value = next
    try {
      localStorage.setItem(STORAGE_KEY, next)
    } catch {
      // 忽略本地存储异常
    }
  }
  return {
    category: supplierCategory,
    setCategory,
    options: SUPPLIER_CATEGORY_OPTIONS,
    labels: SUPPLIER_CATEGORY_LABELS,
  }
}
