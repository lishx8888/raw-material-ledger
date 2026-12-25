<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { RefreshRight, Search, Setting, Upload } from '@element-plus/icons-vue'
import { deleteEmployee, fetchEmployees } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import BulkImportDialog from '../components/BulkImportDialog.vue'
import EmployeeCreatePanel from '../components/EmployeeCreatePanel.vue'
import EmployeeEditDialog from '../components/EmployeeEditDialog.vue'
import OperationDefaultsDialog from '../components/OperationDefaultsDialog.vue'
import { useAuthStore } from '../stores/auth'
import type { Employee, OperationType } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDate } from '../utils/format'
import {
  EMPLOYEE_STATUS_LABELS,
  OPERATION_TYPE_LABELS,
  employeeLabel,
  employeeStatus,
  type EmployeeStatus,
} from '../utils/employees'

const auth = useAuthStore()
const employees = ref<Employee[]>([])
const loading = ref(false)
const loadError = ref('')
const keyword = ref('')
const statusFilter = ref<'' | EmployeeStatus>('')
const createPanelRef = ref<InstanceType<typeof EmployeeCreatePanel> | null>(null)
const editDialogOpen = ref(false)
const editingEmployee = ref<Employee | null>(null)
const defaultsOpen = ref(false)
const bulkImportOpen = ref(false)
const deletingId = ref<number | null>(null)
const canManage = computed(() => auth.hasPermission('master.manage'))
const filteredEmployees = computed(() =>
  statusFilter.value
    ? employees.value.filter((item) => employeeStatus(item) === statusFilter.value)
    : employees.value,
)
const hasFilters = computed(() => Boolean(keyword.value.trim() || statusFilter.value))

function operationsLabel(operations: OperationType[]): string {
  return operations.map((type) => OPERATION_TYPE_LABELS[type]).join('、')
}

function statusTagType(status: EmployeeStatus): 'success' | 'info' | 'warning' {
  if (status === 'ACTIVE') return 'success'
  if (status === 'NOT_HIRED') return 'warning'
  return 'info'
}

async function load() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    employees.value = await fetchEmployees({
      keyword: keyword.value.trim() || undefined,
      limit: 200,
    })
  } catch (error) {
    loadError.value = getErrorMessage(error, '员工资料加载失败')
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  keyword.value = ''
  statusFilter.value = ''
  void load()
}

async function focusCreate() {
  if (!canManage.value) return
  await nextTick()
  createPanelRef.value?.focus?.()
}

function openEdit(employee: Employee) {
  if (!canManage.value) return
  editingEmployee.value = employee
  editDialogOpen.value = true
}

async function removeEmployee(employee: Employee) {
  if (!canManage.value) return
  try {
    await ElMessageBox.confirm(
      `将删除员工 ${employeeLabel(employee)}。仅未被任何入库、取样、领用、退料或库存流水引用的员工可删除；已有业务记录的员工请通过填写离职日期保留档案，离职后不能再被选为新的操作人。`,
      '确认删除员工',
      { confirmButtonText: '删除员工', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  deletingId.value = employee.id
  try {
    const result = await deleteEmployee(employee.id)
    ElMessage.success(result.message)
    await load()
  } catch (error) {
    ElMessage.error(getErrorMessage(error, '删除员工失败'))
  } finally {
    deletingId.value = null
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>员工管理</h1>
        <p>左侧录入员工姓名、工号、职位/岗位、在职时间与负责操作（原料领料、内包材领料、外包材领料可分别设置负责人）；右侧查看员工档案、在职状态与负责操作。员工不必拥有登录账号（可在系统设置的用户管理中关联账号）；业务录入时登录账号关联且负责当前操作的员工最优先，其次取默认设置人员或入职最早的负责员工，无在职负责人时默认管理员，也可改选其他员工或直接填写外来人员。</p>
      </div>
      <div class="page-heading__actions">
        <el-button v-if="canManage" :icon="Upload" @click="bulkImportOpen = true">批量导入</el-button>
        <el-button v-if="canManage" type="primary" :icon="Setting" @click="defaultsOpen = true">默认操作人员设置</el-button>
        <span v-if="!canManage" class="permission-note">当前角色仅可查看员工资料</span>
      </div>
    </div>

    <div class="workspace-split">
      <aside class="workspace-sidebar">
        <EmployeeCreatePanel v-if="canManage" ref="createPanelRef" @saved="load" />
        <section v-else class="workspace-panel workspace-panel--fill" aria-label="新建员工">
          <div class="workspace-panel__header">
            <h2>新建员工</h2>
          </div>
          <div class="workspace-panel__body">
            <el-empty :image-size="64" description="当前角色仅可查看员工资料" />
          </div>
        </section>
      </aside>

      <section class="table-panel records-panel" aria-label="员工列表">
        <div class="table-panel__header">
          <span>员工列表</span>
          <el-button text :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button>
        </div>
        <div class="records-panel__filters" aria-label="员工筛选">
          <div class="toolbar__field">
            <label for="employee-keyword">关键词</label>
            <el-input
              id="employee-keyword"
              v-model="keyword"
              clearable
              placeholder="员工姓名、工号或职位"
              style="width: 220px"
              @keyup.enter="load"
              @clear="load"
            />
          </div>
          <div class="toolbar__field">
            <label for="employee-status">在职状态</label>
            <el-select id="employee-status" v-model="statusFilter" placeholder="全部状态" style="width: 120px">
              <el-option label="全部状态" value="" />
              <el-option label="在职" value="ACTIVE" />
              <el-option label="未入职" value="NOT_HIRED" />
              <el-option label="已离职" value="LEFT" />
            </el-select>
          </div>
          <el-button type="primary" :icon="Search" :loading="loading" @click="load">查询</el-button>
          <el-button :disabled="loading" @click="resetFilters">重置</el-button>
        </div>

        <div class="records-panel__body">
          <el-alert
            v-if="loadError && employees.length"
            type="error"
            :title="`刷新失败：${loadError}，当前保留上次成功数据。`"
            show-icon
            :closable="false"
          />

          <AsyncState
            :loading="loading && !employees.length"
            :error="employees.length ? '' : loadError"
            :empty="!loading && !loadError && !filteredEmployees.length"
            :empty-text="hasFilters ? '没有符合筛选条件的员工' : '暂无员工资料'"
            :empty-description="hasFilters ? '可调整关键词或在职状态后重新查询。' : '在左侧创建员工后，可将其设为默认操作人员并在业务录入时选择。'"
            loading-text="正在加载员工资料…"
            @retry="load"
          >
            <template #empty-action>
              <el-button v-if="hasFilters" @click="resetFilters">清除筛选</el-button>
              <el-button v-else-if="canManage" type="primary" @click="focusCreate">去左侧新建</el-button>
            </template>

            <div class="records-table-wrap">
              <el-table v-loading="loading" :data="filteredEmployees" row-key="id" stripe height="100%" class="employees-table">
                <el-table-column label="姓名 / 工号 / 职位" min-width="160" fixed="left" show-overflow-tooltip>
                  <template #default="{ row }">
                    <span class="cell-primary">{{ row.name }}</span>
                    <span class="cell-secondary">{{ [row.employee_no ? `工号 ${row.employee_no}` : '', row.position || ''].filter(Boolean).join(' · ') || '—' }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="负责操作" min-width="150" show-overflow-tooltip>
                  <template #default="{ row }">
                    <span v-if="row.responsible_operations.length" class="numeric">{{ operationsLabel(row.responsible_operations) }}</span>
                    <span v-else class="muted-text">—</span>
                  </template>
                </el-table-column>
                <el-table-column label="状态" width="80" align="center">
                  <template #default="{ row }">
                    <el-tag :type="statusTagType(employeeStatus(row))" effect="plain">
                      {{ EMPLOYEE_STATUS_LABELS[employeeStatus(row)] }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="入职日期" width="108">
                  <template #default="{ row }"><span class="numeric">{{ formatDate(row.hire_date) }}</span></template>
                </el-table-column>
                <el-table-column label="离职日期" width="108">
                  <template #default="{ row }"><span class="numeric">{{ row.leave_date ? formatDate(row.leave_date) : '—' }}</span></template>
                </el-table-column>
                <el-table-column label="备注" min-width="150" show-overflow-tooltip>
                  <template #default="{ row }">{{ row.remark || '—' }}</template>
                </el-table-column>
                <el-table-column v-if="canManage" label="操作" width="104" fixed="right" align="center">
                  <template #default="{ row }">
                    <div class="inline-actions">
                      <el-button text type="primary" @click="openEdit(row)">编辑</el-button>
                      <el-button text type="danger" :loading="deletingId === row.id" @click="removeEmployee(row)">删除</el-button>
                    </div>
                  </template>
                </el-table-column>
                <template #empty><div class="empty-hint">暂无员工数据</div></template>
              </el-table>
            </div>
          </AsyncState>
        </div>

        <div class="table-panel__footer">
          <span>当前结果 {{ filteredEmployees.length }} 条</span>
          <span>默认操作人：登录账号关联的负责员工最优先 → 默认设置 → 入职最早负责员工 → 管理员兜底</span>
        </div>
      </section>
    </div>

    <EmployeeEditDialog v-model="editDialogOpen" :employee="editingEmployee" @saved="load" />
    <OperationDefaultsDialog v-model="defaultsOpen" />
    <BulkImportDialog v-model="bulkImportOpen" operation="employee" @imported="load" />
  </div>
</template>

<style scoped>
.permission-note {
  color: var(--text-muted);
  font-size: 12px;
}

.employees-table :deep(.cell) {
  padding: 0 8px;
}
</style>
