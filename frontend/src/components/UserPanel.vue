<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { Plus, RefreshRight } from '@element-plus/icons-vue'
import { createUser, fetchUsers, resetUserPassword, updateUser } from '../api/operations'
import { useAuthStore } from '../stores/auth'
import type { Role, UserRecord } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDateTime } from '../utils/format'
import { roleLabel } from '../utils/labels'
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
const form = reactive({ username: '', full_name: '', password: '', confirmPassword: '', role: 'VIEWER' as Role, is_active: true })
const resetOpen = ref(false)
const resetTarget = ref<UserRecord | null>(null)
const resetFormRef = ref<FormInstance>()
const resetForm = reactive({ password: '', confirmPassword: '' })
const resetting = ref(false)
const resetError = ref('')
const dialogTitle = computed(() => mode.value === 'create' ? '新建用户' : `编辑用户 · ${editing.value?.username || ''}`)
const roleOptions: Role[] = ['ADMIN', 'WAREHOUSE', 'SAMPLER', 'PRODUCTION', 'VIEWER']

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
function openCreate() {
  mode.value = 'create'; editing.value = null
  Object.assign(form, { username: '', full_name: '', password: '', confirmPassword: '', role: 'VIEWER', is_active: true })
  saveError.value = ''; dialogOpen.value = true; formRef.value?.clearValidate()
}
function openEdit(row: UserRecord) {
  mode.value = 'edit'; editing.value = row
  Object.assign(form, { username: row.username, full_name: row.full_name, password: '', confirmPassword: '', role: row.role, is_active: row.is_active })
  saveError.value = ''; dialogOpen.value = true; formRef.value?.clearValidate()
}
function updateRow(updated: UserRecord) { const index = rows.value.findIndex((item) => item.id === updated.id); if (index >= 0) rows.value[index] = updated }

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
      await createUser({ username: form.username.trim().toLowerCase(), full_name: form.full_name.trim(), password: form.password, role: form.role, is_active: form.is_active })
      ElMessage.success('用户已创建')
    } else if (editing.value) {
      const updated = await updateUser(editing.value.id, { full_name: form.full_name.trim(), role: form.role, is_active: form.is_active })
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

onMounted(load)
</script>

<template>
  <section class="user-panel">
    <div class="panel-heading"><div><h2>本地账号与角色</h2><p>用户名创建后不可修改；姓名、角色、启停和密码由管理员维护。</p></div><div><el-button :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button><el-button type="primary" :icon="Plus" @click="openCreate">新建用户</el-button></div></div>
    <section class="toolbar"><div class="toolbar__field"><label for="user-active">账号状态</label><el-select id="user-active" v-model="activeFilter" style="width: 144px" @change="load"><el-option label="全部账号" value="" /><el-option label="仅启用" value="true" /><el-option label="仅停用" value="false" /></el-select></div></section>
    <el-alert v-if="error && rows.length" type="error" :title="error" show-icon :closable="false" />
    <AsyncState :loading="loading && !rows.length" :error="rows.length ? '' : error" :empty="!loading && !error && !rows.length" empty-text="当前筛选条件下暂无用户" @retry="load">
      <div class="table-panel"><el-table v-loading="loading" :data="rows" row-key="id" stripe>
        <el-table-column label="用户名 / 姓名" min-width="180" fixed="left"><template #default="{ row }"><span class="cell-primary numeric">{{ row.username }}<el-tag v-if="row.id === auth.user?.id" size="small" effect="plain" class="self-tag">当前账号</el-tag></span><span class="cell-secondary">{{ row.full_name }}</span></template></el-table-column>
        <el-table-column label="角色" width="136"><template #default="{ row }">{{ roleLabel(row.role) }}</template></el-table-column>
        <el-table-column label="状态" width="88" align="center"><template #default="{ row }"><el-tag :type="row.is_active ? 'success' : 'info'" effect="plain">{{ row.is_active ? '启用' : '停用' }}</el-tag></template></el-table-column>
        <el-table-column label="最后登录" width="164"><template #default="{ row }"><span class="numeric">{{ formatDateTime(row.last_login_at) }}</span></template></el-table-column>
        <el-table-column label="创建时间" width="164"><template #default="{ row }"><span class="numeric">{{ formatDateTime(row.created_at) }}</span></template></el-table-column>
        <el-table-column label="操作" width="168" fixed="right" align="center"><template #default="{ row }"><el-button text type="primary" @click="openEdit(row)">编辑</el-button><el-button text type="primary" @click="openReset(row)">重置密码</el-button></template></el-table-column>
      </el-table><div class="table-panel__footer"><span>当前结果 {{ rows.length }} 个账号</span><span>停用当前登录管理员等后端业务错误会原样展示</span></div></div>
    </AsyncState>

    <el-dialog v-model="dialogOpen" :title="dialogTitle" width="600px" :close-on-click-modal="false">
      <el-alert v-if="saveError" type="error" :title="saveError" show-icon :closable="false" class="dialog-error" />
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="save"><div class="form-grid">
        <el-form-item label="用户名" prop="username" required><el-input v-model="form.username" maxlength="50" :disabled="mode === 'edit' || saving" autocomplete="off" /></el-form-item>
        <el-form-item label="姓名" prop="full_name" required><el-input v-model="form.full_name" maxlength="100" :disabled="saving" /></el-form-item>
        <template v-if="mode === 'create'"><el-form-item label="初始密码" prop="password" required><el-input v-model="form.password" type="password" show-password maxlength="128" autocomplete="new-password" :disabled="saving" /></el-form-item><el-form-item label="确认初始密码" prop="confirmPassword" required><el-input v-model="form.confirmPassword" type="password" show-password maxlength="128" autocomplete="new-password" :disabled="saving" /></el-form-item></template>
        <el-form-item label="角色" prop="role" required><el-select v-model="form.role" class="full-control" :disabled="saving"><el-option v-for="role in roleOptions" :key="role" :value="role" :label="roleLabel(role)" /></el-select></el-form-item>
        <el-form-item label="账号状态" prop="is_active"><el-switch v-model="form.is_active" inline-prompt active-text="启用" inactive-text="停用" :disabled="saving" /><span class="switch-note">停用立即失去登录资格</span></el-form-item>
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
.switch-note { margin-left: 12px; color: var(--text-muted); font-size: 12px; }
@media (max-width: 640px) { .panel-heading { flex-direction: column; } }
</style>
