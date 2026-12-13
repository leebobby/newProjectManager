<template>
<div v-loading="loading">
  <div class="toolbar">
  <el-button @click="load">刷新统计</el-button>
  </div>
  <el-alert v-if="loadError" :title="loadError" type="error" :closable="false" show-icon />
  <el-alert v-if="unconfirmed.length" :title="`当前筛选范围有 ${unconfirmed.length} 台机台的发货状态待确认，暂未计入饼图。`" type="warning" show-icon :closable="false" style="margin-bottom:16px" />

      <el-card shadow="never" style="margin-bottom:16px">
       <div class="toolbar" style="margin-bottom:10px">
  <span>项目</span>
  <el-select v-model="filters.project" aria-label="筛选项目" placeholder="全部项目" style="width:155px" @change="filterChanged">
  <el-option label="全部项目" value="">
  </el-option>
  <el-option v-for="p in projects" :key="p" :label="p" :value="p">
  </el-option>
  </el-select>
  <span>客户</span>
  <el-select v-model="filters.customer" aria-label="筛选客户" placeholder="全部客户" style="width:150px" @change="filterChanged">
  <el-option label="全部客户" value="">
  </el-option>
  <el-option v-for="c in customers" :key="c" :label="c" :value="c">
  </el-option>
  </el-select>
  <span>型号</span>
  <el-select v-model="filters.model" aria-label="筛选型号" placeholder="全部型号" style="width:155px" @change="filterChanged">
  <el-option label="全部型号" value="">
  </el-option>
  <el-option v-for="p in models" :key="p" :label="p" :value="p">
  </el-option>
  </el-select>
  <el-button @click="clearFilters">清空筛选</el-button>
  </div>
       <div class="small-note">统计口径：仅统计标记为「已发货」的机台，按当前实际版本所属的大版本汇总；计划版本不计入，无法关联的大版本单独列出。</div>
      </el-card>
      <div class="stats">
  <div class="stat">
  <div class="stat-label">统计范围内已发货机台</div>
  <div class="stat-value">{{shippedMachines.length}}<small>台</small>
  </div>
  </div>
  <div class="stat">
  <div class="stat-label">已关联大版本</div>
  <div class="stat-value">{{shippedMachines.filter(m=>m.major_version_no).length}}<small>台</small>
  </div>
  </div>
  <div class="stat">
  <div class="stat-label">未关联大版本</div>
  <div class="stat-value">{{shippedMachines.filter(m=>!m.major_version_no).length}}<small>台</small>
  </div>
  </div>
  <div class="stat">
  <div class="stat-label">已使用的大版本种类（按项目区分）</div>
  <div class="stat-value">{{groups.filter(g=>g.version).length}}<small>类</small>
  </div>
  </div>
  </div>
      <el-card shadow="never">
       <div class="chart-grid">
  <div>
  <div class="chart-title">已发货机台大版本分布</div>
  <div class="small-note">{{filters.project||'全部项目'}} · {{filters.customer||'全部客户'}}　点击扇区查看机台</div>
  <div ref="pieEl" class="chart" aria-label="已发货机台大版本分布饼图">
  </div>
  </div>
        <div>
  <div class="chart-title" style="margin-bottom:16px">大版本统计明细</div>
  <el-table :data="groups" border stripe @row-click="selectGroup" :row-class-name="({row})=>row.key===selectedKey?'selected-version':''" style="cursor:pointer">
  <el-table-column label="所属大版本" min-width="165">
  <template #default="{row}">
  <span class="color-dot" :style="{background:row.color}">
  </span>{{row.label}}</template>
  </el-table-column>
  <el-table-column prop="count" label="机台数" width="80" align="center">
  </el-table-column>
  <el-table-column label="占比" width="80" align="center">
  <template #default="{row}">{{percent(row.count)}}%</template>
  </el-table-column>
  <el-table-column label="操作" width="86">
  <template #default="{row}">
  <el-button link type="primary" @click.stop="selectGroup(row)">查看机台</el-button>
  </template>
  </el-table-column>
  </el-table>
  <div class="small-note" style="margin-top:12px">占比以筛选范围内全部已发货机台为分母，包含未关联大版本的机台。同名大版本按项目分别计算。</div>
  </div>
       </div>
      </el-card>
      <el-card shadow="never" class="distribution-detail">
  <div class="selection-bar">
  <strong>{{selectedKey?(groups.find(g=>g.key===selectedKey)?.label||'所选大版本')+' · 机台清单':'全部已发货机台清单'}}</strong>
  <el-tag size="small" effect="plain">{{detailMachines.length}} 台</el-tag>
  <el-button v-if="selectedKey" link type="primary" @click="selectedKey=''">显示全部版本</el-button>
  </div>
  <el-table :data="detailMachines" border stripe>
  <el-table-column prop="customer" label="客户" width="110">
  </el-table-column>
  <el-table-column prop="machine" label="机台编号" width="135">
  </el-table-column>
  <el-table-column prop="project" label="项目" width="120">
  </el-table-column>
  <el-table-column prop="model" label="型号" width="115">
  </el-table-column>
  <el-table-column prop="major_version_no" label="所属大版本" width="145"><template #default="{row}">{{row.major_version_no || '未关联大版本'}}</template></el-table-column>
  <el-table-column label="当前版本" width="145">
  <template #default="{row}">
  <el-button link type="primary" @click="openMachine(row)">{{row.current||'未填写 · 查看详情'}}</el-button>
  </template>
  </el-table-column>
  <el-table-column label="最近实际升级" width="145">
  <template #default="{row}">{{latestDate(row)||'未记录'}}</template>
  </el-table-column>
  <el-table-column label="下次计划" min-width="200">
  <template #default="{row}">
  <template v-if="nextPlan(row)">{{nextPlan(row).to}} · {{nextPlan(row).date||'日期待定'}} <span v-if="isOverdue(nextPlan(row))" class="red">已逾期</span>
  </template>
  <span v-else class="muted">暂无计划</span>
  </template>
  </el-table-column>
  </el-table>
  </el-card>
     
<el-card v-if="unconfirmed.length" shadow="never" class="distribution-detail">
 <div class="selection-bar">
  <strong>发货状态待确认</strong>
  <span class="small-note">发货状态由管理员确认，可在总览逐台修改或在此批量标记</span>
  <template v-if="isAdmin">
  <el-button size="small" type="primary" :disabled="!pendingSelection.length" :loading="saving" @click="markShipping(true)">标记为已发货</el-button>
  <el-button size="small" :disabled="!pendingSelection.length" :loading="saving" @click="markShipping(false)">标记为未发货</el-button>
  </template>
  </div>
 <el-table :data="unconfirmed" border stripe row-key="id" @selection-change="pendingSelection=$event">
  <el-table-column v-if="isAdmin" type="selection" width="48" />
  <el-table-column prop="customer" label="客户" />
  <el-table-column prop="machine" label="机台编号" />
  <el-table-column prop="model" label="型号" />
  <el-table-column label="当前版本">
  <template #default="{row}">
  <el-button link type="primary" @click="openMachine(row)">{{row.current || '未填写 · 查看详情'}}</el-button>
  </template>
  </el-table-column>
  </el-table>
</el-card>
</div>
  </template>
<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import { ElMessage, ElMessageBox } from 'element-plus'
import { apiError, machineVersionApi } from '../api'
import { auth } from '../store/auth'

const emit = defineEmits(['open', 'changed'])
const isAdmin = auth.isAdmin
const machines = ref([]), loading = ref(false), saving = ref(false), loadError = ref('')
const filters = ref({project:'', customer:'', model:''}), selectedKey = ref(''), pieEl = ref(null), pendingSelection = ref([])
let chart = null, observer = null, loadSequence = 0
const palette = ['#409eff','#67c23a','#e6a23c','#7d78c7','#55a5a1','#e99572']
const projects = computed(() => [...new Set(machines.value.map(m => m.project))].sort())
const customers = computed(() => [...new Set(machines.value.map(m => m.customer))].sort())
const models = computed(() => [...new Set(machines.value.map(m => m.model).filter(Boolean))].sort())
const filtered = computed(() => machines.value.filter(m => (!filters.value.project || m.project === filters.value.project) &&
  (!filters.value.customer || m.customer === filters.value.customer) && (!filters.value.model || m.model === filters.value.model)))
const shippedMachines = computed(() => filtered.value.filter(m => m.is_shipped === true))
const unconfirmed = computed(() => filtered.value.filter(m => m.is_shipped == null))
const groups = computed(() => {
  const grouped = new Map()
  for (const m of shippedMachines.value) {
    if (!grouped.has(m.group_key)) grouped.set(m.group_key,{key:m.group_key,version:m.major_version_no,project:m.project,label:`${m.project} / ${m.major_version_no || '未关联大版本'}`,count:0})
    grouped.get(m.group_key).count++
  }
  return [...grouped.values()].sort((a,b) => a.project.localeCompare(b.project) || a.version.localeCompare(b.version,undefined,{numeric:true})).map((g,i)=>({...g,color:g.version?palette[i%palette.length]:'#909399'}))
})
const detailMachines = computed(() => shippedMachines.value.filter(m => !selectedKey.value || m.group_key === selectedKey.value))
const percent = count => shippedMachines.value.length ? (count*100/shippedMachines.value.length).toFixed(1) : '0.0'
function latestDate(m) { return m.latest_upgrade_date }
function nextPlan(m) { return m.next_plan ? {...m.next_plan,to:m.next_plan.target_version,date:m.next_plan.planned_date} : null }
function isOverdue(p) { return !!p?.overdue }
function openMachine(m) { emit('open',m.id) }
async function load() {
  const sequence=++loadSequence; loading.value=true; loadError.value=''
  try {
    const {data}=await machineVersionApi.distribution()
    if (sequence!==loadSequence) return
    machines.value=data.machines.map(m=>({...m,machine:m.machine_id,customer:m.battlefield,project:m.project_name,current:m.field_version||''}))
    pendingSelection.value=[]
    if (!groups.value.some(g=>g.key===selectedKey.value)) selectedKey.value=''
    await nextTick(); renderChart()
  } catch(e) { if(sequence===loadSequence) loadError.value=apiError(e,'加载版本分布失败') }
  finally { if(sequence===loadSequence) loading.value=false }
}
function renderChart() {
  if(!pieEl.value) return
  if(!chart) {
    chart=echarts.init(pieEl.value)
    chart.on('click',p=>{const g=groups.value.find(g=>g.key===p.data?.key);if(g)selectGroup(g)})
  }
  chart.setOption({animation:false,tooltip:{trigger:'item',renderMode:'richText',formatter:p=>`${p.name}\n${p.value} 台 · ${percent(p.value)}%`},series:[{
    type:'pie',radius:'68%',center:['50%','52%'],selectedMode:'single',selectedOffset:8,
    label:{fontSize:11,lineHeight:17,formatter:p=>`${p.name}\n${p.value} 台 · ${percent(p.value)}%`},
    itemStyle:{borderColor:'#fff',borderWidth:2},data:groups.value.map(g=>({name:g.label,value:g.count,key:g.key,selected:g.key===selectedKey.value,itemStyle:{color:g.color}}))
  }],graphic:groups.value.length?[]:[{type:'text',left:'center',top:'middle',style:{text:'此筛选范围暂无已发货机台',fill:'#909399',fontSize:13}}]},true)
  chart.resize()
}
function selectGroup(g) { selectedKey.value=selectedKey.value===g.key?'':g.key;nextTick(renderChart) }
function filterChanged() { selectedKey.value='';nextTick(renderChart) }
function clearFilters() { filters.value={project:'',customer:'',model:''};filterChanged() }
async function markShipping(status) {
  const items=pendingSelection.value.map(m=>({id:m.id,version:m.version}))
  if(!items.length||saving.value)return
  try { await ElMessageBox.confirm(`将所选 ${items.length} 台机台标记为「${status ? '已发货' : '未发货'}」？`,'确认发货状态',{type:'info'}) } catch{return}
  saving.value=true
  try { await machineVersionApi.shipping({items,is_shipped:status});await load();emit('changed');ElMessage.success('已更新发货状态') }
  catch(e){ElMessage.error(apiError(e,'更新发货状态失败'));if(e.response?.status===409)await load()}
  finally{saving.value=false}
}
watch(groups,()=>nextTick(renderChart))
onMounted(()=>{observer=new ResizeObserver(()=>chart?.resize());observer.observe(pieEl.value);load()})
onBeforeUnmount(()=>{loadSequence++;observer?.disconnect();chart?.dispose()})
defineExpose({load})

</script>
<style scoped>

.toolbar,.selection-bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px}.small-note{font-size:12px;color:#6b7280;line-height:1.8}.muted{font-size:12px;color:#909399}.red{color:#f56c6c}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-bottom:18px}.stat{border:1px solid #e4e7ed;padding:18px 22px;border-radius:4px;background:white}.stat-label{font-size:13px;color:#606266}.stat-value{font-size:28px;font-weight:600;margin-top:8px}.stat-value small{font-size:13px;font-weight:400;color:#909399;margin-left:6px}.chart-grid{display:grid;grid-template-columns:minmax(300px,1fr) minmax(370px,.92fr);gap:20px}.chart-title{font-weight:600;font-size:15px}.chart{height:360px;width:100%}.distribution-detail{margin-top:18px}.color-dot{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:8px}.selection-bar{margin-bottom:12px}:deep(.selected-version td){background:#ecf5ff!important}
@media(max-width:1150px){.chart-grid{grid-template-columns:minmax(0,1fr)}}@media(max-width:760px){.stats{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.stat{padding:12px}}

</style>
