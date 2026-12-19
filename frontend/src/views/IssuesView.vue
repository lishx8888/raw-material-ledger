<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, RefreshRight, Search } from '@element-plus/icons-vue'
import { deleteIssue, fetchIssues } from '../api/operations'
import { fetchMaterials } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import IssueCreateDrawer from '../components/IssueCreateDrawer.vue'
import IssueDetailDrawer from '../components/IssueDetailDrawer.vue'
import IssueEditDialog from '../components/IssueEditDialog.vue'
import IssueTable from '../components/IssueTable.vue'
import { useAuthStore } from '../stores/auth'
import type { IssueRecord, IssueStatus, Material } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { groupMaterialsByName } from '../utils/materials'

const router = useRouter()
const auth = useAuthStore()
const rows = ref<IssueRecord[]>([])
const materials = ref<Material[]>([])
const loading = ref(false)
const error = ref('')
const materialError = ref('')
const status = ref<'' | IssueStatus>('')
const materialId = ref<number | null>(null)
const orderNo = ref('')
const createOpen = ref(false)
const detailOpen = ref(false)
const selectedId = ref<number | null>(null)
const editOpen = ref(false)
const editingIssue = ref<IssueRecord | null>(null)
const canPost = computed(() => auth.hasRole(['ADMIN', 'WAREHOUSE', 'PRODUCTION']))
const canEdit = computed(() => auth.hasRole(['ADMIN', 'WAREHOUSE', 'PRODUCTION']))
const canDelete = computed(() => auth.hasRole(['ADMIN']))
const deletingId = ref<number | null>(null)
const hasFilters = computed(() => Boolean(status.value || materialId.value || orderNo.value.trim()))
const materialGroups = computed(() => groupMaterialsByName(materials.value))

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    rows.value = await fetchIssues({ status: status.value || undefined, material_id: materialId.value || undefined, order_no: orderNo.value.trim() || undefined, limit: 200 })
  } catch (reason) {
    error.value = getErrorMessage(reason, '领用记录加载失败')
  } finally { loading.value = false }
}

async function loadMaterials() {
  materialError.value = ''
  try { materials.value = await fetchMaterials({ limit: 200 }) }
  catch (reason) { materialError.value = getErrorMessage(reason, '原料选项加载失败') }
}

function reset() { status.value = ''; materialId.value = null; orderNo.value = ''; void load() }
function detail(row: IssueRecord) { selectedId.value = row.id; detailOpen.value = true }
function openEdit(row: IssueRecord) { if (!canEdit.value) return; editingIssue.value = row; editOpen.value = true }
function goReturn(row: IssueRecord) { void router.push({ name: 'returns', query: { issue: String(row.id) } }) }

async function removeIssue(row: IssueRecord) {
  if (!canDelete.value) return
  try {
    await ElMessageBox.confirm(
      `将物理删除领用单 ${row.order_no} 及其全部流水版本。关联退料单会保留为“待补录”且暂停计入库存；可在退料管理的待补录列表中重新补录领用并自动关联。`,
      '确认删除错误领用',
      { confirmButtonText: '物理删除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch { return }
  deletingId.value = row.id
  try {
    const result = await deleteIssue(row.id)
    ElMessage.success(result.pending_return_count ? `${result.message}；${result.pending_return_count} 条退料待补录` : result.message)
    if (selectedId.value === row.id) detailOpen.value = false
    await load()
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '删除领用失败'))
  } finally {
    deletingId.value = null
  }
}

onMounted(() => { void load(); void loadMaterials() })
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy"><h1>领用管理</h1><p>先按生产需求试算，再由后端重新计算并过账；所有登录角色均可查看单据。</p></div>
      <div class="page-heading__actions"><span v-if="!canPost" class="permission-note">当前角色可试算与查看，不能确认过账</span><el-button type="primary" :icon="Plus" @click="createOpen = true">新建领用 / 试算</el-button></div>
    </div>

    <section class="toolbar" aria-label="领用记录筛选">
      <div class="toolbar__field"><label for="issue-status">状态</label><el-select id="issue-status" v-model="status" style="width: 136px" @change="load"><el-option label="全部状态" value="" /><el-option label="待领用" value="PENDING" /><el-option label="待退料" value="ISSUED" /><el-option label="部分退料" value="PARTIALLY_RETURNED" /><el-option label="已退料" value="RETURNED" /><el-option label="已关闭" value="CLOSED" /></el-select></div>
      <div class="toolbar__field"><label for="issue-material">原料名称</label><el-select id="issue-material" v-model="materialId" filterable clearable placeholder="全部原料名称" style="width: 240px" @change="load"><el-option v-for="group in materialGroups" :key="group.representative.id" :value="group.representative.id" :label="group.label" /></el-select></div>
      <div class="toolbar__field"><label for="issue-order">领用单号</label><el-input id="issue-order" v-model="orderNo" clearable placeholder="输入单号关键词" style="width: 220px" @keyup.enter="load" @clear="load" /></div>
      <el-button type="primary" :icon="Search" :loading="loading" @click="load">查询</el-button><el-button :disabled="loading" @click="reset">重置</el-button>
    </section>
    <el-alert v-if="materialError" type="warning" :title="materialError" show-icon :closable="false"><el-button text @click="loadMaterials">重新加载原料</el-button></el-alert>
    <el-alert v-if="error && rows.length" type="error" :title="`刷新失败：${error}，保留上次成功数据。`" show-icon :closable="false" />

    <AsyncState :loading="loading && !rows.length" :error="rows.length ? '' : error" :empty="!loading && !error && !rows.length" :empty-text="hasFilters ? '没有符合筛选条件的领用单' : '暂无领用记录'" loading-text="正在加载领用记录…" @retry="load">
      <template #empty-action><el-button v-if="hasFilters" @click="reset">清除筛选</el-button><el-button v-else type="primary" @click="createOpen = true">新建领用 / 试算</el-button></template>
      <section class="table-panel">
        <div class="table-panel__header"><span>领用单与退料进度</span><el-button text :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button></div>
        <IssueTable :rows="rows" :loading="loading" @detail="detail">
          <template #actions="{ row }"><el-button text type="primary" @click="detail(row)">详情</el-button><el-button v-if="canEdit" text type="primary" @click="openEdit(row)">编辑</el-button><el-button v-if="row.status === 'ISSUED' && !row.pending_reentry" text type="primary" @click="goReturn(row)">去退料</el-button><el-button v-if="canDelete" text type="danger" :loading="deletingId === row.id" @click="removeIssue(row)">删除</el-button></template>
        </IssueTable>
        <div class="table-panel__footer"><span>当前结果 {{ rows.length }} 条</span><span>{{ rows.length >= 200 ? '已达单次查询上限，请缩小筛选范围' : '详情展示包装消耗顺序及真实退料记录' }}</span></div>
      </section>
    </AsyncState>
    <IssueCreateDrawer v-model="createOpen" :materials="materials" @saved="load" />
    <IssueDetailDrawer v-model="detailOpen" :issue-id="selectedId" />
    <IssueEditDialog v-model="editOpen" :issue="editingIssue" @saved="load" />
  </div>
</template>

<style scoped>.permission-note { color: var(--text-muted); font-size: 12px; }</style>
