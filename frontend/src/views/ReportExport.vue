<template>
  <div class="report-export" v-loading="loading">
    <div class="page-head">
      <div><h2>汇报 PPT</h2><p>选择业务范围，沿用网页列顺序，导出可编辑的表格、图表和完整版本图。</p></div>
      <el-button :icon="Refresh" @click="loadOptions">刷新选项</el-button>
    </div>
    <el-card shadow="never">
      <el-form label-position="top">
        <el-row :gutter="20">
          <el-col :xs="24" :md="16"><el-form-item label="汇报标题"><el-input v-model="form.title" maxlength="60" /></el-form-item></el-col>
          <el-col :xs="24" :md="8"><el-form-item label="汇报人"><el-input v-model="form.presenter" maxlength="40" /></el-form-item></el-col>
        </el-row>
        <el-form-item label="导出章节">
          <el-checkbox-group v-model="form.sections">
            <el-checkbox v-for="section in sections" :key="section.key" :value="section.key">{{ section.title }}</el-checkbox>
          </el-checkbox-group>
        </el-form-item>
        <el-row :gutter="20">
          <el-col v-if="has('versions')" :xs="24" :md="12">
            <el-form-item label="版本所属项目（留空为全部项目）">
              <el-select v-model="form.version_project_ids" multiple filterable clearable placeholder="全部版本项目" aria-label="版本所属项目">
                <el-option v-for="item in options.version_projects" :key="item.id" :value="item.id" :label="item.name" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col v-if="has('customers')" :xs="24" :md="12">
            <el-form-item label="客户范围（留空为全部机台，含未关联客户的机台）">
              <el-select v-model="form.customer_ids" multiple filterable clearable placeholder="全部客户" aria-label="客户范围">
                <el-option v-for="item in options.customers" :key="item.id" :value="item.id" :label="item.name" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col v-if="has('specials')" :xs="24" :md="12">
            <el-form-item label="专项范围（留空为全部启用专项）">
              <el-select v-model="form.special_ids" multiple filterable clearable placeholder="全部专项" aria-label="专项范围">
                <el-option v-for="item in options.specials.filter(s => form.include_inactive || s.active)" :key="item.id" :value="item.id" :label="item.name" />
              </el-select>
            </el-form-item>
          </el-col>
          <template v-if="has('issues')">
            <el-col :xs="24" :md="12"><el-form-item label="问题单采集项目（必选）">
              <el-select v-model="form.issue_projects" multiple filterable placeholder="选择采集项目" aria-label="问题单采集项目">
                <el-option v-for="item in options.issue_projects" :key="item" :value="item" :label="item" />
              </el-select>
            </el-form-item></el-col>
            <el-col :xs="24" :md="12"><el-form-item label="问题单快照截止日（留空取各项目最新快照）">
              <el-date-picker v-model="form.issue_date" type="date" value-format="YYYY-MM-DD" placeholder="最新快照" />
            </el-form-item></el-col>
          </template>
        </el-row>
        <div class="toggles">
          <el-checkbox v-model="form.include_closed">包含已闭环的客户问题</el-checkbox>
          <el-checkbox v-model="form.include_inactive">包含停用专项</el-checkbox>
        </div>
        <p class="scope-note"><span v-if="has('domains')">领域进展默认使用领域管理的进行中迭代口径。</span>问题单快照日期仅作用于问题单章节，其余章节读取当前保存的数据。</p>
        <div class="actions">
          <el-button :icon="View" :loading="previewing" :disabled="exporting" @click="preview">预览导出内容</el-button>
          <el-button type="primary" :icon="Download" :loading="exporting" :disabled="previewing" @click="exportPpt">导出汇报 PPT</el-button>
        </div>
      </el-form>
    </el-card>
    <el-alert v-if="changed" class="preview-note" type="info" :closable="false" title="选择已变更，请重新预览。导出使用点击时系统保存的数据。" />
    <p v-if="captureStatus" role="status">{{ captureStatus }}</p>
    <el-card v-if="reportPages.length" shadow="never" class="preview-card">
      <template #header>原始内容预览（导出为可编辑 PPT 对象）</template>
      <div v-for="(page, index) in reportPages" :key="index" class="preview-table">
        <h3>{{ index + 1 }}. {{ page.title }}</h3>
        <NativeReportPreview :page="page" />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Download, Refresh, View } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { apiError, reportApi } from '../api'
import NativeReportPreview from '../components/NativeReportPreview.vue'
import { appName } from '../store/projectConfig'
import { auth } from '../store/auth'
import { captureRoute, downloadPagePpt } from '../utils/pagePptExport'

const sections = [
  { key: 'versions', title: '版本计划' }, { key: 'issues', title: '问题单状态与趋势' },
  { key: 'customers', title: '客户面版本与关键问题' }, { key: 'specials', title: '专项进展与风险' },
  { key: 'risks', title: '领域风险' }, { key: 'domains', title: '领域进展' },
]
const reportPages = ref([]), captureStatus = ref('')
const options = reactive({ version_projects: [], customers: [], specials: [], issue_projects: [] })
const form = reactive({ title: `${appName.value}进展汇报`.slice(0, 60), presenter: auth.state.user?.full_name || '',
  sections: sections.map(s => s.key), version_project_ids: [], customer_ids: [], special_ids: [],
  issue_projects: [], issue_date: null, include_closed: false, include_inactive: false })
const loading = ref(false), previewing = ref(false), exporting = ref(false)
const previewOptions = ref('')
const changed = computed(() => previewOptions.value && previewOptions.value !== JSON.stringify(form))
const has = key => form.sections.includes(key)

async function errorMessage(error, fallback) {
  if (error.response?.data instanceof Blob) {
    try { error.response.data = JSON.parse(await error.response.data.text()) } catch { /* 普通文本错误继续走统一提示。 */ }
  }
  ElMessage.error(apiError(error, fallback))
}
function valid() {
  if (!form.title.trim()) { ElMessage.warning('请填写汇报标题'); return false }
  if (!form.sections.length) { ElMessage.warning('请至少选择一个章节'); return false }
  if (has('issues') && !form.issue_projects.length) { ElMessage.warning('请选择问题单采集项目'); return false }
  return true
}
async function loadOptions() {
  loading.value = true
  try { Object.assign(options, (await reportApi.options()).data) }
  catch (error) { await errorMessage(error, '加载汇报选项失败') }
  finally { loading.value = false }
}
async function collectWebPages(payload) {
  const pages = []
  try {
    const order = [...payload.sections.filter(k => k !== 'domains'), ...payload.sections.filter(k => k === 'domains')]
    for (const key of order) {
      captureStatus.value = '正在读取原始内容：' + sections.find(s => s.key === key).title
      if (key === 'versions') {
        const projects = payload.version_project_ids.length ? payload.version_project_ids : options.version_projects.map(p => p.id)
        for (const project_id of projects) {
          pages.push(...await captureRoute('/versions', { ...payload, project_id }))
        }
      } else if (key === 'issues') {
        for (const project of payload.issue_projects) {
          pages.push(...await captureRoute('/issues?ppt_project=' + encodeURIComponent(project), payload))
        }
      } else {
        const route = { customers: '/customer-status', specials: '/specials/overview', risks: '/domains', domains: '/domains' }[key]
        pages.push(...await captureRoute(route, key === 'risks' ? { ...payload, mode: 'risks' } : payload))
      }
    }
    if (!pages.length) throw new Error('当前范围没有可导出的网页图表')
    if (payload.presenter?.trim()) pages[0].notes = `汇报人：${payload.presenter.trim()}\n${pages[0].notes || ''}`
    return pages
  } finally { captureStatus.value = '' }
}
async function preview() {
  if (!valid()) return
  previewing.value = true
  reportPages.value = []
  const payload = JSON.parse(JSON.stringify(form))
  try {
    reportPages.value = await collectWebPages(payload)
    previewOptions.value = JSON.stringify(payload)
  } catch (error) { await errorMessage(error, '预览汇报失败') }
  finally { previewing.value = false }
}
async function exportPpt() {
  if (!valid()) return
  exporting.value = true
  try {
    const payload = JSON.parse(JSON.stringify(form))
    const pages = await collectWebPages(payload)
    reportPages.value = pages
    await downloadPagePpt(pages, payload.title)
    ElMessage.success('汇报 PPT 已导出')
  } catch (error) { await errorMessage(error, '导出汇报失败') }
  finally { exporting.value = false }
}
onMounted(loadOptions)
</script>

<style scoped>
.page-head { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-bottom: 16px; }
.page-head h2 { margin: 0 0 8px; font-size: 20px; }
.page-head p, .scope-note, .stamp { color: #909399; font-size: 12px; }
.page-head p { margin: 0; }
.el-select { width: 100%; }
.toggles { display: flex; flex-wrap: wrap; gap: 8px 24px; }
.scope-note { line-height: 1.8; }
.actions { margin-top: 16px; display: flex; flex-wrap: wrap; gap: 8px; }
.preview-card, .preview-note { margin-top: 16px; }
.stamp { margin-left: 14px; font-weight: normal; }
.preview-table { margin: 20px 0; }
.preview-table h3 { font-size: 15px; }
</style>
