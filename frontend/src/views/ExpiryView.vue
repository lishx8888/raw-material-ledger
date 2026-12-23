<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { RefreshRight } from '@element-plus/icons-vue'
import { fetchExpiryLots, updateConfig } from '../api/operations'
import { fetchConfigs } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import ExpiryProcessPanel from '../components/ExpiryProcessPanel.vue'
import { ISSUE_SCOPE_LABELS, useIssueScope } from '../composables/useIssueScope'
import { useAuthStore } from '../stores/auth'
import type { ExpiryLot, SystemConfig } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { addWeight, formatDate, formatWeight } from '../utils/format'
import { materialInScope, materialUnit } from '../utils/materials'

const auth = useAuthStore()
const rows = ref<ExpiryLot[]>([])
const configs = ref<SystemConfig[]>([])
const loading = ref(false)
const loadError = ref('')
const keyword = ref('')
const selectedLot = ref<ExpiryLot | null>(null)
const warningSettingOpen = ref(false)
const warningSettingInput = ref<number | null>(30)
const warningSettingSaving = ref(false)
const warningSettingError = ref('')

const { scope: materialScope } = useIssueScope()
const scopeLabel = computed(() => ISSUE_SCOPE_LABELS[materialScope.value])
const canProcess = computed(() => auth.hasPermission('expire.process'))
const canSetWarning = computed(() => auth.hasPermission('config.manage'))
const warningDays = computed(() => {
  const raw = configs.value.find((item) => item.key === 'expiry_warning_days')?.value
  const value = raw === undefined || raw === '' ? NaN : Number(raw)
  return Number.isInteger(value) && value >= 0 && value <= 3650 ? value : 30
})
const pendingRows = computed(() =>
  rows.value.filter(
    (item) =>
      item.expiry_status === 'EXPIRED_PENDING'
      && materialInScope(item.lot.material, materialScope.value),
  ),
)
const expiringRows = computed(() => {
  const key = keyword.value.trim().toLowerCase()
  return rows.value.filter((item) => {
    if (item.expiry_status !== 'EXPIRING') return false
    if (!materialInScope(item.lot.material, materialScope.value)) return false
    if (!key) return true
    return (
      item.lot.lot_number.toLowerCase().includes(key)
      || item.lot.material.code.toLowerCase().includes(key)
      || item.lot.material.name.toLowerCase().includes(key)
    )
  })
})
const hasNextPending = computed(() =>
  pendingRows.value.some((item) => item.lot.id !== selectedLot.value?.lot.id),
)

function expiryRowKey(row: ExpiryLot) {
  return row.lot.id
}

function daysText(days: number) {
  return days > 0 ? `距到期 ${days} 天` : days === 0 ? '今天到期' : `已过期 ${Math.abs(days)} 天`
}

function processWeight(item: ExpiryLot) {
  return addWeight(item.lot.available_weight, item.lot.pending_sample_weight)
}

function selectLot(item: ExpiryLot) {
  selectedLot.value = item
}

function selectNextPending() {
  const next = pendingRows.value.find((item) => item.lot.id !== selectedLot.value?.lot.id)
  selectedLot.value = next || null
}

function openWarningSetting() {
  warningSettingInput.value = warningDays.value
  warningSettingError.value = ''
  warningSettingOpen.value = true
}

async function saveWarningSetting() {
  if (warningSettingSaving.value) return
  const value = warningSettingInput.value
  if (value === null || !Number.isInteger(value) || value < 0 || value > 3650) {
    warningSettingError.value = '临期提示天数必须为 0 到 3650 之间的整数'
    return
  }
  warningSettingSaving.value = true
  warningSettingError.value = ''
  try {
    const updated = await updateConfig('expiry_warning_days', String(value))
    const index = configs.value.findIndex((item) => item.key === 'expiry_warning_days')
    if (index >= 0) configs.value[index] = updated
    else configs.value = [...configs.value, updated]
    ElMessage.success('临期提示天数已更新')
    warningSettingOpen.value = false
    await load()
  } catch (error) {
    warningSettingError.value = getErrorMessage(error, '临期提示天数保存失败')
  } finally {
    warningSettingSaving.value = false
  }
}

async function load() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    const [list, configRows] = await Promise.all([fetchExpiryLots(), fetchConfigs()])
    rows.value = list
    configs.value = configRows
    if (
      (!selectedLot.value || !materialInScope(selectedLot.value.lot.material, materialScope.value))
      && pendingRows.value.length
    ) {
      selectedLot.value = pendingRows.value[0]
    }
  } catch (reason) {
    loadError.value = getErrorMessage(reason, '有效期批次加载失败')
  } finally {
    loading.value = false
  }
}

watch(materialScope, () => {
  if (selectedLot.value && materialInScope(selectedLot.value.lot.material, materialScope.value)) return
  selectedLot.value = pendingRows.value[0] || null
})

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>有效期管理</h1>
        <p>左侧处理已过期待处理批次；右侧查看快过期的原料并设置临期提示天数（默认 30 天）。到期日当天仍可使用，次日才视为过期；过期库存需人工确认，不代表实物已销毁。</p>
      </div>
      <div class="page-heading__actions">
        <span v-if="!canProcess" class="permission-note">当前角色仅可查看，不能执行过期处理</span>
      </div>
    </div>

    <el-alert
      v-if="loadError && rows.length"
      type="error"
      :title="`刷新失败：${loadError}，当前保留上次成功数据。`"
      show-icon
      :closable="false"
    />

    <AsyncState
      :loading="loading && !rows.length"
      :error="rows.length ? '' : loadError"
      :empty="false"
      loading-text="正在检查批次有效期…"
      @retry="load"
    >
      <div class="workspace-split">
        <aside class="workspace-sidebar">
          <section class="workspace-panel queue-panel" aria-label="过期待处理">
            <div class="workspace-panel__header">
              <div>
                <h2>过期待处理</h2>
                <span class="workspace-panel__sub">{{ pendingRows.length }} 批待处理</span>
              </div>
              <el-button text :icon="RefreshRight" :loading="loading" aria-label="刷新过期待处理列表" @click="load" />
            </div>
            <div class="queue-body">
              <div v-if="loading && !pendingRows.length" class="queue-loading">正在加载过期待处理批次…</div>
              <div v-else-if="pendingRows.length" class="queue-list">
                <div class="queue-columns" aria-hidden="true">
                  <span>名称</span><span>批号</span><span>待处理量</span>
                </div>
                <el-tooltip
                  v-for="item in pendingRows"
                  :key="item.lot.id"
                  placement="right"
                  :show-after="150"
                  :hide-after="0"
                >
                  <template #content>
                    <div class="queue-tooltip">
                      <div><span>原料：</span>{{ item.lot.material.code }} / {{ item.lot.material.name }}</div>
                      <div><span>批号：</span>{{ item.lot.lot_number }}</div>
                      <div><span>有效期：</span>{{ formatDate(item.lot.expiry_date) }}（{{ daysText(item.days_to_expiry) }}）</div>
                      <div><span>可用库存：</span>{{ formatWeight(item.lot.available_weight, materialUnit(item.lot.material)) }} {{ materialUnit(item.lot.material) }}</div>
                      <div><span>待取样：</span>{{ formatWeight(item.lot.pending_sample_weight, materialUnit(item.lot.material)) }} {{ materialUnit(item.lot.material) }}</div>
                      <div><span>可处理数量：</span>{{ formatWeight(processWeight(item), materialUnit(item.lot.material)) }} {{ materialUnit(item.lot.material) }}</div>
                      <div><span>包装数：</span>{{ item.lot.package_count }} 包</div>
                    </div>
                  </template>
                  <button
                    type="button"
                    class="queue-row"
                    :class="{ 'is-selected': selectedLot?.lot.id === item.lot.id }"
                    @click="selectLot(item)"
                  >
                    <span class="queue-item__name">{{ item.lot.material.name }}</span>
                    <span class="queue-item__lot numeric">{{ item.lot.lot_number }}</span>
                    <span class="queue-item__qty numeric">{{ formatWeight(processWeight(item), materialUnit(item.lot.material)) }} {{ materialUnit(item.lot.material) }}</span>
                  </button>
                </el-tooltip>
              </div>
              <el-empty v-else :image-size="44" :description="`当前类型（${scopeLabel}）暂无过期待处理批次`">
                <p class="queue-empty-hint">已过期且有可用或待取样库存的批次会进入此列表</p>
              </el-empty>
            </div>
          </section>

          <ExpiryProcessPanel
            :item="selectedLot"
            :has-next="hasNextPending"
            @saved="load"
            @next="selectNextPending"
          />
        </aside>

        <section class="table-panel records-panel" aria-label="快过期的原料">
          <div class="table-panel__header">
            <span>快过期的原料</span>
            <div class="expiry-header-actions">
              <span class="config-hint">临期提示：{{ warningDays }} 天</span>
              <el-button v-if="canSetWarning" text @click="openWarningSetting">临期天数设置</el-button>
              <el-button text :icon="RefreshRight" :loading="loading" @click="load">刷新</el-button>
            </div>
          </div>
          <div class="records-panel__filters" aria-label="快过期原料筛选">
            <div class="toolbar__field">
              <label for="expiry-keyword">批次或原料</label>
              <el-input
                id="expiry-keyword"
                v-model="keyword"
                clearable
                placeholder="输入原料名称、编码或批号"
                style="width: 240px"
              />
            </div>
          </div>

          <div class="records-panel__body">
            <div class="records-table-wrap">
              <el-table
                v-loading="loading"
                :data="expiringRows"
                :row-key="expiryRowKey"
                stripe
                height="100%"
                class="expiry-table"
              >
                <el-table-column label="批次 / 原料" min-width="150" show-overflow-tooltip>
                  <template #default="{ row }">
                    <span class="cell-primary numeric">{{ row.lot.lot_number }}</span>
                    <span class="cell-secondary">{{ row.lot.material.code }} / {{ row.lot.material.name }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="有效期 / 到期" width="132">
                  <template #default="{ row }">
                    <span class="cell-primary numeric">{{ formatDate(row.lot.expiry_date) }}</span>
                    <span class="cell-secondary">{{ daysText(row.days_to_expiry) }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="可用库存" width="92" align="right">
                  <template #default="{ row }"><span class="numeric">{{ formatWeight(row.lot.available_weight, materialUnit(row.lot.material)) }}</span></template>
                </el-table-column>
                <el-table-column label="待取样" width="80" align="right">
                  <template #default="{ row }"><span class="numeric">{{ formatWeight(row.lot.pending_sample_weight, materialUnit(row.lot.material)) }}</span></template>
                </el-table-column>
                <el-table-column label="批次库存" width="92" align="right">
                  <template #default="{ row }"><span class="weight-value numeric">{{ formatWeight(row.lot.stock_weight, materialUnit(row.lot.material)) }}</span></template>
                </el-table-column>
                <el-table-column prop="lot.package_count" label="包装数" width="60" align="right" />
                <template #empty>
                  <div class="empty-hint">{{ keyword.trim() ? '没有符合筛选条件的快过期原料' : `当前类型（${scopeLabel}）暂无快过期的原料` }}</div>
                </template>
              </el-table>
            </div>
          </div>

          <div class="table-panel__footer">
            <span>当前显示 {{ expiringRows.length }} 批快过期原料</span>
            <span>临期提示 {{ warningDays }} 天；到期日当天仍可用，次日视为过期</span>
          </div>
        </section>
      </div>
    </AsyncState>

    <el-dialog v-model="warningSettingOpen" title="临期提示天数设置" width="460px" :close-on-click-modal="false">
      <el-alert
        type="info"
        title="默认 30 天。设置后，有效期在今天起 N 天内（含今天）且尚未过期的批次会显示在“快过期的原料”中；到期日当天仍可使用，次日才视为过期；修改仅影响临期提示，不重算库存流水。"
        show-icon
        :closable="false"
        class="result-alert"
      />
      <el-form label-position="top" @submit.prevent="saveWarningSetting">
        <el-form-item label="临期提示天数（天）" required :error="warningSettingError">
          <el-input-number
            v-model="warningSettingInput"
            class="full-width"
            :min="0"
            :max="3650"
            :precision="0"
            :controls="false"
            :disabled="warningSettingSaving"
          />
        </el-form-item>
      </el-form>
      <p class="panel-hint">当前设置：{{ warningDays }} 天（系统配置 expiry_warning_days）。</p>
      <template #footer>
        <el-button :disabled="warningSettingSaving" @click="warningSettingOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="warningSettingSaving"
          :disabled="warningSettingSaving"
          @click="saveWarningSetting"
        >
          {{ warningSettingSaving ? '正在保存…' : '保存天数' }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.permission-note {
  color: var(--text-muted);
  font-size: 12px;
}

.queue-panel {
  flex: 0 0 auto;
  height: 190px;
}

.queue-body {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.queue-loading {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  justify-content: center;
  padding: 12px 14px;
  color: var(--text-muted);
  font-size: 12px;
}

.queue-list {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
}

.queue-body > .el-empty {
  flex: 1 1 auto;
  min-height: 0;
  padding: 8px 0;
}

.queue-columns,
.queue-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 112px 94px;
  align-items: center;
  gap: 8px;
  width: 100%;
}

.queue-columns {
  padding: 4px 14px;
  border-bottom: 1px solid var(--border-color);
  background: var(--surface-muted);
  color: var(--text-muted);
  font-size: 11px;
}

.queue-columns span:nth-child(2),
.queue-columns span:nth-child(3) {
  text-align: right;
}

.queue-row {
  padding: 5px 14px;
  border: 0;
  border-bottom: 1px solid var(--border-color);
  border-left: 3px solid transparent;
  background: #fff;
  color: var(--text-regular);
  font-size: 12px;
  cursor: pointer;
  text-align: left;
}

.queue-row:hover {
  background: var(--surface-muted);
}

.queue-row.is-selected {
  border-left-color: var(--color-primary);
  background: var(--color-primary-soft);
}

.queue-item__name,
.queue-item__lot {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-item__lot,
.queue-item__qty {
  text-align: right;
  white-space: nowrap;
}

.queue-item__qty {
  color: var(--color-primary-dark);
  font-weight: 650;
}

.queue-tooltip {
  display: flex;
  flex-direction: column;
  gap: 2px;
  line-height: 1.5;
}

.queue-tooltip span {
  color: rgba(255, 255, 255, 0.72);
}

.queue-empty-hint {
  margin: 4px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}

.expiry-header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.config-hint {
  color: var(--text-muted);
  font-size: 12px;
  white-space: nowrap;
}

.expiry-header-actions .el-button + .el-button {
  margin-left: 0;
}

.expiry-table :deep(.cell) {
  padding: 0 8px;
}
</style>
