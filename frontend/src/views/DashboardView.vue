<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { RefreshRight, Right } from '@element-plus/icons-vue'
import { fetchDashboard } from '../api/resources'
import AsyncState from '../components/AsyncState.vue'
import { useAuthStore } from '../stores/auth'
import type { DashboardData } from '../types/api'
import { getErrorMessage } from '../utils/errors'
import { formatDateTime, formatWeight } from '../utils/format'

const router = useRouter()
const auth = useAuthStore()
const data = ref<DashboardData | null>(null)
const loading = ref(false)
const loadError = ref('')
const refreshedAt = ref('')
const canCreateInbound = computed(() => auth.hasRole(['ADMIN', 'WAREHOUSE']))

async function loadDashboard() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    data.value = await fetchDashboard()
    refreshedAt.value = formatDateTime(new Date().toISOString())
  } catch (error) {
    loadError.value = getErrorMessage(error, '工作台数据加载失败')
  } finally {
    loading.value = false
  }
}

function go(path: string) {
  void router.push(path)
}

onMounted(loadDashboard)
</script>

<template>
  <div class="page dashboard-page">
    <div class="page-heading">
      <div class="page-heading__copy">
        <h1>工作台</h1>
        <p>优先处理待办批次，重量数据均来自库存汇总接口。</p>
      </div>
      <div class="page-heading__actions">
        <span v-if="refreshedAt" class="refresh-time numeric">更新于 {{ refreshedAt }}</span>
        <el-button :icon="RefreshRight" :loading="loading" @click="loadDashboard">刷新</el-button>
      </div>
    </div>

    <el-alert
      v-if="loadError && data"
      type="error"
      :title="`刷新失败：${loadError}，当前保留上次成功数据。`"
      show-icon
      :closable="false"
    />

    <AsyncState :loading="loading && !data" :error="data ? '' : loadError" loading-text="正在汇总待办与库存重量…" @retry="loadDashboard">
      <template v-if="data">
        <section class="metric-strip" aria-label="库存与待办摘要">
          <button class="metric-item" type="button" @click="go('/sampling')">
            <span class="metric-item__label">待取样</span>
            <span class="metric-item__value numeric">{{ data.pending_inbound_count }}<small>单</small></span>
            <span class="metric-item__link">进入取样 <el-icon><Right /></el-icon></span>
          </button>
          <button class="metric-item" type="button" @click="go('/returns')">
            <span class="metric-item__label">待退料</span>
            <span class="metric-item__value numeric">{{ data.pending_return_count }}<small>单</small></span>
            <span class="metric-item__link">查看入口 <el-icon><Right /></el-icon></span>
          </button>
          <button class="metric-item metric-item--warning" type="button" @click="go('/expiry')">
            <span class="metric-item__label">临期批次</span>
            <span class="metric-item__value numeric">{{ data.expiring_lot_count }}<small>批</small></span>
            <span class="metric-item__link">查看有效期 <el-icon><Right /></el-icon></span>
          </button>
          <button class="metric-item metric-item--danger" type="button" @click="go('/inventory')">
            <span class="metric-item__label">过期重量</span>
            <span class="metric-item__value metric-item__value--weight numeric">{{ formatWeight(data.expired_weight) }}<small>kg</small></span>
            <span class="metric-item__link">查看库存入口 <el-icon><Right /></el-icon></span>
          </button>
          <button class="metric-item metric-item--primary" type="button" @click="go('/inventory')">
            <span class="metric-item__label">可用重量</span>
            <span class="metric-item__value metric-item__value--weight numeric">{{ formatWeight(data.available_weight) }}<small>kg</small></span>
            <span class="metric-item__link">查看库存入口 <el-icon><Right /></el-icon></span>
          </button>
        </section>

        <div class="dashboard-grid">
          <section class="work-queue" aria-labelledby="queue-title">
            <div class="section-heading">
              <div>
                <h2 id="queue-title">业务处理入口</h2>
                <p>按标准流程登记，不在前端直接修改库存余额。</p>
              </div>
            </div>
            <div class="queue-list">
              <button v-if="canCreateInbound" type="button" @click="go('/inbounds?action=create')">
                <span class="queue-index numeric">01</span>
                <span><strong>登记新入库</strong><small>选择原料，录入本批次规格与实际包装数量</small></span>
                <el-icon><Right /></el-icon>
              </button>
              <button type="button" @click="go('/sampling')">
                <span class="queue-index numeric">02</span>
                <span><strong>处理待取样批次</strong><small>当前 {{ data.pending_inbound_count }} 单待处理，选择一个包装取样</small></span>
                <el-icon><Right /></el-icon>
              </button>
              <button type="button" @click="go('/inbounds')">
                <span class="queue-index numeric">03</span>
                <span><strong>核对入库与包装</strong><small>查看批次、取样记录及每包当前余量</small></span>
                <el-icon><Right /></el-icon>
              </button>
            </div>
          </section>

          <aside class="workflow-note" aria-labelledby="workflow-title">
            <span class="workflow-note__kicker">标准流程</span>
            <h2 id="workflow-title">先取样，再形成可用库存</h2>
            <ol>
              <li><span>1</span>建立并启用原料资料</li>
              <li><span>2</span>按单批次登记入库</li>
              <li><span>3</span>从一个包装中按配置量取样</li>
              <li><span>4</span>按需求量领用并完成退料</li>
            </ol>
            <p>整包装的实际规格以入库批次为准；散包装按实际来货重量登记。</p>
          </aside>
        </div>
      </template>
    </AsyncState>
  </div>
</template>

<style scoped>
.refresh-time {
  color: var(--text-muted);
  font-size: 11px;
}

.metric-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(120px, 0.75fr)) repeat(2, minmax(200px, 1.25fr));
  overflow: hidden;
  border: 1px solid var(--border-color);
  border-radius: 4px;
  background: #fff;
}

.metric-item {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  min-width: 0;
  min-height: 152px;
  padding: 20px;
  border: 0;
  border-right: 1px solid var(--border-color);
  background: #fff;
  color: var(--text-regular);
  cursor: pointer;
  text-align: left;
}

.metric-item:last-child {
  border-right: 0;
}

.metric-item:hover {
  background: var(--surface-muted);
}

.metric-item::before {
  position: absolute;
  inset: 0 auto 0 0;
  width: 3px;
  background: transparent;
  content: '';
}

.metric-item--warning::before {
  background: var(--color-warning);
}

.metric-item--danger::before {
  background: var(--color-danger);
}

.metric-item--primary::before {
  background: var(--color-primary);
}

.metric-item__label {
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 600;
}

.metric-item__value {
  margin-top: 8px;
  color: var(--text-strong);
  font-size: 36px;
  font-weight: 650;
  line-height: 1.2;
  letter-spacing: -0.04em;
}

.metric-item__value--weight {
  font-size: clamp(24px, 2.2vw, 34px);
}

.metric-item--warning .metric-item__value {
  color: var(--color-warning);
}

.metric-item--danger .metric-item__value {
  color: var(--color-danger);
}

.metric-item--primary .metric-item__value {
  color: var(--color-primary-dark);
}

.metric-item__value small {
  margin-left: 8px;
  color: var(--text-muted);
  font-family: "Microsoft YaHei", sans-serif;
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0;
}

.metric-item__link {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: auto;
  padding-top: 12px;
  color: var(--color-primary);
  font-size: 12px;
}

.dashboard-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.6fr) minmax(280px, 0.8fr);
  gap: 16px;
}

.work-queue,
.workflow-note {
  border-top: 2px solid var(--color-primary);
  background: #fff;
}

.work-queue {
  border-right: 1px solid var(--border-color);
  border-bottom: 1px solid var(--border-color);
  border-left: 1px solid var(--border-color);
}

.section-heading {
  padding: 16px 20px;
  border-bottom: 1px solid var(--border-color);
}

.section-heading h2,
.workflow-note h2 {
  margin: 0;
  color: var(--text-strong);
  font-size: 16px;
}

.section-heading p {
  margin: 4px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}

.queue-list button {
  display: grid;
  grid-template-columns: 40px minmax(0, 1fr) 20px;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 72px;
  padding: 12px 20px;
  border: 0;
  border-bottom: 1px solid var(--border-color);
  background: #fff;
  color: var(--text-regular);
  cursor: pointer;
  text-align: left;
}

.queue-list button:last-child {
  border-bottom: 0;
}

.queue-list button:hover {
  background: var(--surface-muted);
}

.queue-list strong,
.queue-list small {
  display: block;
}

.queue-list strong {
  color: var(--text-strong);
  font-size: 14px;
}

.queue-list small {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 12px;
}

.queue-index {
  color: var(--border-strong);
  font-size: 20px;
}

.queue-list .el-icon {
  color: var(--color-primary);
}

.workflow-note {
  padding: 20px;
  border-right: 1px solid var(--border-color);
  border-bottom: 1px solid var(--border-color);
  border-left: 1px solid var(--border-color);
}

.workflow-note__kicker {
  display: block;
  margin-bottom: 8px;
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 650;
  letter-spacing: 0.08em;
}

.workflow-note ol {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 20px 0;
  padding: 0;
  list-style: none;
}

.workflow-note li {
  display: flex;
  align-items: center;
  gap: 8px;
}

.workflow-note li span {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  flex: 0 0 24px;
  border: 1px solid var(--border-strong);
  border-radius: 50%;
  color: var(--color-primary);
  font-family: Consolas, monospace;
  font-size: 12px;
}

.workflow-note > p {
  margin: 0;
  padding-top: 16px;
  border-top: 1px solid var(--border-color);
  color: var(--text-muted);
  font-size: 12px;
}

@media (max-width: 1280px) {
  .metric-strip {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .metric-item {
    min-height: 136px;
    border-bottom: 1px solid var(--border-color);
  }

  .metric-item:nth-child(3) {
    border-right: 0;
  }

  .metric-item:nth-child(4),
  .metric-item:nth-child(5) {
    border-bottom: 0;
  }

  .metric-item:nth-child(4) {
    grid-column: span 1;
  }

  .metric-item:nth-child(5) {
    grid-column: span 2;
  }
}

@media (max-width: 800px) {
  .dashboard-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 640px) {
  .refresh-time {
    display: none;
  }

  .metric-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .metric-item {
    min-height: 132px;
    padding: 16px;
    border-right: 1px solid var(--border-color) !important;
    border-bottom: 1px solid var(--border-color) !important;
  }

  .metric-item:nth-child(even) {
    border-right: 0 !important;
  }

  .metric-item:nth-child(5) {
    grid-column: 1 / -1;
    border-right: 0 !important;
    border-bottom: 0 !important;
  }

  .metric-item__value {
    font-size: 30px;
  }

  .metric-item__value--weight {
    font-size: 24px;
  }

  .queue-list button {
    padding: 12px;
  }
}
</style>
