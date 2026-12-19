<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, RefreshRight, Search } from '@element-plus/icons-vue'
import { fetchStockSummary } from '../api/operations'
import { deleteMaterial, fetchMaterials } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import MaterialEditDialog from '../components/MaterialEditDialog.vue'
import MaterialLotStockTable from '../components/MaterialLotStockTable.vue'
import { useAuthStore } from '../stores/auth'
import type { Material, StockSummary } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDateTime, formatWeight } from '../utils/format'

const auth = useAuthStore()
const materials = ref<Material[]>([])
const summaries = ref<Map<number, StockSummary>>(new Map())
const expandedKeys = ref<string[]>([])
const dataVersion = ref(0)
const loading = ref(false)
const loadError = ref('')
const keyword = ref('')
const activeFilter = ref<'' | 'true' | 'false'>('')
const dialogOpen = ref(false)
const editingMaterial = ref<Material | null>(null)
const deletingId = ref<number | null>(null)
const isAdmin = computed(() => auth.hasRole(['ADMIN']))
const hasFilters = computed(() => Boolean(keyword.value.trim() || activeFilter.value))

function rowKey(row: Material) {
  return String(row.id)
}

function handleExpandChange(_row: Material, expandedRows: Material[]) {
  expandedKeys.value = expandedRows.map((item) => String(item.id))
}

async function loadMaterials() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    const [list, summary] = await Promise.all([
      fetchMaterials({
        keyword: keyword.value.trim() || undefined,
        is_active: activeFilter.value === '' ? undefined : activeFilter.value === 'true',
        limit: 200,
      }),
      fetchStockSummary(),
    ])
    materials.value = list
    summaries.value = new Map(summary.map((item) => [item.material.id, item]))
    // 搜索时自动展开匹配到的原料，直接显示当前库存中不同批次的库存明细
    expandedKeys.value =
      keyword.value.trim() && list.length <= 20 ? list.map((item) => String(item.id)) : []
    dataVersion.value += 1
  } catch (error) {
    loadError.value = getErrorMessage(error, '原料资料加载失败')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  keyword.value = ''
  activeFilter.value = ''
  void loadMaterials()
}

function openCreate() {
  editingMaterial.value = null
  dialogOpen.value = true
}

function openEdit(material: Material) {
  editingMaterial.value = material
  dialogOpen.value = true
}

async function removeMaterial(material: Material) {
  if (!isAdmin.value) return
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

onMounted(loadMaterials)
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>原料资料</h1>
        <p>维护默认包装规格与启停状态，不再区分整包装/单独包装；原料编码唯一，名称可同名（台账按原料名称归集）；入库按包装规格 × 包装数量登记，数量 1 视为单独包装、大于 1 视为整包装；库存按原料统一汇总，搜索时自动展开当前库存中各批号、规格、供应商的批次明细。</p>
      </div>
      <div class="page-heading__actions">
        <span v-if="!isAdmin" class="permission-note">当前角色仅可查看</span>
        <el-button v-if="isAdmin" type="primary" :icon="Plus" @click="openCreate">新建原料</el-button>
      </div>
    </div>

    <section class="toolbar" aria-label="原料筛选">
      <div class="toolbar__field">
        <label for="material-keyword">关键词</label>
        <el-input
          id="material-keyword"
          v-model="keyword"
          clearable
          placeholder="编码、名称、规格、供应商或批号"
          style="width: 280px"
          @keyup.enter="loadMaterials"
          @clear="loadMaterials"
        />
      </div>
      <div class="toolbar__field">
        <label for="material-active">启停状态</label>
        <el-select id="material-active" v-model="activeFilter" style="width: 140px" @change="loadMaterials">
          <el-option label="全部状态" value="" />
          <el-option label="仅启用" value="true" />
          <el-option label="仅停用" value="false" />
        </el-select>
      </div>
      <el-button type="primary" :icon="Search" :loading="loading" @click="loadMaterials">查询</el-button>
      <el-button :disabled="loading" @click="resetFilters">重置</el-button>
    </section>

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
      :empty-description="hasFilters ? '可调整关键词或启停状态后重新查询。' : '由系统管理员创建原料后，才能登记入库。'"
      loading-text="正在加载原料资料…"
      @retry="loadMaterials"
    >
      <template #empty-action>
        <el-button v-if="hasFilters" @click="resetFilters">清除筛选</el-button>
        <el-button v-else-if="isAdmin" type="primary" :icon="Plus" @click="openCreate">新建原料</el-button>
      </template>

      <section class="table-panel" aria-label="原料列表">
        <div class="table-panel__header">
          <span>原料主数据</span>
          <el-button text :icon="RefreshRight" :loading="loading" @click="loadMaterials">刷新</el-button>
        </div>
        <el-table
          v-loading="loading"
          :data="materials"
          :row-key="rowKey"
          :expand-row-keys="expandedKeys"
          stripe
          @expand-change="handleExpandChange"
        >
          <el-table-column type="expand" width="44">
            <template #default="{ row }">
              <MaterialLotStockTable :material-id="row.id" :refresh-token="dataVersion" />
            </template>
          </el-table-column>
          <el-table-column label="原料编码 / 名称" min-width="180" fixed="left">
            <template #default="{ row }">
              <span class="cell-primary">{{ row.code }}</span>
              <span class="cell-secondary">{{ row.name }}</span>
            </template>
          </el-table-column>
          <el-table-column label="默认包装规格" width="156" align="right">
            <template #default="{ row }">
              <span v-if="row.default_package_weight" class="weight-value">
                {{ formatWeight(row.default_package_weight) }} kg/包
              </span>
              <span v-else class="muted-text">未设置</span>
            </template>
          </el-table-column>
          <el-table-column label="默认规格说明" min-width="160" show-overflow-tooltip>
            <template #default="{ row }">{{ row.specification || '—' }}</template>
          </el-table-column>
          <el-table-column label="默认供应商" min-width="144" show-overflow-tooltip>
            <template #default="{ row }">{{ row.supplier || '—' }}</template>
          </el-table-column>
          <el-table-column prop="unit" label="单位" width="72" align="center" />
          <el-table-column label="状态" width="88" align="center">
            <template #default="{ row }">
              <el-tag :type="row.is_active ? 'success' : 'info'" effect="plain">
                {{ row.is_active ? '启用' : '停用' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="可用重量(kg)" width="124" align="right">
            <template #default="{ row }"><span class="numeric weight-value">{{ formatWeight(summaries.get(row.id)?.available_weight) }}</span></template>
          </el-table-column>
          <el-table-column label="合计重量(kg)" width="124" align="right">
            <template #default="{ row }"><span class="numeric">{{ formatWeight(summaries.get(row.id)?.total_weight) }}</span></template>
          </el-table-column>
          <el-table-column label="更新时间" width="164">
            <template #default="{ row }"><span class="numeric">{{ formatDateTime(row.updated_at) }}</span></template>
          </el-table-column>
          <el-table-column v-if="isAdmin" label="操作" width="140" fixed="right" align="center">
            <template #default="{ row }">
              <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button text type="danger" :loading="deletingId === row.id" @click="removeMaterial(row)">删除</el-button>
            </template>
          </el-table-column>
          <template #empty><div class="empty-hint">暂无原料数据</div></template>
        </el-table>
        <div class="table-panel__footer">
          <span>当前结果 {{ materials.length }} 条</span>
          <span v-if="materials.length >= 200">已达单次查询上限，请缩小筛选范围</span>
          <span v-else>展开行可查看当前库存中各批号、规格、供应商明细</span>
        </div>
      </section>
    </AsyncState>

    <MaterialEditDialog v-model="dialogOpen" :material="editingMaterial" @saved="loadMaterials" />
  </div>
</template>

<style scoped>
.permission-note {
  color: var(--text-muted);
  font-size: 12px;
}
</style>
