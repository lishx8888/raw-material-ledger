<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { createUser, fetchUsers, resetUserPassword, updateUser } from '../api/operations'
import { fetchEmployees } from '../api/resources'
import { useAuthStore } from '../stores/auth'
import type { Employee, Permission, Role, UserRecord } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDateTime } from '../utils/format'
import { OPERATION_TYPE_LABELS } from '../utils/employees'
import { roleLabel } from '../utils/labels'
import { PERMISSION_GROUPS, ROLE_DESCRIPTIONS, ROLE_OPTIONS, ROLE_TEMPLATES, permissionLabels } from '../utils/permissions'
import AsyncState from './AsyncState.vue'

const auth = useAuthStore()
const rows = ref<UserRecord[]>([])
const loading = ref(false)
const error = ref('')
const activeFilter = ref<'' | 'true' | 'false'>('')
const dialogOpen = ref(false)
const mode = ref<'create' | 'edit'>('create')
const editing = ref<UserRecord | null>(null)
const saving = ref(false)
const saveError = ref('')
const formRef = ref<FormInstance>()
const employees = ref<Employee[]>([])
const form = reactive({ username: '', full_name: '', password: '', confirmPassword: '', role: 'VIEWER' as Role, permissions: [] as Permission[], is_active: true, employee_id: null as number | null })
const resetOpen = ref(false)
const resetTarget = ref<UserRecord | null>(null)
const resetFormRef = ref<FormInstance>()
const resetForm = reactive({ password: '', confirmPassword: '' })
const resetting = ref(false)
const resetError = ref('')
const dialogTitle = computed(() => mode.value === 'create' ? '新建用户' : `编辑用户 · ${editing.value?.username || ''}`)
const roleDescription = computed(() => ROLE_DESCRIPTIONS[form.role] || '')

function employeeOptionLabel(employee: Employee): string {
  const parts = [employee.employee_no ? `${employee.name}（${employee.employee_no}）` : employee.name]
  if (employee.position) parts.push(employee.position)
  if (employee.responsible_operations.length) {
    parts.push(`负责：${employee.responsible_operations.map((type) => OPERATION_TYPE_LABELS[type]).join('、')}`)
  }
  return parts.join(' · ')
}

function passwordValidator(_rule: unknown, value: string, callback: (error?: Error) => void) {
  if (mode.value === 'create' && !value) callback(new Error('请输入初始密码'))
  else if (value && (value.length < 8 || value.length > 128)) callback(new Error('密码长度必须为8到128位'))
  else callback()
}
function confirmValidator(_rule: unknown, value: string, callback: (error?: Error) => void) {
  if (mode.value === 'create' && value !== form.password) callback(new Error('两次输入的密码不一致'))
  else callback()
}
function resetConfirmValidator(_rule: unknown, value: string, callback: (error?: Error) => void) {
  if (value !== resetForm.password) callback(new Error('两次输入的新密码不一致'))
  else callback()
}
const rules: FormRules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 3, max: 50, message: '用户名长度必须为3到50位', trigger: 'blur' },
    { pattern: /^[a-z0-9][a-z0-9_.-]*$/, message: '使用小写字母开头，仅含小写字母、数字、点、下划线或连字符', trigger: 'blur' },
  ],
  full_name: [{ required: true, message: '请输入姓名', trigger: 'blur' }, { max: 100, message: '姓名不能超过100字', trigger: 'blur' }],
  password: [{ validator: passwordValidator, trigger: 'blur' }],
  confirmPassword: [{ validator: confirmValidator, trigger: 'blur' }],
  role: [{ required: true, message: '请选择角色', trigger: 'change' }],
}
const resetRules: FormRules = {
  password: [{ required: true, message: '请输入新密码', trigger: 'blur' }, { min: 8, max: 128, message: '密码长度必须为8到128位', trigger: 'blur' }],
  confirmPassword: [{ required: true, message: '请再次输入新密码', trigger: 'blur' }, { validator: resetConfirmValidator, trigger: 'blur' }],
}

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try { rows.value = await fetchUsers(activeFilter.value === '' ? undefined : activeFilter.value === 'true') }
  catch (reason) { error.value = getErrorMessage(reason, '用户列表加载失败') }
  finally { loading.value = false }
}
async function loadEmployees() {
  try { employees.value = await fetchEmployees({ limit: 200 }) }
  catch { /* 关联员工选项加载失败时保留已有列表，仍可维护其他字段 */ }
}
function openCreate() {
  mode.value = 'create'; editing.value = null
  Object.assign(form, { username: '', full_name: '', password: '', confirmPassword: '', role: 'VIEWER', permissions: [...ROLE_TEMPLATES.VIEWER], is_active: true, employee_id: null })
  saveError.value = ''; dialogOpen.value = true; formRef.value?.clearValidate(); void loadEmployees()
}
function openEdit(row: UserRecord) {
  mode.value = 'edit'; editing.value = row
  Object.assign(form, { username: row.username, full_name: row.full_name, password: '', confirmPassword: '', role: row.role, permissions: [...(row.permissions || [])], is_active: row.is_active, employee_id: row.employee_id ?? null })
  saveError.value = ''; dialogOpen.value = true; formRef.value?.clearValidate(); void loadEmployees()
}
function updateRow(updated: UserRecord) { const index = rows.value.findIndex((item) => item.id === updated.id); if (index >= 0) rows.value[index] = updated }
function handleRoleChange(role: Role) { form.permissions = [...(ROLE_TEMPLATES[role] || [])] }
function resetPermissionsToTemplate() { form.permissions = [...(ROLE_TEMPLATES[form.role] || [])] }

async function save() {
  if (saving.value) return
  saveError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  if (mode.value === 'edit' && editing.value?.is_active && !form.is_active) {
    try { await ElMessageBox.confirm(`确认停用账号 ${form.username}？停用后该账号将无法继续登录。`, '确认停用账号', { type: 'warning', confirmButtonText: '确认停用', cancelButtonText: '取消' }) } catch { return }
  }
  saving.value = true
  try {
    if (mode.value === 'create') {
      await createUser({ username: form.username.trim().toLowerCase(), full_name: form.full_name.trim(), password: form.password, role: form.role, permissions: [...form.permissions], is_active: form.is_active, employee_id: form.employee_id })
      ElMessage.success('用户已创建')
    } else if (editing.value) {
      const updated = await updateUser(editing.value.id, { full_name: form.full_name.trim(), role: form.role, permissions: [...form.permissions], is_active: form.is_active, employee_id: form.employee_id })
      updateRow(updated)
      ElMessage.success('用户资料已更新')
    }
    dialogOpen.value = false
    await load()
  } catch (reason) { saveError.value = getErrorMessage(reason, '用户保存失败') }
  finally { saving.value = false }
}

function openReset(row: UserRecord) { resetTarget.value = row; resetForm.password = ''; resetForm.confirmPassword = ''; resetError.value = ''; resetOpen.value = true }
async function resetPassword() {
  if (!resetTarget.value || resetting.value) return
  resetError.value = ''
  const valid = await resetFormRef.value?.validate().catch(() => false)
  if (!valid) return
  try { await ElMessageBox.confirm(`确认重置 ${resetTarget.value.full_name}（${resetTarget.value.username}）的登录密码？`, '确认重置密码', { type: 'warning', confirmButtonText: '确认重置', cancelButtonText: '取消' }) } catch { return }
  resetting.value = true
  try {
    const updated = await resetUserPassword(resetTarget.value.id, resetForm.password)
    updateRow(updated)
    ElMessage.success('密码已重置')
    resetOpen.value = false
  } catch (reason) { resetError.value = getErrorMessage(reason, '密码重置失败') }
  finally { resetting.value = false }
}

onMounted(() => {
  void load()
  void loadEmployees()
})
</script>

<template>
  <section class="user-panel">
    <div class="panel-heading"><div><h2>本地账号与角色权限</h2><p>角色作为岗位模板自动带出权限，可在弹窗中逐项调整细粒度权限；用户名创建后不可修改，姓名、关联员工、启停和密码由管理员维护。关联员工且该员工负责当前操作时，登录后默认操作人最优先取本人。</p></div><div><el-button type="primary" :icon="Plus" :loading="saving" @click="openCreate">新建用户</el-button></div></div>
    <section class="toolbar"><div class="toolbar__field"><label for="user-active">账号状态</label><el-select id="user-active" v-model="activeFilter" style="width: 144px" @change="load"><el-option label="全部账号" value="" /><el-option label="仅启用" value="true" /><el-option label="仅停用" value="false" /></el-select></div></section>
    <el-alert v-if="error && rows.length" type="error" :title="error" show-icon :closable="false" />
    <AsyncState :loading="loading && !rows.length" :error="rows.length ? '' : error" :empty="!loading && !error && !rows.length" empty-text="当前筛选条件下暂无用户" @retry="load">
      <div class="table-panel"><el-table v-loading="loading" :data="rows" row-key="id" stripe>
        <el-table-column label="用户名 / 姓名" min-width="180" fixed="left"><template #default="{ row }"><span class="cell-primary numeric">{{ row.username }}<el-tag v-if="row.id === auth.user?.id" size="small" effect="plain" class="self-tag">当前账号</el-tag></span><span class="cell-secondary">{{ row.full_name }}</span></template></el-table-column>
        <el-table-column label="角色" width="150"><template #default="{ row }">{{ roleLabel(row.role) }}</template></el-table-column>
        <el-table-column label="权限" width="86" align="center"><template #default="{ row }"><el-tooltip :content="permissionLabels(row.permissions)" placement="top"><el-tag effect="plain" size="small">{{ row.permissions?.length || 0 }} 项</el-tag></el-tooltip></template></el-table-column>
        <el-table-column label="关联员工" width="130"><template #default="{ row }"><span v-if="row.employee_name">{{ row.employee_name }}</span><span v-else class="muted-text">—</span></template></el-table-column>
        <el-table-column label="状态" width="88" align="center"><template #default="{ row }"><el-tag :type="row.is_active ? 'success' : 'info'" effect="plain">{{ row.is_active ? '启用' : '停用' }}</el-tag></template></el-table-column>
        <el-table-column label="最后登录" width="164"><template #default="{ row }"><span class="numeric">{{ formatDateTime(row.last_login_at) }}</span></template></el-table-column>
        <el-table-column label="创建时间" width="164"><template #default="{ row }"><span class="numeric">{{ formatDateTime(row.created_at) }}</span></template></el-table-column>
        <el-table-column label="操作" width="168" fixed="right" align="center"><template #default="{ row }"><el-button text type="primary" @click="openEdit(row)">编辑</el-button><el-button text type="primary" @click="openReset(row)">重置密码</el-button></template></el-table-column>
      </el-table><div class="table-panel__footer"><span>当前结果 {{ rows.length }} 个账号</span><span>停用当前登录管理员等后端业务错误会原样展示</span></div></div>
    </AsyncState>

    <el-dialog v-model="dialogOpen" :title="dialogTitle" width="760px" :close-on-click-modal="false">
      <el-alert v-if="saveError" type="error" :title="saveError" show-icon :closable="false" class="dialog-error" />
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="save"><div class="form-grid">
        <el-form-item label="用户名" prop="username" required><el-input v-model="form.username" maxlength="50" :disabled="mode === 'edit' || saving" autocomplete="off" /></el-form-item>
        <el-form-item label="姓名" prop="full_name" required><el-input v-model="form.full_name" maxlength="100" :disabled="saving" /></el-form-item>
        <template v-if="mode === 'create'"><el-form-item label="初始密码" prop="password" required><el-input v-model="form.password" type="password" show-password maxlength="128" autocomplete="new-password" :disabled="saving" /></el-form-item><el-form-item label="确认初始密码" prop="confirmPassword" required><el-input v-model="form.confirmPassword" type="password" show-password maxlength="128" autocomplete="new-password" :disabled="saving" /></el-form-item></template>
        <el-form-item label="角色" prop="role" required><el-select v-model="form.role" class="full-control" :disabled="saving" @change="handleRoleChange"><el-option v-for="role in ROLE_OPTIONS" :key="role" :value="role" :label="roleLabel(role)" /></el-select></el-form-item>
        <el-form-item label="账号状态" prop="is_active"><el-switch v-model="form.is_active" inline-prompt active-text="启用" inactive-text="停用" :disabled="saving" /><span class="switch-note">停用立即失去登录资格</span></el-form-item>
        <el-form-item label="角色权限（可细粒度调整）" class="form-grid__full">
          <div class="permission-panel">
            <div class="permission-panel__header">
              <span>{{ roleDescription }}</span>
              <el-button text type="primary" size="small" :disabled="saving" @click="resetPermissionsToTemplate">按角色模板重置</el-button>
            </div>
            <div v-for="group in PERMISSION_GROUPS" :key="group.label" class="permission-group">
              <span class="permission-group__title">{{ group.label }}</span>
              <el-checkbox-group v-model="form.permissions" class="permission-group__options">
                <el-checkbox v-for="item in group.permissions" :key="item.code" :value="item.code" :disabled="saving">{{ item.label }}</el-checkbox>
              </el-checkbox-group>
            </div>
          </div>
        </el-form-item>
        <el-form-item label="关联员工（选填）" prop="employee_id" class="form-grid__full"><el-select v-model="form.employee_id" class="full-control" filterable clearable placeholder="不关联员工档案" :disabled="saving"><el-option v-for="item in employees" :key="item.id" :value="item.id" :label="employeeOptionLabel(item)" /></el-select><p class="link-hint">关联后，该员工登录且负责当前操作时默认操作人最优先取本人；取消关联后仅作为录入账号。</p></el-form-item>
      </div></el-form>
      <template #footer><el-button :disabled="saving" @click="dialogOpen = false">取消</el-button><el-button type="primary" :loading="saving" :disabled="saving" @click="save">{{ saving ? '正在保存…' : mode === 'create' ? '创建用户' : '保存修改' }}</el-button></template>
    </el-dialog>

    <el-dialog v-model="resetOpen" :title="`重置密码 · ${resetTarget?.username || ''}`" width="520px" :close-on-click-modal="false">
      <el-alert v-if="resetError" type="error" :title="resetError" show-icon :closable="false" class="dialog-error" />
      <el-form ref="resetFormRef" :model="resetForm" :rules="resetRules" label-position="top" @submit.prevent="resetPassword">
        <el-form-item label="新密码" prop="password" required><el-input v-model="resetForm.password" type="password" show-password maxlength="128" autocomplete="new-password" :disabled="resetting" /></el-form-item>
        <el-form-item label="确认新密码" prop="confirmPassword" required><el-input v-model="resetForm.confirmPassword" type="password" show-password maxlength="128" autocomplete="new-password" :disabled="resetting" /></el-form-item>
      </el-form>
      <template #footer><el-button :disabled="resetting" @click="resetOpen = false">取消</el-button><el-button type="danger" :loading="resetting" :disabled="resetting" @click="resetPassword">{{ resetting ? '正在重置…' : '重置密码' }}</el-button></template>
    </el-dialog>
  </section>
</template>

<style scoped>
.user-panel { display: flex; flex-direction: column; gap: 16px; }
.panel-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.panel-heading h2 { margin: 0; color: var(--text-strong); font-size: 17px; }
.panel-heading p { margin: 4px 0 0; color: var(--text-muted); }
.full-control { width: 100%; }
.self-tag { margin-left: 8px; }
.permission-panel { width: 100%; padding: 8px 10px; border: 1px solid var(--border-color); border-radius: 4px; background: var(--surface-muted); }
.permission-panel__header { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; color: var(--text-muted); font-size: 12px; }
.permission-group { display: grid; grid-template-columns: 92px minmax(0, 1fr); align-items: start; gap: 8px; padding: 4px 0; border-top: 1px dashed var(--border-color); }
.permission-group__title { padding-top: 4px; color: var(--text-regular); font-size: 12px; font-weight: 600; }
.permission-group__options { display: flex; flex-wrap: wrap; gap: 0 8px; }
.permission-group__options .el-checkbox { height: 24px; margin-right: 0; }
.switch-note { margin-left: 12px; color: var(--text-muted); font-size: 12px; }
.link-hint { width: 100%; margin: 4px 0 0; color: var(--text-muted); font-size: 12px; line-height: 1.5; }
@media (max-width: 640px) { .panel-heading { flex-direction: column; } }
</style>
