import { ref } from 'vue'
import type { IssueMaterialScope } from '../types/api'

export const ISSUE_SCOPE_OPTIONS: Array<{ value: IssueMaterialScope; label: string }> = [
  { value: 'RAW', label: '原料' },
  { value: 'INNER', label: '内包材' },
  { value: 'OUTER', label: '外包材' },
]

export const ISSUE_SCOPE_LABELS: Record<IssueMaterialScope, string> = {
  RAW: '原料',
  INNER: '内包材',
  OUTER: '外包材',
}

const STORAGE_KEY = 'raw-material-ledger.issue-scope'

function initialScope(): IssueMaterialScope {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'RAW' || saved === 'INNER' || saved === 'OUTER') return saved
  } catch {
    // localStorage 不可用时使用默认原料类型。
  }
  return 'RAW'
}

const issueScope = ref<IssueMaterialScope>(initialScope())

export function useIssueScope() {
  function setScope(next: IssueMaterialScope) {
    issueScope.value = next
    try {
      localStorage.setItem(STORAGE_KEY, next)
    } catch {
      // 忽略本地存储异常。
    }
  }
  return {
    scope: issueScope,
    setScope,
    options: ISSUE_SCOPE_OPTIONS,
    labels: ISSUE_SCOPE_LABELS,
  }
}
