<template>
  <el-popover :visible="visible" :virtual-ref="anchor" virtual-triggering :width="640" placement="bottom" :persistent="false">
    <div class="version-req-popover" @mouseenter="$emit('keep-open')" @mouseleave="$emit('leave')">
      <strong>{{ node?.version_no }} · 合入需求</strong>
      <p class="scope-note">按计划交付版本关联；不等同于代码已实际合入。</p>
      <div v-if="loading" role="status">需求加载中…</div>
      <el-alert v-else-if="error" type="error" :closable="false" :title="error" />
      <template v-else-if="data">
        <el-tabs v-model="tab" @tab-change="page = 1">
          <el-tab-pane :label="`产品需求 (${data.products.length})`" name="products" />
          <el-tab-pane :label="`领域需求 (${data.domains.length})`" name="domains" />
        </el-tabs>
        <el-table :data="pageItems" border size="small" max-height="330" empty-text="该版本暂无关联需求">
          <el-table-column label="需求编号" width="155">
            <template #default="{ row }"><div>{{ row.req_no || '—' }}</div><div v-if="row.ar_no">AR：{{ row.ar_no }}</div></template>
          </el-table-column>
          <el-table-column prop="title" label="需求名称" min-width="180" />
          <el-table-column prop="owner" label="责任人" width="85" />
          <el-table-column prop="planned_version" label="交付版本" width="150" />
        </el-table>
        <el-pagination v-if="items.length > 8" v-model:current-page="page" :total="items.length" :page-size="8" small layout="total, prev, pager, next" />
        <p v-if="data.changed[tab]" class="scope-note">另有 {{ data.changed[tab] }} 条已变更需求，未计入交付范围。</p>
      </template>
      <el-button size="small" link type="primary" :disabled="loading" @click="load">{{ error ? '重试' : '刷新需求' }}</el-button>
    </div>
  </el-popover>
</template>
<script setup>
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { apiError, majorVersionApi } from '../api'
const props = defineProps({ node: { type: Object, default: null }, anchor: { default: null }, visible: Boolean })
defineEmits(['keep-open', 'leave'])
const loading = ref(false), error = ref(''), data = ref(null), tab = ref('products'), page = ref(1)
const items = computed(() => data.value?.[tab.value] || [])
const pageItems = computed(() => items.value.slice((page.value - 1) * 8, page.value * 8))
let generation = 0
async function load() {
  if (!props.visible || !props.node) return
  const token = ++generation
  loading.value = true; error.value = ''; data.value = null
  try {
    const response = await majorVersionApi.requirements(props.node.versionId, props.node.tier)
    if (token === generation) data.value = response.data
  } catch (e) {
    if (token === generation) error.value = apiError(e, '加载合入需求失败')
  } finally { if (token === generation) loading.value = false }
}
watch(() => [props.visible, props.node?.id], () => {
  generation++; data.value = null; error.value = ''; tab.value = 'products'; page.value = 1
  if (props.visible) load()
}, { immediate: true })
onBeforeUnmount(() => { generation++ })
</script>
<style scoped>
.scope-note { color: #909399; font-size: 12px; margin: 8px 0; }
.el-pagination { margin: 8px 0; justify-content: flex-end; }
</style>
