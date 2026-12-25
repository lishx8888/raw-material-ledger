<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Download, RefreshRight, Search, Upload } from '@element-plus/icons-vue'
import { deleteSupplier, exportSuppliers, fetchSupplierLicense, fetchSuppliers } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import BulkImportDialog from '../components/BulkImportDialog.vue'
import SupplierCreatePanel from '../components/SupplierCreatePanel.vue'
import SupplierEditDialog from '../components/SupplierEditDialog.vue'
import { useSupplierCategory } from '../composables/useSupplierCategory'
import { useAuthStore } from '../stores/auth'
import type { Supplier } from '../types/api'
import { getBlobErrorMessage, getErrorMessage } from '../utils/errors'
import { formatDateTime } from '../utils/format'

const auth = useAuthStore()
const { category: supplierCategory, labels: supplierCategoryLabels } = useSupplierCategory()
const scopeLabel = computed(() => supplierCategoryLabels[supplierCategory.value])
const suppliers = ref<Supplier[]>([])
const loading = ref(false)
const loadError = ref('')
const exporting = ref(false)
const exportError = ref('')
const keyword = ref('')
const activeFilter = ref<'' | 'true' | 'false'>('')
const createPanelRef = ref<InstanceType<typeof SupplierCreatePanel> | null>(null)
const editDialogOpen = ref(false)
const editingSupplier = ref<Supplier | null>(null)
const deletingId = ref<number | null>(null)
const bulkImportOpen = ref(false)
const viewingLicenseId = ref<number | null>(null)
const canManage = computed(() => auth.hasPermission('master.manage'))
const hasFilters = computed(() => Boolean(keyword.value.trim() || activeFilter.value))

async function load() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    suppliers.value = await fetchSuppliers({
      keyword: keyword.value.trim() || undefined,
      supplier_category: supplierCategory.value === 'ALL' ? undefined : supplierCategory.value,
      is_active: activeFilter.value === '' ? undefined : activeFilter.value === 'true',
      limit: 200,
    })
  } catch (error) {
    loadError.value = getErrorMessage(error, '供应商资料加载失败')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  keyword.value = ''
  activeFilter.value = ''
  void load()
}

async function downloadExport() {
  if (exporting.value) return
  exporting.value = true
  exportError.value = ''
  try {
    const response = await exportSuppliers({
      keyword: keyword.value.trim() || undefined,
      supplier_category: supplierCategory.value === 'ALL' ? undefined : supplierCategory.value,
      is_active: activeFilter.value === '' ? undefined : activeFilter.value === 'true',
    })
    const disposition = String(response.headers['content-disposition'] || '')
    const utf8Filename = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1]
    let decodedFilename = ''
    if (utf8Filename) {
      try {
        decodedFilename = decodeURIComponent(utf8Filename.trim().replace(/^"|"$/g, ''))
      } catch {
        decodedFilename = ''
      }
    }
    const filename = decodedFilename
      || /filename="?([^";]+)"?/i.exec(disposition)?.[1]
      || '供应商台账.zip'
    const url = URL.createObjectURL(response.data)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = filename
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
    const supplierCount = response.headers['x-export-supplier-count'] || ''
    const licenseCount = response.headers['x-export-license-count'] || ''
    ElMessage.success(`供应商导出成功${supplierCount ? `，共 ${supplierCount} 家` : ''}${licenseCount ? `，导出执照 ${licenseCount} 份` : ''}`)
  } catch (error) {
    exportError.value = await getBlobErrorMessage(error, '供应商导出失败')
  } finally {
    exporting.value = false
  }
}

async function focusCreate() {
  if (!canManage.value) return
  await nextTick()
  createPanelRef.value?.focus?.()
}

function openEdit(supplier: Supplier) {
  editingSupplier.value = supplier
  editDialogOpen.value = true
}

async function viewLicense(supplier: Supplier) {
  if (!supplier.license_file_name || viewingLicenseId.value !== null) return
  const opened = window.open('', '_blank')
  viewingLicenseId.value = supplier.id
  try {
    const blob = await fetchSupplierLicense(supplier.id)
    const url = URL.createObjectURL(blob)
    if (opened) {
      opened.location.href = url
      setTimeout(() => URL.revokeObjectURL(url), 60000)
    } else {
      const link = document.createElement('a')
      link.href = url
      link.download = supplier.license_file_name || '营业执照'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
  } catch (error) {
    opened?.close()
    ElMessage.error(getErrorMessage(error, '营业执照附件打开失败'))
  } finally {
    viewingLicenseId.value = null
  }
}

async function removeSupplier(supplier: Supplier) {
  if (!canManage.value) return
  try {
    await ElMessageBox.confirm(
      `将删除供应商 ${supplier.name}。删除后仅从可选列表中移除，历史入库批次和原料资料中已填写的供应商名称不受影响；仍可随时手动输入该供应商。`,
      '确认删除供应商',
      { confirmButtonText: '删除供应商', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  deletingId.value = supplier.id
  try {
    const result = await deleteSupplier(supplier.id)
    ElMessage.success(result.message)
    await load()
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '删除供应商失败'))
  } finally {
    deletingId.value = null
  }
}

watch(supplierCategory, () => { void load() })

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>供应商管理</h1>
        <p>左侧维护供应商名称、地址、联系方式、营业执照附件、备注与启停状态，新建类别独立选择；顶部“全部 / 原料 / 包材”仅筛选右侧列表。业务页按物料类别筛选对应启用供应商，同时保留手动输入和后期更正能力。</p>
      </div>
      <div class="page-heading__actions">
        <el-button v-if="canManage" :icon="Upload" @click="bulkImportOpen = true">批量导入</el-button>
        <span v-if="!canManage" class="permission-note">当前角色仅可查看</span>
      </div>
    </div>

    <div class="workspace-split">
      <aside class="workspace-sidebar">
        <SupplierCreatePanel
          v-if="canManage"
          ref="createPanelRef"
          @saved="load"
        />
        <section v-else class="workspace-panel workspace-panel--fill" aria-label="新建供应商">
          <div class="workspace-panel__header">
            <h2>新建供应商</h2>
          </div>
          <div class="workspace-panel__body">
            <el-empty :image-size="64" description="当前角色仅可查看供应商资料" />
          </div>
        </section>
      </aside>

      <section class="table-panel records-panel" aria-label="供应商列表">
        <div class="table-panel__header">
          <span>供应商列表{{ scopeLabel === '全部' ? '' : ` · ${scopeLabel}供应商` }}</span>
          <div class="header-actions">
            <el-button v-if="canManage" text type="primary" :icon="Download" :loading="exporting" title="导出供应商清单 ZIP；有营业执照的按公司名导出到营业执照目录" @click="downloadExport">导出供应商</el-button>
            <el-button text :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button>
          </div>
        </div>
        <div class="records-panel__filters" aria-label="供应商筛选">
          <div class="toolbar__field">
            <label for="supplier-keyword">关键词</label>
            <el-input
              id="supplier-keyword"
              v-model="keyword"
              clearable
              placeholder="供应商名称或备注"
              style="width: 220px"
              @keyup.enter="load"
              @clear="load"
            />
          </div>
          <div class="toolbar__field">
            <label for="supplier-active">启停状态</label>
            <el-select id="supplier-active" v-model="activeFilter" placeholder="全部状态" style="width: 112px" @change="load">
              <el-option label="全部状态" value="" />
              <el-option label="仅启用" value="true" />
              <el-option label="仅停用" value="false" />
            </el-select>
          </div>
          <el-button type="primary" :icon="Search" :loading="loading" @click="load">查询</el-button>
          <el-button :disabled="loading" @click="resetFilters">重置</el-button>
        </div>

        <div class="records-panel__body">
          <el-alert v-if="exportError" type="error" :title="exportError" show-icon :closable="false" />
          <el-alert
            v-if="loadError && suppliers.length"
            type="error"
            :title="`刷新失败：${loadError}，当前保留上次成功数据。`"
            show-icon
            :closable="false"
          />

          <AsyncState
            :loading="loading && !suppliers.length"
            :error="suppliers.length ? '' : loadError"
            :empty="!loading && !loadError && !suppliers.length"
            :empty-text="hasFilters ? '没有符合筛选条件的供应商' : '暂无供应商资料'"
            :empty-description="hasFilters ? '可调整关键词或启停状态后重新查询。' : '在左侧创建供应商后，入库时可直接选择。'"
            loading-text="正在加载供应商资料…"
            @retry="load"
          >
            <template #empty-action>
              <el-button v-if="hasFilters" @click="resetFilters">清除筛选</el-button>
              <el-button v-else-if="canManage" type="primary" @click="focusCreate">去左侧新建</el-button>
            </template>

            <div class="records-table-wrap">
              <el-table v-loading="loading" :data="suppliers" row-key="id" stripe height="100%" class="suppliers-table">
                <el-table-column label="供应商名称 / 备注" min-width="150" fixed="left" show-overflow-tooltip>
                  <template #default="{ row }">
                    <span class="cell-primary">{{ row.name }}</span>
                    <span class="cell-secondary">{{ row.remark || '—' }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="类别" width="68" align="center">
                  <template #default="{ row }">
                    <el-tag :type="row.supplier_category === 'PACKAGING' ? 'warning' : 'success'" effect="plain">
                      {{ row.supplier_category === 'PACKAGING' ? '包材' : '原料' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="联系方式" width="110" show-overflow-tooltip>
                  <template #default="{ row }">{{ row.contact || '—' }}</template>
                </el-table-column>
                <el-table-column label="地址" min-width="130" show-overflow-tooltip>
                  <template #default="{ row }">{{ row.address || '—' }}</template>
                </el-table-column>
                <el-table-column label="营业执照" width="84" align="center">
                  <template #default="{ row }">
                    <el-button
                      v-if="row.license_file_name"
                      text
                      type="primary"
                      :loading="viewingLicenseId === row.id"
                      :title="row.license_file_name"
                      @click="viewLicense(row)"
                    >
                      已上传
                    </el-button>
                    <span v-else class="muted-text">—</span>
                  </template>
                </el-table-column>
                <el-table-column label="状态" width="68" align="center">
                  <template #default="{ row }">
                    <el-tag :type="row.is_active ? 'success' : 'info'" effect="plain">
                      {{ row.is_active ? '启用' : '停用' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="更新时间" width="132">
                  <template #default="{ row }"><span class="numeric">{{ formatDateTime(row.updated_at) }}</span></template>
                </el-table-column>
                <el-table-column v-if="canManage" label="操作" width="104" fixed="right" align="center">
                  <template #default="{ row }">
                    <div class="inline-actions">
                      <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
                      <el-button text type="danger" :loading="deletingId === row.id" @click="removeSupplier(row)">删除</el-button>
                    </div>
                  </template>
                </el-table-column>
                <template #empty><div class="empty-hint">暂无供应商数据</div></template>
              </el-table>
            </div>
          </AsyncState>
        </div>

        <div class="table-panel__footer">
          <span>当前结果 {{ suppliers.length }} 条</span>
          <span>当前显示{{ scopeLabel }}供应商；导出含供应商清单与按公司名命名的营业执照附件</span>
        </div>
      </section>
    </div>

    <SupplierEditDialog v-model="editDialogOpen" :supplier="editingSupplier" @saved="load" />
    <BulkImportDialog v-model="bulkImportOpen" operation="supplier" @imported="load" />
  </div>
</template>

<style scoped>
.permission-note {
  color: var(--text-muted);
  font-size: 12px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.suppliers-table :deep(.cell) {
  padding: 0 8px;
}
</style>
