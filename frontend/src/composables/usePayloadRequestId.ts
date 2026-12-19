import { ref, watch } from 'vue'
import type { Ref } from 'vue'
import { createRequestId } from '../utils/request'

export function usePayloadRequestId(payload: () => unknown, active?: Ref<boolean>) {
  const requestId = ref('')
  let fingerprint = ''
  const currentPayload = () => JSON.stringify(payload())

  function regenerate() {
    fingerprint = currentPayload()
    requestId.value = createRequestId()
  }

  watch(currentPayload, (value) => {
    if (value !== fingerprint) {
      fingerprint = value
      requestId.value = createRequestId()
    }
  }, { immediate: true })

  if (active) {
    watch(active, (open) => {
      if (open) regenerate()
    })
  }

  return { requestId, regenerate }
}
