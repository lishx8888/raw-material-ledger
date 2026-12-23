<script setup lang="ts">
import { formatWeight } from '../utils/format'

withDefaults(defineProps<{
  items: Array<{ label: string; value: string | null; tone?: 'primary' | 'warning' | 'danger' | 'neutral' }>
  unit?: string
}>(), { items: () => [], unit: 'kg' })
</script>

<template>
  <div class="weight-metrics">
    <div v-for="item in items" :key="item.label" :class="`weight-metric--${item.tone || 'neutral'}`">
      <span>{{ item.label }}</span>
      <strong class="numeric">{{ formatWeight(item.value, unit) }} <small>{{ unit }}</small></strong>
    </div>
  </div>
</template>

<style scoped>
.weight-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(128px, 1fr)); border: 1px solid var(--border-color); border-radius: 4px; background: #fff; }
.weight-metrics > div { min-width: 0; padding: 12px 16px; border-right: 1px solid var(--border-color); border-top: 3px solid transparent; }
.weight-metrics > div:last-child { border-right: 0; }
.weight-metrics span { display: block; color: var(--text-muted); font-size: 12px; }
.weight-metrics strong { display: block; margin-top: 4px; overflow-wrap: anywhere; color: var(--text-strong); font-size: 24px; line-height: 1.3; }
.weight-metrics small { color: var(--text-muted); font-family: "Microsoft YaHei", sans-serif; font-size: 11px; font-weight: 500; }
.weight-metric--primary { border-top-color: var(--color-primary) !important; }
.weight-metric--primary strong { color: var(--color-primary-dark); }
.weight-metric--warning { border-top-color: var(--color-warning) !important; }
.weight-metric--warning strong { color: var(--color-warning); }
.weight-metric--danger { border-top-color: var(--color-danger) !important; }
.weight-metric--danger strong { color: var(--color-danger); }
@media (max-width: 640px) { .weight-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } .weight-metrics > div { padding: 12px; border-bottom: 1px solid var(--border-color); } .weight-metrics strong { font-size: 21px; } }
</style>
