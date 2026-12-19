import axios from 'axios'

interface ValidationErrorItem {
  loc?: Array<string | number>
  msg?: string
}

function validationMessage(items: ValidationErrorItem[]): string {
  return items
    .map((item) => {
      const message = item.msg?.replace(/^Value error,\s*/, '') || '请求字段校验失败'
      const field = item.loc?.filter((part) => part !== 'body').at(-1)
      return field ? `${String(field)}：${message}` : message
    })
    .join('；')
}

export async function getBlobErrorMessage(error: unknown, fallback = '导出失败，请稍后重试'): Promise<string> {
  if (axios.isAxiosError(error) && error.response?.data instanceof Blob) {
    try {
      const data = JSON.parse(await error.response.data.text()) as { detail?: unknown }
      if (typeof data.detail === 'string') return data.detail
      if (Array.isArray(data.detail)) return validationMessage(data.detail as ValidationErrorItem[])
    } catch {
      return fallback
    }
  }
  return getErrorMessage(error, fallback)
}

export function getErrorMessage(error: unknown, fallback = '操作失败，请稍后重试'): string {
  if (axios.isAxiosError(error)) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail
    if (typeof detail === 'string' && detail.trim()) return detail
    if (Array.isArray(detail)) return validationMessage(detail as ValidationErrorItem[])
    if (error.code === 'ECONNABORTED') return '请求超时，请检查网络后重试'
    if (!error.response) return '无法连接后端服务，请检查服务是否启动及网络连接'
    if (error.response.status === 403) return '没有执行此操作的权限'
    if (error.response.status >= 500) return '后端服务处理失败，请稍后重试'
  }
  if (error instanceof Error && error.message) return error.message
  return fallback
}
