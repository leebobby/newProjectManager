<template>
  <el-dialog :model-value="modelValue" title="复制 WBS" width="600px" :close-on-click-modal="false"
             @update:model-value="value => $emit('update:modelValue', value)">
    <div v-loading="loading">
      <p class="copy-source">来源：{{ source?.name }}</p>
      <el-form label-width="108px" @submit.prevent="save">
        <el-form-item label="新 WBS 名称" required>
          <el-input v-model="form.name" maxlength="200" show-word-limit placeholder="请输入副本名称" aria-label="新 WBS 名称" />
        </el-form-item>
        <el-form-item label="归属类型">
          <el-radio-group v-model="form.kind" @change="targetId = null">
            <el-radio-button value="special">专项</el-radio-button>
            <el-radio-button value="machine">机台调试</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item :label="form.kind === 'machine' ? '目标机台' : '目标专项'" required>
          <el-select v-model="targetId" filterable placeholder="选择副本的归属对象" style="width:100%" aria-label="副本归属对象">
            <el-option v-for="item in refOptions" :key="item.id" :label="item.label" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="复制选项">
          <div class="copy-options">
            <el-checkbox v-model="form.clear_progress">清空任务进展</el-checkbox>
            <p>完成度归零，任务状态设为“未开始”，清空任务详情中的“当前进展”。</p>
            <el-checkbox v-model="form.clear_issues_risks">清空问题和风险</el-checkbox>
            <p>清空副本中已登记的问题和风险；取消勾选则完整保留这些条目。</p>
          </div>
        </el-form-item>
      </el-form>
      <el-alert type="info" :closable="false" show-icon
                title="复制后独立跟踪进展，原 WBS 保持不变。"
                description="保留任务层级、交付物、完成标准、责任人、人天、计划日期和前置任务关系。" />
    </div>
    <template #footer>
      <el-button :disabled="saving" @click="$emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="loading" @click="save">创建副本</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { apiError, customerStatusApi, specialApi, wbsApi } from '../api'
import { reloadWbs } from '../store/wbs'

const props = defineProps({ modelValue: Boolean, source: { type: Object, default: null } })
const emit = defineEmits(['update:modelValue'])
const router = useRouter()
const loading = ref(false), saving = ref(false), targetId = ref(null)
const specials = ref([]), machines = ref([])
const form = reactive({ name: '', kind: 'special', clear_progress: true, clear_issues_risks: true })
const refOptions = computed(() => form.kind === 'special'
  ? specials.value.map(s => ({ id: s.id, label: s.name }))
  : machines.value.map(m => ({ id: m.id, label: `${m.customer_name || m.battlefield || ''} ${m.machine_id || ''}`.trim() })))
watch(() => props.modelValue, async open => {
  if (!open || !props.source) return
  form.name = props.source.name.slice(0, 195) + '（副本）'
  form.kind = props.source.kind
  form.clear_progress = true
  form.clear_issues_risks = true
  targetId.value = props.source.kind === 'machine' ? props.source.machine_status_id : props.source.special_id
  loading.value = true
  try {
    const [s, m] = await Promise.all([specialApi.list(true), customerStatusApi.list()])
    specials.value = s.data
    machines.value = m.data
  } catch (error) {
    ElMessage.error(apiError(error, '加载归属选项失败'))
  } finally { loading.value = false }
})
async function save() {
  if (saving.value || loading.value || !props.source) return
  if (!form.name.trim()) { ElMessage.warning('请填写新的 WBS 名称'); return }
  if (!targetId.value) { ElMessage.warning('请选择副本的归属对象'); return }
  saving.value = true
  let copied
  try {
    copied = (await wbsApi.copyPlan(props.source.id, { ...form, name: form.name.trim(),
      special_id: form.kind === 'special' ? targetId.value : null,
      machine_status_id: form.kind === 'machine' ? targetId.value : null })).data
    emit('update:modelValue', false)
    ElMessage.success('WBS 已复制')
  } catch (error) {
    ElMessage.error(apiError(error, '复制 WBS 失败'))
  } finally { saving.value = false }
  if (copied) {
    try { await reloadWbs() }
    catch { ElMessage.warning('副本已创建，菜单刷新失败，请刷新页面') }
    await router.push(`/wbs/${copied.id}`)
  }
}
</script>

<style scoped>
.copy-source { margin-top: 0; color: #606266; }
.copy-options { line-height: 1.6; }
.copy-options p { margin: 0 0 8px; font-size: 12px; color: #909399; }
</style>
