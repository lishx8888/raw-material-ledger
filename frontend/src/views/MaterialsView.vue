<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { RefreshRight, Search, Upload } from '@element-plus/icons-vue'
import { deleteMaterial, fetchMaterials, fetchSuppliers } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import BulkImportDialog from '../components/BulkImportDialog.vue'
import MaterialCreatePanel from '../components/MaterialCreatePanel.vue'
import MaterialEditDialog from '../components/MaterialEditDialog.vue'
import { useAuthStore } from '../stores/auth'
import type { Material, MaterialCategory, Supplier } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDateTime } from '../utils/format'
import { materialKindLabel, materialUnit } from '../utils/materials'

const auth = useAuthStore()
const materials = ref<Material[]>([])
const suppliers = ref<Supplier[]>([])
const loading = ref(false)
const loadError = ref('')
const keyword = ref('')
const activeFilter = ref<'' | 'true' | 'false'>('')
const categoryFilter = ref<'' | MaterialCategory>('')
const createPanelRef = ref<InstanceType<typeof MaterialCreatePanel> | null>(null)
const dialogOpen = ref(false)
const editingMaterial = ref<Material | null>(null)
const deletingId = ref<number | null>(null)
const bulkImportOpen = ref(false)
const canManage = computed(() => auth.hasPermission('master.manage'))
const hasFilters = computed(() => Boolean(keyword.value.trim() || activeFilter.value || categoryFilter.value))

async function loadMaterials() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    const list = await fetchMaterials({
      keyword: keyword.value.trim() || undefined,
      material_category: categoryFilter.value || undefined,
      is_active: activeFilter.value === '' ? undefined : activeFilter.value === 'true',
      limit: 200,
    })
    materials.value = list
  } catch (error) {
    loadError.value = getErrorMessage(error, '原料资料加载失败')
  } finally {
    loading.value = false
  }
}

async function loadSuppliers() {
  try { suppliers.value = await fetchSuppliers({ limit: 200 }) }
  catch { /* 供应商选项失败时仍可手动输入 */ }
}

function resetFilters() {
  keyword.value = ''
  activeFilter.value = ''
  categoryFilter.value = ''
  void loadMaterials()
}

async function focusCreate() {
  if (!canManage.value) return
  await nextTick()
  createPanelRef.value?.focus?.()
}

function openEdit(material: Material) {
  editingMaterial.value = material
  dialogOpen.value = true
}

async function removeMaterial(material: Material) {
  if (!canManage.value) return
  try {
    await ElMessageBox.confirm(
      `将物理删除原料 ${material.code} / ${material.name}，删除后不可恢复。仅没有有效入库批次、领退料单据或更正记录的原料可以删除；删除入库后遗留的孤立空批次、空包装、待补录取样及历史残留流水会一并清理；仍有有效业务记录的原料会被拒绝删除，如不再使用应改为停用。`,
      '确认删除原料',
      { confirmButtonText: '物理删除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  deletingId.value = material.id
  try {
    const result = await deleteMaterial(material.id)
    ElMessage.success(result.message)
    await loadMaterials()
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '删除原料失败'))
  } finally {
    deletingId.value = null
  }
}

onMounted(() => {
  void loadMaterials()
  void loadSuppliers()
})
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>原料资料</h1>
        <p>左侧录入原料或包材资料（编码唯一，名称可同名并按名称统一归集）；右侧维护物料类别（原料/内包材/外包材）、编码、名称、计量单位、默认供应商和启停状态。包材区分内包材与外包材，用于领用/退料默认时间；包材取样只登记确认信息，不扣减库存且不生成台账流水。</p>
      </div>
      <div class="page-heading__actions">
        <el-button v-if="canManage" :icon="Upload" @click="bulkImportOpen = true">批量导入</el-button>
        <span v-if="!canManage" class="permission-note">当前角色仅可查看</span>
      </div>
    </div>

    <div class="workspace-split">
      <aside class="workspace-sidebar">
        <MaterialCreatePanel
          v-if="canManage"
          ref="createPanelRef"
          :suppliers="suppliers"
          @saved="loadMaterials"
        />
        <section v-else class="workspace-panel workspace-panel--fill" aria-label="新建原料">
          <div class="workspace-panel__header">
            <h2>新建原料</h2>
          </div>
          <div class="workspace-panel__body">
            <el-empty :image-size="64" description="当前角色仅可查看原料资料" />
          </div>
        </section>
      </aside>

      <section class="table-panel records-panel" aria-label="原料列表">
        <div class="table-panel__header">
          <span>原料主数据</span>
          <el-button text :icon="RefreshRight" :loading="loading" @click="loadMaterials">刷新</el-button>
        </div>
        <div class="records-panel__filters" aria-label="原料筛选">
          <div class="toolbar__field">
            <label for="material-keyword">关键词</label>
            <el-input
              id="material-keyword"
              v-model="keyword"
              clearable
              placeholder="编码、名称、供应商或批号"
              style="width: 260px"
              @keyup.enter="loadMaterials"
              @clear="loadMaterials"
            />
          </div>
          <div class="toolbar__field">
            <label for="material-category">物料类别</label>
            <el-select id="material-category" v-model="categoryFilter" placeholder="全部类别" style="width: 116px" @change="loadMaterials">
              <el-option label="全部类别" value="" />
              <el-option label="原料" value="RAW" />
              <el-option label="包材" value="PACKAGING" />
            </el-select>
          </div>
          <div class="toolbar__field">
            <label for="material-active">启停状态</label>
            <el-select id="material-active" v-model="activeFilter" placeholder="全部状态" style="width: 112px" @change="loadMaterials">
              <el-option label="全部状态" value="" />
              <el-option label="仅启用" value="true" />
              <el-option label="仅停用" value="false" />
            </el-select>
          </div>
          <el-button type="primary" :icon="Search" :loading="loading" @click="loadMaterials">查询</el-button>
          <el-button :disabled="loading" @click="resetFilters">重置</el-button>
        </div>

        <div class="records-panel__body">
          <el-alert
            v-if="loadError && materials.length"
            type="error"
            :title="`刷新失败：${loadError}，当前保留上次成功数据。`"
            show-icon
            :closable="false"
          />

          <AsyncState
            :loading="loading && !materials.length"
            :error="materials.length ? '' : loadError"
            :empty="!loading && !loadError && !materials.length"
            :empty-text="hasFilters ? '没有符合筛选条件的原料' : '暂无原料资料'"
            :empty-description="hasFilters ? '可调整关键词或启停状态后重新查询。' : '在左侧创建原料后，才能登记入库。'"
            loading-text="正在加载原料资料…"
            @retry="loadMaterials"
          >
            <template #empty-action>
              <el-button v-if="hasFilters" @click="resetFilters">清除筛选</el-button>
              <el-button v-else-if="canManage" type="primary" @click="focusCreate">去左侧新建</el-button>
            </template>

            <div class="records-table-wrap">
              <el-table v-loading="loading" :data="materials" row-key="id" height="100%" stripe>
                <el-table-column label="编码 / 名称" min-width="150" fixed="left">
                  <template #default="{ row }">
                    <span class="cell-primary">{{ row.code }}</span>
                    <span class="cell-secondary">{{ row.name }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="类别" width="84" align="center">
                  <template #default="{ row }">
                    <el-tag :type="row.material_category === 'PACKAGING' ? 'warning' : 'success'" effect="plain">
                      {{ materialKindLabel(row) }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="默认供应商" min-width="90" show-overflow-tooltip>
                  <template #default="{ row }">{{ row.supplier || '—' }}</template>
                </el-table-column>
                <el-table-column label="单位" width="52" align="center">
                  <template #default="{ row }">{{ materialUnit(row) }}</template>
                </el-table-column>
                <el-table-column label="状态" width="72" align="center">
                  <template #default="{ row }">
                    <el-tag :type="row.is_active ? 'success' : 'info'" effect="plain">
                      {{ row.is_active ? '启用' : '停用' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="更新时间" width="136">
                  <template #default="{ row }"><span class="numeric">{{ formatDateTime(row.updated_at) }}</span></template>
                </el-table-column>
                <el-table-column v-if="canManage" label="操作" width="110" fixed="right" align="center">
                  <template #default="{ row }">
                    <div class="inline-actions">
                      <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
                      <el-button text type="danger" :loading="deletingId === row.id" @click="removeMaterial(row)">删除</el-button>
                    </div>
                  </template>
                </el-table-column>
                <template #empty><div class="empty-hint">暂无原料数据</div></template>
              </el-table>
            </div>
          </AsyncState>
        </div>

        <div class="table-panel__footer">
          <span>当前结果 {{ materials.length }} 条</span>
          <span v-if="materials.length >= 200">已达单次查询上限，请缩小筛选范围</span>
          <span v-else>物料类别区分原料/内包材/外包材；包材取样不扣库存、不写台账流水；停用物料不能新入库，历史批次仍保留</span>
        </div>
      </section>
    </div>

    <MaterialEditDialog v-model="dialogOpen" :material="editingMaterial" :suppliers="suppliers" @saved="loadMaterials" />
    <BulkImportDialog v-model="bulkImportOpen" operation="material" @imported="loadMaterials" />
  </div>
</template>

<style scoped>
.permission-note {
  color: var(--text-muted);
  font-size: 12px;
}
</style>
