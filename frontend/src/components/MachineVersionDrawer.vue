<template>
 <el-drawer v-model="visible" class="machine-version-drawer" :size="drawerFull?'100%':'min(1120px, 95vw)'" :with-header="true">
  <template #header>
  <div class="drawer-heading">
  <strong>{{selectedMachine?.machine}} · 机台版本详情</strong>
  <span class="muted">{{selectedMachine?.customer}}</span>
  <el-button link type="primary" @click="drawerFull=!drawerFull">{{drawerFull?'恢复窗口':'全屏查看'}}</el-button>
  </div>
  </template>
  <div v-loading="loading">
  <el-alert v-if="loadError" :title="loadError" type="error" :closable="false" show-icon />
  <template v-if="selectedMachine">
   <el-descriptions :column="screenWidth<760?1:3" border class="profile">
    <el-descriptions-item label="客户">{{selectedMachine.customer}}</el-descriptions-item>
  <el-descriptions-item label="机台型号">{{selectedMachine.model}}</el-descriptions-item>
  <el-descriptions-item label="所在项目">{{selectedMachine.project}}</el-descriptions-item>
    <el-descriptions-item label="当前实际版本">
  <strong style="color:#409eff">{{selectedMachine.current||'未填写'}}</strong>
  </el-descriptions-item>
  <el-descriptions-item label="当前阶段">{{selectedMachine.stage}}</el-descriptions-item>
  <el-descriptions-item label="在网情况">
  <el-select v-if="isAdmin" :model-value="selectedMachine.lifecycle" @change="saveNetwork" aria-label="机台在网情况" size="small" style="width:110px" :disabled="saving">
  <el-option v-for="s in ['待确认','在网','厂内','已退网']" :key="s" :label="s" :value="s" />
  </el-select>
  <span v-else>{{selectedMachine.lifecycle}}</span>
  </el-descriptions-item>
    <el-descriptions-item label="是否已发货"><el-select v-if="isAdmin" :model-value="selectedMachine.is_shipped" @change="saveShipping" aria-label="机台发货状态" placeholder="待确认" size="small" style="width:110px" :disabled="saving"><el-option label="已发货" :value="true" /><el-option label="未发货" :value="false" /></el-select><span v-else>{{selectedMachine.is_shipped === true ? '已发货' : selectedMachine.is_shipped === false ? '未发货' : '待确认'}}</span></el-descriptions-item>
  <el-descriptions-item label="最近实际升级">{{latestDate(selectedMachine)||'未记录'}}</el-descriptions-item>
  <el-descriptions-item label="下一计划版本">{{nextPlan(selectedMachine)?.to||'暂无计划'}}</el-descriptions-item>
  <el-descriptions-item label="计划升级日期">
  <span :class="{red:isOverdue(nextPlan(selectedMachine))}">{{nextPlan(selectedMachine)?.date||'—'}}</span>
  </el-descriptions-item>
   </el-descriptions>
   <div class="progress-box">
  <span class="muted">当前进展　</span>{{selectedMachine.progress}}<div style="margin-top:5px">
  <span class="muted">现场关键事务　</span>{{selectedMachine.task}}　<span class="muted">责任人：{{selectedMachine.owner}}</span>
  </div>
  </div>
   <div class="section-title">
  <span>版本升级路径</span>
  <span class="muted">实线：已安装　蓝色：当前　虚线：后续计划</span>
  </div>
   <div class="path-scroll">
  <div class="path">
  <template v-for="(node,index) in pathNodes(selectedMachine)" :key="index">
  <span v-if="index" class="arrow">→</span>
  <div :class="['node',node.type]">
  <strong>{{node.version||'未填写版本'}}</strong>
  <span>{{node.state}}</span>
  <small>{{node.date||'日期未记录'}}</small>
  </div>
  </template>
  </div>
  </div>
   <el-tabs v-model="detailTab" class="drawer-tab">
    <el-tab-pane :label="`版本履历（${selectedMachine.history.length}）`" name="history">
  <div class="small-note" style="margin-bottom:12px">实际升级与验证分别记录；升级失败不改变当前版本，回退保留为新的履历。</div>
  <el-table :data="selectedMachine.history" border stripe>
  <el-table-column label="实际升级日期" width="135">
  <template #default="{row}">{{row.date || '未记录'}}</template>
  </el-table-column>
  <el-table-column prop="from" label="原版本" width="120">
  </el-table-column>
  <el-table-column prop="to" label="目标版本" width="120">
  </el-table-column>
  <el-table-column label="执行结果" width="110">
  <template #default="{row}">
  <el-tag size="small" :type="row.result==='成功'?'success':row.kind==='correction'?'info':'danger'">{{row.result}}</el-tag>
  </template>
  </el-table-column>
  <el-table-column prop="verification" label="现场验证" width="110">
  </el-table-column>
  <el-table-column prop="owner" label="责任人" width="100">
  </el-table-column>
  <el-table-column prop="note" label="升级内容 / 说明" min-width="180">
  </el-table-column>
  </el-table>
  <el-empty v-if="!selectedMachine.history.length" description="暂无历史升级记录，原有当前版本保持不变" :image-size="60">
  </el-empty>
  </el-tab-pane>
    <el-tab-pane :label="`升级计划（${selectedMachine.plans.length}）`" name="plans">
  <div v-if="isAdmin" class="drawer-actions">
  <el-button type="primary" @click="openPlan()">＋ 新增升级计划</el-button>
  </div>
  <el-table :data="selectedMachine.plans" border stripe>
  <el-table-column prop="to" label="目标版本" width="115">
  </el-table-column>
  <el-table-column label="计划升级日期" width="145">
  <template #default="{row}">{{row.date}}<div v-if="isOverdue(row)" class="red" style="font-size:12px">已逾期</div>
  </template>
  </el-table-column>
  <el-table-column label="状态" width="110">
  <template #default="{row}">
  <el-tag size="small" :type="statusType(row.status)">{{row.status}}</el-tag>
  </template>
  </el-table-column>
  <el-table-column prop="owner" label="责任人" width="90">
  </el-table-column>
  <el-table-column label="升级目的 / 关联问题" min-width="170">
  <template #default="{row}">{{row.note}}<div v-if="row.issueIds.length" class="muted">关联 {{row.issueIds.length}} 个问题</div>
  <el-popover v-if="row.revisions?.length" trigger="click" width="260">
  <template #reference>
  <el-button link type="primary" size="small">查看调期记录</el-button>
  </template>
  <div v-for="(rev,index) in row.revisions" :key="index" class="small-note">{{rev}}</div>
  </el-popover>
  </template>
  </el-table-column>
  <el-table-column label="操作" width="160" fixed="right">
  <template #default="{row}">
  <template v-if="isAdmin && ['待升级','升级中'].includes(row.status)">
  <el-button link type="primary" @click="openPlan(row)">调整计划</el-button>
  <el-button link type="primary" @click="openResult(row)">登记升级结果</el-button>
  <el-button link type="danger" @click="cancelPlan(row)">取消计划</el-button>
  </template>
  <el-button v-else-if="isAdmin && row.status==='待验证'" link type="primary" @click="verifyPlan(row)">确认验证通过</el-button>
  <span v-else class="muted">已留存记录</span>
  </template>
  </el-table-column>
  </el-table>
  </el-tab-pane>
    <el-tab-pane :label="`关键问题（${selectedMachine.issues.filter(i=>i.status!=='已闭环').length}）`" name="issues">
  <el-table :data="selectedMachine.issues" border stripe>
  <el-table-column prop="title" label="问题描述" min-width="200">
  </el-table-column>
  <el-table-column prop="version" label="合入版本" width="130">
  </el-table-column>
  <el-table-column prop="owner" label="责任人" width="110">
  </el-table-column>
  <el-table-column prop="status" label="现场状态" width="135">
  </el-table-column>
  <el-table-column prop="progress" label="当前进展" min-width="220">
  </el-table-column>
  </el-table>
  <div class="small-note" style="margin-top:12px">合入、现场升级和问题验证分别跟踪。登记升级成功后，问题不会自动闭环。</div>
  </el-tab-pane>
   </el-tabs>
  </template>
  </div>
  <template #footer>
  <div class="drawer-footer">
  <span class="muted">现场升级日期与版本发布日期分别维护</span>
  <div>
  <el-button @click="visible=false">关闭</el-button>
  <el-button v-if="isAdmin && selectedMachine" type="primary" @click="openPlan()">新增升级计划</el-button>
  </div>
  </div>
  </template>
 </el-drawer>
 <el-dialog v-model="planDialog" :title="planForm.id?'调整升级计划':'新增升级计划'" class="dialog-wide" width="min(620px, 94vw)" :close-on-click-modal="false" append-to-body>
  <el-form label-position="top">
  <div class="form-grid">
  <el-form-item label="目标版本 *">
  <el-select v-model="planForm.release_version_id" aria-label="目标版本" placeholder="请选择版本" filterable style="width:100%">
  <el-option v-for="v in versionOptions" :key="v.id" :value="v.id" :label="versionLabel(v)">
  </el-option>
  </el-select>
  </el-form-item>
  <el-form-item label="计划现场升级日期 *">
  <el-input v-model="planForm.date" aria-label="计划升级日期" type="date">
  </el-input>
  </el-form-item>
  </div>
  <el-form-item label="责任人 *">
  <el-select v-model="planForm.owner" filterable allow-create default-first-option aria-label="升级责任人" placeholder="选择或输入责任人" style="width:100%">
  <el-option v-for="o in ownerOptions" :key="o" :value="o" :label="o">
  </el-option>
  </el-select>
  </el-form-item>
  <el-form-item label="升级目的">
  <el-input v-model="planForm.note" aria-label="升级目的" type="textarea" :rows="2" placeholder="本次升级要解决的问题或交付内容">
  </el-input>
  </el-form-item>
  <el-form-item label="关联当前机台问题">
  <el-select v-model="planForm.issueIds" multiple style="width:100%" placeholder="可选择多个问题">
  <el-option v-for="i in selectedMachine?.issues||[]" :key="i.id" :value="i.id" :label="i.title">
  </el-option>
  </el-select>
  </el-form-item>
  <div class="form-hint">此处是机台现场升级安排，与版本管理中的发布日期分别维护。新增计划不会改变当前版本。</div>
  </el-form>
  <template #footer>
  <el-button @click="planDialog=false">取消</el-button>
  <el-button type="primary" :loading="saving" @click="savePlan">保存计划</el-button>
  </template>
 </el-dialog>
 <el-dialog v-model="resultDialog" title="登记实际升级结果" class="dialog-wide" width="min(620px, 94vw)" :close-on-click-modal="false" append-to-body>
  <el-alert :closable="false" type="info" style="margin-bottom:18px">{{selectedMachine?.machine}}：{{selectedMachine?.current||'未填写'}} → {{resultPlan?.to}}</el-alert>
  <el-form label-position="top">
  <el-form-item label="实际现场升级日期 *">
  <el-input v-model="resultForm.date" aria-label="实际升级日期" type="date">
  </el-input>
  </el-form-item>
  <el-form-item label="执行结果">
  <el-radio-group v-model="resultForm.result">
  <el-radio value="成功">升级成功，待验证</el-radio>
  <el-radio value="失败">升级失败，保持当前版本</el-radio>
  </el-radio-group>
  </el-form-item>
  <el-form-item label="实际执行说明">
  <el-input v-model="resultForm.note" type="textarea" :rows="3" aria-label="实际执行说明">
  </el-input>
  </el-form-item>
  </el-form>
  <template #footer>
  <el-button @click="resultDialog=false">取消</el-button>
  <el-button type="primary" :loading="saving" @click="saveResult">确认登记</el-button>
  </template>
  </el-dialog>
</template>
<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { apiError, machineVersionApi, majorVersionApi, userApi } from '../api'
import { auth } from '../store/auth'

const props = defineProps({ modelValue: Boolean, machineId: Number })
const emit = defineEmits(['update:modelValue', 'changed'])
const visible = computed({ get: () => props.modelValue, set: v => emit('update:modelValue', v) })
const isAdmin = auth.isAdmin
const loading = ref(false), saving = ref(false), loadError = ref('')
const selectedMachine = ref(null), drawerFull = ref(false), detailTab = ref('history')
const screenWidth = ref(window.innerWidth), versionOptions = ref([]), ownerOptions = ref([])
const planDialog = ref(false), resultDialog = ref(false), planForm = ref({}), resultForm = ref({}), resultPlan = ref(null)
let loadSequence = 0
const resize = () => { screenWidth.value = window.innerWidth }
window.addEventListener('resize', resize)
onBeforeUnmount(() => { loadSequence++; window.removeEventListener('resize', resize) })

function normalize(data) {
  const m = data.machine
  const releases = versionOptions.value.filter(r => r.version_no === m.field_version)
  const current = versionOptions.value.find(r => r.id === m.field_release_version_id) || (releases.length === 1 ? releases[0] : null)
  return { ...m, machine: m.machine_id, customer: m.battlefield, current: m.field_version,
    stage: m.current_stage, project: current?.project_name || '未关联项目', lifecycle: m.network_status,
    online: m.network_status === '在网', progress: m.customer_status,
    task: data.issues.filter(i => i.kind === 'task' && i.status !== 'CLOSED').map(i => i.description).join('；') || '暂无',
    owner: data.plans[0]?.owner || '',
    history: data.history.map(h => ({ ...h, from: h.from_version, to: h.target_version,
      date: h.actual_date || '', result: h.status })),
    plans: data.plans.map(p => ({ ...p, to: p.target_version, date: p.planned_date, issueIds: p.issue_ids,
      revisions: p.changes.map(c => `${c.at} ${c.operator}：${c.old_version} → ${c.new_version}；${c.old_date} → ${c.new_date}；${c.old_owner} → ${c.new_owner}`) })),
    issues: data.issues.filter(i => i.kind === 'issue').map(i => ({ ...i, title: i.description,
      version: i.merge_version || '未关联', owner: i.owner_display || i.owner_name,
      status: i.status === 'CLOSED' ? '已闭环' : i.status, progress: i.progress_note })) }
}
async function load() {
  const sequence = ++loadSequence, id = props.machineId
  if (!id || !visible.value) return
  loading.value = true; loadError.value = ''
  try {
    const [detail, versions] = await Promise.all([machineVersionApi.detail(id), majorVersionApi.allReleaseVersions()])
    if (sequence !== loadSequence || !visible.value || id !== props.machineId) return
    versionOptions.value = versions.data
    selectedMachine.value = normalize(detail.data)
  } catch (e) {
    if (sequence === loadSequence) loadError.value = apiError(e, '加载机台版本详情失败')
  } finally { if (sequence === loadSequence) loading.value = false }
}
watch(() => [props.modelValue, props.machineId], ([open]) => {
  selectedMachine.value = null; planDialog.value = false; resultDialog.value = false
  loadSequence++
  if (open) {
    detailTab.value = 'history'; load()
    userApi.options().then(({ data }) => { ownerOptions.value = [...new Set(data.map(u => u.full_name || u.username))] }).catch(() => {})
  }
}, { immediate: true })
async function mutate(fn, message) {
  if (saving.value) return false
  saving.value = true
  try { await fn(); await load(); emit('changed'); ElMessage.success(message); return true }
  catch (e) { ElMessage.error(apiError(e, '保存失败')); if (e.response?.status === 409) await load(); return false }
  finally { saving.value = false }
}
function latestDate(m) { return m.history.filter(h => h.result === '成功').map(h => h.date).sort().at(-1) || '' }
function nextPlan(m) { return [...m.plans].filter(p => ['待升级', '升级中'].includes(p.status)).sort((a,b) => a.date.localeCompare(b.date) || a.id-b.id)[0] }
function isOverdue(p) { return !!p?.overdue }
function statusType(s) { return s === '已完成' ? 'success' : s === '升级失败' ? 'danger' : s === '待验证' ? 'warning' : 'info' }
function versionLabel(v) { return `${v.project_name || '未关联项目'} / ${v.major_version_no} / ${v.version_no}${v.title ? ' · ' + v.title : ''}` }
function pathNodes(m) {
  const history = [...m.history].filter(h => h.result === '成功' || h.kind === 'correction').sort((a,b) => a.id-b.id)
  const nodes = []
  if (history.length) nodes.push({ version: history[0].from, type: 'history', state: '初始登记版本', date: '' })
  for (const h of history) nodes.push({ version: h.to, type: 'history', state: h.kind === 'correction' ? '登记更正' : '已升级', date: h.date })
  if (!nodes.length || nodes.at(-1).version !== m.current) nodes.push({ version: m.current, type: 'current', state: '当前实际版本', date: '' })
  else Object.assign(nodes.at(-1), { type: 'current', state: '当前实际版本' })
  for (const p of [...m.plans].filter(p => ['待升级','升级中'].includes(p.status)).sort((a,b) => a.date.localeCompare(b.date))) {
    nodes.push({ version: p.to, type: 'plan', state: p.overdue ? '计划 · 已逾期' : '计划升级', date: p.date })
  }
  return nodes
}
function openPlan(p) {
  if (!selectedMachine.value) return
  planForm.value = p ? { ...p, issueIds: [...p.issueIds] } : { release_version_id: null, date: '', owner: auth.state.user?.full_name || auth.state.user?.username || '', note: '', issueIds: [] }
  planDialog.value = true
}
async function savePlan() {
  const f = planForm.value, mid = props.machineId
  if (!f.release_version_id || !f.date || !f.owner?.trim()) return ElMessage.warning('请选择目标版本、计划日期并填写责任人')
  const payload = { release_version_id: f.release_version_id, planned_date: f.date, owner: f.owner.trim(), note: f.note,
    issue_ids: f.issueIds, version: f.version || 0 }
  if (await mutate(() => f.id ? machineVersionApi.updatePlan(mid, f.id, payload) : machineVersionApi.createPlan(mid, payload), '已保存升级计划')) {
    planDialog.value = false; detailTab.value = 'plans'
  }
}
function localDate() { return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai', year:'numeric', month:'2-digit', day:'2-digit' }).format(new Date()) }
function openResult(p) { resultPlan.value = p; resultForm.value = { date: localDate(), result: '成功', note: p.note }; resultDialog.value = true }
async function saveResult() {
  const p = resultPlan.value, f = resultForm.value, m = selectedMachine.value
  if (!f.date) return ElMessage.warning('请填写实际升级日期')
  if (await mutate(() => machineVersionApi.result(m.id, p.id, { version:p.version, machine_version:m.version,
    actual_date:f.date, result:f.result, note:f.note }), f.result === '成功' ? '已同步当前版本与履历；关联问题需单独验证' : '已保留失败记录，当前版本未变')) resultDialog.value = false
}
async function verifyPlan(p) {
  try { await ElMessageBox.confirm('确认现场验证已通过？关联问题仍需分别确认闭环。', '确认现场验证', {type:'info'}) } catch { return }
  await mutate(() => machineVersionApi.verify(props.machineId, p.id, {version:p.version}), '已确认现场验证')
}
async function cancelPlan(p) {
  try { await ElMessageBox.confirm('取消该升级计划？记录将保留。', '取消计划', {type:'warning'}) } catch { return }
  await mutate(() => machineVersionApi.cancel(props.machineId, p.id, {version:p.version}), '计划已取消并保留记录')
}
async function saveShipping(status) {
  const m = selectedMachine.value
  await mutate(() => machineVersionApi.shipping({items:[{id:m.id, version:m.version}], is_shipped:status}), '已更新发货状态')
}
async function saveNetwork(status) {
  const m = selectedMachine.value
  await mutate(() => machineVersionApi.network({items:[{id:m.id, version:m.version}], network_status:status}), '已更新在网情况')
}

</script>
<style scoped>

:deep(.el-drawer__header){padding-bottom:16px;border-bottom:1px solid #ebeef5;margin-bottom:0;color:#1f2329}
.drawer-heading{display:flex;align-items:center;gap:14px;flex-wrap:wrap}.drawer-heading strong{font-size:18px}
.muted{color:#909399;font-size:12px}.small-note{color:#6b7280;font-size:12px;line-height:1.8}.red{color:#f56c6c}
.profile :deep(.el-descriptions__label){width:110px}.progress-box{border:1px solid #e4e7ed;padding:12px 16px;line-height:1.8;margin-top:14px;border-radius:4px}
.section-title{font-weight:600;margin:24px 0 12px;display:flex;justify-content:space-between;gap:15px}.path-scroll{overflow-x:auto;padding:4px 0 12px}.path{display:flex;align-items:center;width:max-content;min-width:100%}.node{box-sizing:border-box;border:1px solid #c0c4cc;border-radius:4px;min-width:155px;padding:12px 16px;text-align:center;background:#fafafa}.node.current{border:2px solid #409eff;background:#ecf5ff}.node.plan{border-style:dashed;background:white}.node strong{display:block;font-size:15px;margin-bottom:5px}.node small{display:block;margin-top:4px;font-size:12px;color:#606266}.arrow{width:36px;text-align:center;color:#909399;font-size:21px}.drawer-actions{display:flex;gap:10px;margin:15px 0}.drawer-footer{display:flex;align-items:center;justify-content:space-between;gap:15px;border-top:1px solid #ebeef5;padding-top:12px}.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:0 18px}.form-hint{font-size:12px;color:#909399;line-height:1.8}
@media(max-width:760px){.form-grid{display:block}.drawer-footer{flex-wrap:wrap}.section-title{flex-wrap:wrap}.profile :deep(.el-descriptions__label){width:90px}}

</style>
