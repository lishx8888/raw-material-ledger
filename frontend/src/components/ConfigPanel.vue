<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { RefreshRight } from '@element-plus/icons-vue'
import { updateConfig } from '../api/operations'
import { fetchConfigs } from '../api/resources'
import type { SystemConfig } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDateTime, formatWeight, isWeightGreaterThan, normalizeWeight } from '../utils/format'
import AsyncState from './AsyncState.vue'

const allowedKeys = ['issue_action_name', 'sample_weight_kg', 'expiry_warning_days']
const rows = ref<SystemConfig[]>([])
const loading = ref(false)
const error = ref('')
const dialogOpen = ref(false)
const editing = ref<SystemConfig | null>(null)
const value = ref('')
const saving = ref(false)
const saveError = ref('')
const dialogTitle = computed(() => editing.value ? `修改配置 · ${editing.value.key}` : '修改配置')

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try { rows.value = (await fetchConfigs()).filter((item) => allowedKeys.includes(item.key)) }
  catch (reason) { error.value = getErrorMessage(reason, '系统配置加载失败') }
  finally { loading.value = false }
}

function displayValue(item: SystemConfig) {
  if (item.key === 'sample_weight_kg') return `${formatWeight(item.value)} kg`
  if (item.key === 'expiry_warning_days') return `${item.value} 天`
  return item.value
}
function openEdit(item: SystemConfig) { editing.value = item; value.value = item.value; saveError.value = ''; dialogOpen.value = true }
function validate(): string {
  const text = value.value.trim()
  if (!editing.value || !text) return '配置值不能为空'
  if (editing.value.key === 'issue_action_name' && text.length > 100) return '动作显示名不能超过100字'
  if (editing.value.key === 'sample_weight_kg') {
    const normalized = normalizeWeight(text)
    if (normalized === null || !isWeightGreaterThan(normalized, '0')) return '取样量必须大于0且最多三位小数'
  }
  if (editing.value.key === 'expiry_warning_days' && (!/^\d+$/.test(text) || Number(text) > 3650)) return '临期预警天数必须是0到3650的整数'
  return ''
}

async function save() {
  if (!editing.value || saving.value) return
  saveError.value = validate()
  if (saveError.value) return
  saving.value = true
  try {
    const key = editing.value.key
    const text = value.value.trim()
    const nextValue = key === 'sample_weight_kg' ? normalizeWeight(text) as string : key === 'expiry_warning_days' ? String(Number(text)) : text
    const updated = await updateConfig(key, nextValue)
    const index = rows.value.findIndex((item) => item.key === key)
    if (index >= 0) rows.value[index] = updated
    ElMessage.success('系统配置已更新')
    dialogOpen.value = false
  } catch (reason) { saveError.value = getErrorMessage(reason, '配置保存失败') }
  finally { saving.value = false }
}

onMounted(load)
</script>

<template>
  <section class="config-panel">
    <div class="panel-heading"><div><h2>业务参数</h2><p>仅维护后端允许的三个配置项，保存后立即使用服务端返回值。</p></div><el-button :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button></div>
    <el-alert type="info" title="动作显示名只改变界面与台账显示，底层动作编码保持 ISSUE；取样量和预警天数由后端校验。" show-icon :closable="false" />
    <AsyncState :loading="loading && !rows.length" :error="rows.length ? '' : error" :empty="!loading && !error && !rows.length" empty-text="暂无可用系统配置" @retry="load">
      <div class="table-panel">
        <el-table v-loading="loading" :data="rows" row-key="key">
          <el-table-column label="配置项" min-width="220"><template #default="{ row }"><span class="cell-primary numeric">{{ row.key }}</span><span class="cell-secondary">{{ row.description }}</span></template></el-table-column>
          <el-table-column label="当前值" min-width="160"><template #default="{ row }"><span class="weight-value">{{ displayValue(row) }}</span></template></el-table-column>
          <el-table-column label="默认值" width="136"><template #default="{ row }">{{ row.default_value }}</template></el-table-column>
          <el-table-column label="配置来源" width="112" align="center"><template #default="{ row }"><el-tag :type="row.is_configured ? 'primary' : 'info'" effect="plain">{{ row.is_configured ? '已自定义' : '系统默认' }}</el-tag></template></el-table-column>
          <el-table-column label="更新时间" width="164"><template #default="{ row }"><span class="numeric">{{ formatDateTime(row.updated_at) }}</span></template></el-table-column>
          <el-table-column label="操作" width="88" align="center"><template #default="{ row }"><el-button text type="primary" @click="openEdit(row)">修改</el-button></template></el-table-column>
        </el-table>
      </div>
    </AsyncState>

    <el-dialog v-model="dialogOpen" :title="dialogTitle" width="520px" :close-on-click-modal="false">
      <el-alert v-if="editing?.key === 'sample_weight_kg'" type="warning" title="修改取样量仅影响之后发生的取样业务，历史取样记录和库存流水不会被重算" show-icon :closable="false" class="config-warning" />
      <el-form label-position="top" @submit.prevent="save">
        <el-form-item :label="editing?.description || '配置值'" required :error="saveError">
          <el-input v-if="editing?.key === 'issue_action_name'" v-model="value" maxlength="100" show-word-limit :disabled="saving" />
          <el-input v-else-if="editing?.key === 'sample_weight_kg'" v-model="value" placeholder="例如 0.060" :disabled="saving"><template #append>kg</template></el-input>
          <el-input v-else v-model="value" placeholder="0 到 3650 的整数" :disabled="saving"><template #append>天</template></el-input>
        </el-form-item>
      </el-form>
      <p class="config-default">系统默认值：{{ editing?.default_value }}</p>
      <template #footer><el-button :disabled="saving" @click="dialogOpen = false">取消</el-button><el-button type="primary" :loading="saving" :disabled="saving" @click="save">{{ saving ? '正在保存…' : '保存配置' }}</el-button></template>
    </el-dialog>
  </section>
</template>

<style scoped>
.config-panel { display: flex; flex-direction: column; gap: 16px; }
.panel-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.panel-heading h2 { margin: 0; color: var(--text-strong); font-size: 17px; }
.panel-heading p { margin: 4px 0 0; color: var(--text-muted); }
.config-warning { margin-bottom: 16px; }
.config-default { margin: 0; color: var(--text-muted); font-size: 12px; }
</style>
