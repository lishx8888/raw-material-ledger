export const MAX_LICENSE_SIZE = 5 * 1024 * 1024
export const LICENSE_ACCEPT = '.jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf'

export function validateLicenseFile(file: File): string {
  if (!/\.(jpe?g|png|pdf)$/i.test(file.name)) {
    return '仅支持 JPG、PNG 或 PDF 格式的营业执照附件'
  }
  if (file.size <= 0) return '营业执照附件不能为空'
  if (file.size > MAX_LICENSE_SIZE) return '营业执照附件不能超过 5MB'
  return ''
}

export function formatFileSize(size: number | null | undefined): string {
  if (size === null || size === undefined) return ''
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}
