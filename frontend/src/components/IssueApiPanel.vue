<template>
  <div class="api-panel" v-loading="loading">
    <div class="api-bar">
      <el-tag type="primary" effect="plain">项目：{{ project }}</el-tag>
      <el-button
        v-if="isAdmin"
        size="small"
        type="primary"
        :icon="Refresh"
        :loading="collecting"
        @click="collectNow"
      >{{ collecting ? '采集中…' : '立即采集' }}</el-button>
      <el-button
        v-if="snapshots.length"
        size="small"
        :icon="Download"
        :loading="exporting"
        @click="doExport"
      >导出 Excel</el-button>
      <el-button v-if="snapshots.length" size="small" :loading="pptExporting" @click="exportReportPpt">导出 PPT</el-button>
      <span class="muted" style="margin-left: auto">共 {{ snapshots.length }} 个历史快照</span>
    </div>

    <!-- 采集失败时快照会是空的，而「采集日志」正是这时最该看的，所以 tabs 始终渲染 -->
    <el-tabs v-model="topTab" class="snap-tabs" @tab-change="onTopTabChange">
      <!-- Tab 1：某一次统计到的数据 -->
      <el-tab-pane label="统计数据" name="snapshot">
        <el-empty v-if="!loading && !snapshots.length" description="暂无快照数据">
          <span class="muted">
            每天定时自动采集{{ isAdmin ? '（时刻在「配置」中设置），也可点上方「立即采集」手动触发' : '' }}；
            若长期没有数据，请到「采集日志」查看失败原因。
          </span>
        </el-empty>

        <template v-else>
        <div class="snap-bar">
          <span class="muted">统计日期：</span>
          <el-select v-model="selDate" size="small" style="width: 190px" @change="loadDetail">
            <el-option v-for="s in snapshots" :key="s.date" :label="`${s.date}（${s.total} 条）`" :value="s.date" />
          </el-select>
          <span v-if="detail && detail.created_at" class="muted">采集于 {{ detail.created_at }}</span>
        </div>

        <div v-if="detail?.exists && !detailComplete" class="snapshot-summary" style="padding:16px;background:white">
          <el-alert type="warning" :closable="false" show-icon :title="`${project} · ${detail.date}：${detail.detail_warning || '快照明细不完整'}`" />
          <p>采集记录共 {{ detail.total }} 条，当前可读取 {{ detail.count }} 条明细。以下仅显示数据库中保存的小组合计与 DI；各组严重程度分布及原始明细暂不可用。</p>
          <el-table v-if="detail.group_summary?.length" :data="detail.group_summary" border stripe>
            <el-table-column prop="group" label="小组" min-width="180" />
            <el-table-column prop="count" label="未闭环问题单" min-width="140" />
            <el-table-column label="DI" min-width="140">
              <template #default="{ row }">{{ fmtDI(row.di) }}</template>
            </el-table-column>
          </el-table>
          <p v-else>该快照没有可用的小组汇总，仍可查看和导出历史趋势。</p>
          <p>恢复该日期的快照明细文件，或重新采集生成当前快照后，可查看完整统计。历史趋势仍使用数据库保存的采集结果。</p>
        </div>
        <template v-if="detail && detail.exists && detailComplete">
          <div class="stat-row">
            <div class="stat-card" @click="openDrill({}, '全部问题单')">
              <div class="stat-num">{{ detail.count }}</div><div class="stat-label">合计</div>
            </div>
            <!-- 致命单为 0 时不铺这张卡：多数项目没有致命单，占着一格只会稀释其它数字
                 （同 _build_pptx 里那条规矩）。有的时候它是 DI 里最重的一档，必须看得见 -->
            <div v-if="sevCount('致命')" class="stat-card crit" @click="openDrill({ severity: '致命' }, '致命缺陷')">
              <div class="stat-num">{{ sevCount('致命') }}</div><div class="stat-label">致命</div>
            </div>
            <div class="stat-card sev" @click="openDrill({ severity: '严重' }, '严重缺陷')">
              <div class="stat-num">{{ sevCount('严重') }}</div><div class="stat-label">严重</div>
            </div>
            <div class="stat-card nor" @click="openDrill({ severity: '一般' }, '一般缺陷')">
              <div class="stat-num">{{ sevCount('一般') }}</div><div class="stat-label">一般</div>
            </div>
            <div class="stat-card tip" @click="openDrill({ severity: '提示' }, '提示缺陷')">
              <div class="stat-num">{{ sevCount('提示') }}</div><div class="stat-label">提示</div>
            </div>
            <div class="stat-card cus" @click="openDrill({ scope: 'customer' }, '客户面问题')">
              <div class="stat-num">{{ customerRows.length }}</div><div class="stat-label">客户面问题</div>
            </div>
            <div class="stat-card dev" @click="openDrill({ scope: 'dev' }, '研发问题')">
              <div class="stat-num">{{ devRows.length }}</div><div class="stat-label">研发问题</div>
            </div>
            <!-- DI 卡不可点：DI 是一个加权分，筛不出"是哪几条单"，做成能点会让人
                 以为点进去是这些分对应的单，其实只能是全部单 -->
            <div class="stat-card di nolink">
              <div class="stat-num">{{ fmtDI(detail.di_total) }}</div>
              <div class="stat-label">
                DI 值
                <el-tooltip placement="top" :content="diTip">
                  <el-icon class="di-help"><QuestionFilled /></el-icon>
                </el-tooltip>
              </div>
            </div>
          </div>

          <el-card shadow="never" class="main-card">
            <el-tabs v-model="subTab" @tab-change="onSubTabChange">
              <el-tab-pane label="统计明细" name="stats">
                <div class="stats-toolbar">
                  <span class="stats-toolbar-label">视图：</span>
                  <el-button-group size="small">
                    <el-button :type="statsView === 'both' ? 'primary' : ''" @click="statsView = 'both'">双视图</el-button>
                    <el-button :type="statsView === 'table' ? 'primary' : ''" @click="statsView = 'table'">表格</el-button>
                    <el-button :type="statsView === 'chart' ? 'primary' : ''" @click="statsView = 'chart'">图表</el-button>
                  </el-button-group>
                </div>

                <div class="section-title">按小组 × 严重程度</div>
                <el-row :gutter="16">
                  <el-col v-show="statsView !== 'chart'" :span="statsView === 'both' ? 14 : 24">
                    <StatsTable head="小组" :columns="groupBySev.columns" :rows="groupBySev.rows"
                      @cell-click="(r, c, v) => onCellClick('group', r, c, v)" />
                  </el-col>
                  <el-col v-show="statsView !== 'table'" :span="statsView === 'both' ? 10 : 24">
                    <div ref="groupBarEl" class="chart-sm" :class="{ 'chart-wide': statsView === 'chart' }" />
                  </el-col>
                </el-row>

                <div class="section-title" style="margin-top: 20px">
                  按客户面 × 严重程度
                  <span class="title-hint">仅统计标题匹配到客户的 {{ customerRows.length }} 条</span>
                </div>
                <el-row :gutter="16">
                  <el-col v-show="statsView !== 'chart'" :span="statsView === 'both' ? 14 : 24">
                    <StatsTable head="客户面" :columns="customerBySev.columns" :rows="customerBySev.rows"
                      @cell-click="(r, c, v) => onCellClick('customer', r, c, v, 'customer')" />
                  </el-col>
                  <el-col v-show="statsView !== 'table'" :span="statsView === 'both' ? 10 : 24">
                    <div ref="customerBarEl" class="chart-sm" :class="{ 'chart-wide': statsView === 'chart' }" />
                  </el-col>
                </el-row>

                <!-- 标题里匹配不到任何客户的单子＝研发问题，单独一张表，不混进客户面统计 -->
                <template v-if="devRows.length">
                  <div class="section-title" style="margin-top: 20px">
                    研发问题 × 严重程度
                    <span class="title-hint">标题未匹配到客户的 {{ devRows.length }} 条，按小组统计</span>
                  </div>
                  <el-row :gutter="16">
                    <el-col v-show="statsView !== 'chart'" :span="statsView === 'both' ? 14 : 24">
                      <StatsTable head="小组" :columns="devByGroup.columns" :rows="devByGroup.rows"
                        @cell-click="(r, c, v) => onCellClick('group', r, c, v, 'dev')" />
                    </el-col>
                    <el-col v-show="statsView !== 'table'" :span="statsView === 'both' ? 10 : 24">
                      <div ref="devBarEl" class="chart-sm" :class="{ 'chart-wide': statsView === 'chart' }" />
                    </el-col>
                  </el-row>
                </template>

                <div class="section-title" style="margin-top: 20px">按年月 × 严重程度</div>
                <el-row :gutter="16">
                  <el-col v-show="statsView !== 'chart'" :span="statsView === 'both' ? 14 : 24">
                    <StatsTable head="年月" :columns="yearMonthBySev.columns" :rows="yearMonthBySev.rows"
                      @cell-click="(r, c, v) => onCellClick('year_month', r, c, v)" />
                  </el-col>
                  <el-col v-show="statsView !== 'table'" :span="statsView === 'both' ? 10 : 24">
                    <div ref="yearMonthBarEl" class="chart-sm" :class="{ 'chart-wide': statsView === 'chart' }" />
                  </el-col>
                </el-row>
              </el-tab-pane>

              <el-tab-pane label="原始数据" name="raw">
                <div class="raw-bar">
                  <el-input v-model="search" :prefix-icon="Search" clearable placeholder="搜索标题/编号/责任人/小组" style="width: 280px" />
                  <!-- 只列这份快照里真有单的组，条数写在标签上：点进去看到多少条就写多少条 -->
                  <el-select v-model="filterGroup" clearable placeholder="按小组" size="small"
                    style="width: 190px" :persistent="false">
                    <el-option v-for="g in groupOptions" :key="g.name" :value="g.name"
                      :label="`${g.name} (${g.count})`" />
                  </el-select>
                  <el-radio-group v-model="trackFilter" size="small">
                    <el-radio-button label="">全部</el-radio-button>
                    <el-radio-button label="tracked">已跟踪</el-radio-button>
                    <el-radio-button label="untracked">未跟踪</el-radio-button>
                  </el-radio-group>
                  <span class="muted">共 {{ filtered.length }} 条</span>
                </div>
                <IssueRawTable :data="filtered" max-height="520" :tracks="trackMap" @track="openTrack" />
              </el-tab-pane>
            </el-tabs>
          </el-card>
        </template>
        <el-empty v-else-if="!detail?.exists" description="该日期无数据" />
        </template>
      </el-tab-pane>

      <!-- Tab 2：趋势（每日刷新，只读库里数字）-->
      <el-tab-pane label="趋势" name="trend">
        <div class="trend-bar">
          <span class="muted">维度：</span>
          <el-radio-group v-model="trendDim" size="small" @change="loadTrend">
            <el-radio-button label="group">按小组</el-radio-button>
            <el-radio-button label="customer">按客户面</el-radio-button>
            <el-radio-button label="severity">按严重程度</el-radio-button>
          </el-radio-group>
          <span class="muted" style="margin-left: 16px">指标：</span>
          <!-- 切指标**不重新请求**：条数和 DI 是同一次响应里带回来的，
               分成两次还得处理"切太快回来的是上一个指标的数据" -->
          <el-radio-group v-model="trendMetric" size="small" @change="renderTrendChart">
            <el-radio-button label="count">缺陷数</el-radio-button>
            <el-radio-button label="di">DI 值</el-radio-button>
          </el-radio-group>
          <span class="muted" style="margin-left: auto">已积累 {{ trend?.dates?.length || 0 }} 天</span>
        </div>
        <!-- DI 是后加的列：在那之前采的快照没算过分，那几天画成断线而不是 0。
             不说清楚的话，图上那一段贴着零轴，看着像那几天确实没缺陷 -->
        <el-alert v-if="trendMetric === 'di' && diMissing.length" type="warning" show-icon
                  :closable="false" style="margin-bottom: 8px">
          <template #title>
            有 {{ diMissing.length }} 天的 DI 还没回算（{{ diMissingText }}），图上这几天是断开的，不是 0 分。
            服务端跑一次 <code>python scripts/backfill_issue_di.py --apply</code> 即可补齐（明细文件还在就补得回来）。
          </template>
        </el-alert>
        <div v-if="trend && !trend.dates.length" class="muted" style="padding: 28px 0; text-align: center">
          暂无趋势数据（至少采集 1 天后展示；多天才能看出走势）
        </div>
        <div v-else ref="trendEl" class="chart-lg" />
      </el-tab-pane>

      <!-- Tab 3：每日新增 / 解决（相邻快照差分）-->
      <el-tab-pane label="新增/解决" name="flow">
        <div class="trend-bar">
          <span class="muted">口径：</span>
          <el-radio-group v-model="flowMode" size="small" @change="renderActive">
            <el-radio-button label="snapshot">按采集日差分</el-radio-button>
            <el-radio-button label="issue_no">按编号创建日</el-radio-button>
          </el-radio-group>
          <span class="muted" style="margin-left: auto">{{ flowHint }}</span>
        </div>

        <div v-if="!flowHasData" class="muted" style="padding: 28px 0; text-align: center">
          {{ flowEmptyText }}
        </div>
        <template v-else>
          <div ref="flowEl" class="chart-lg" />
          <div class="muted flow-note">{{ flowNote }}</div>

          <el-table v-if="flowMode === 'snapshot'" :data="flowTableRows" border stripe size="small"
            max-height="360" style="margin-top: 10px">
            <el-table-column prop="date" label="采集日" width="130" />
            <el-table-column label="新增" width="90" align="center">
              <template #default="{ row }">
                <span :class="row.created ? 'num-link' : 'num-zero'"
                  @click="row.created && openFlowDrill(row.date, 'created')">{{ row.created }}</span>
              </template>
            </el-table-column>
            <el-table-column label="解决" width="90" align="center">
              <template #default="{ row }">
                <span :class="row.resolved ? 'num-link' : 'num-zero'"
                  @click="row.resolved && openFlowDrill(row.date, 'resolved')">{{ row.resolved }}</span>
              </template>
            </el-table-column>
            <el-table-column label="净增" width="90" align="center">
              <template #default="{ row }">
                <span :class="row.net > 0 ? 'net-up' : (row.net < 0 ? 'net-down' : 'num-zero')">
                  {{ row.net > 0 ? `+${row.net}` : row.net }}
                </span>
              </template>
            </el-table-column>
            <el-table-column prop="open" label="当日存量" width="110" align="center" />
            <el-table-column />
          </el-table>
        </template>
      </el-tab-pane>

      <!-- Tab 4：采集日志（定时 + 手动的每次执行，成败都留痕）-->
      <el-tab-pane label="采集日志" name="logs">
        <div class="trend-bar">
          <el-button size="small" :icon="Refresh" :loading="logsLoading" @click="loadLogs">刷新</el-button>
          <span class="muted">记录每次采集的耗时与失败原因，最近 50 条</span>
        </div>
        <el-table v-loading="logsLoading" :data="logs" border stripe size="small" max-height="520">
          <el-table-column prop="started_at" label="开始时间" width="160" />
          <el-table-column label="结果" width="90" align="center">
            <template #default="{ row }">
              <el-tag :type="row.ok ? 'success' : 'danger'" size="small">{{ row.ok ? '成功' : '失败' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="触发" width="90" align="center">
            <template #default="{ row }">{{ row.source === 'manual' ? '手动' : '定时' }}</template>
          </el-table-column>
          <el-table-column prop="total" label="条数" width="80" align="center" />
          <el-table-column label="耗时" width="90" align="center">
            <template #default="{ row }">{{ (row.duration_ms / 1000).toFixed(1) }}s</template>
          </el-table-column>
          <el-table-column prop="error" label="失败原因" min-width="280" show-overflow-tooltip>
            <template #default="{ row }">
              <span :class="row.ok ? 'muted' : 'err-text'">{{ row.error || '—' }}</span>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <!-- 跟踪编辑。**不做成行内直接编辑**：一份快照几百上千条单，
         每行挂三个下拉会把页面拖垮（同 CLAUDE.md「大表格里别每行放控件」）。 -->
    <el-dialog v-model="trackVisible" title="问题单跟踪" width="620px" append-to-body>
      <div v-if="trackRow" class="track-head">
        <div class="track-id">{{ trackRow.issue_id }}</div>
        <div class="track-title">{{ trackRow.title }}</div>
        <div class="muted">
          {{ trackRow.owner || '—' }} · {{ trackRow.group || '未归组' }}
          <template v-if="trackRow.version"> · DTS 版本信息：{{ trackRow.version }}</template>
        </div>
      </div>
      <el-form label-width="112px" label-position="right" style="margin-top: 12px">
        <el-form-item label="合入状态">
          <el-select v-model="trackForm.merge_status" style="width: 200px" :persistent="false">
            <el-option v-for="s in MERGE_STATUSES" :key="s" :value="s" :label="s" />
          </el-select>
        </el-form-item>
        <el-form-item label="计划合入版本">
          <el-select
            v-model="trackForm.plan_version"
            filterable
            allow-create
            clearable
            default-first-option
            placeholder="选择或手敲版本号"
            style="width: 100%"
            :persistent="false"
          >
            <el-option v-for="v in releaseVersions" :key="v.id" :value="v.version_no"
              :label="v.title ? `${v.version_no} · ${v.title}` : v.version_no" />
          </el-select>
          <div class="cfg-hint">
            排期的粒度是「版本」（C10SPC101 这一层）。
            <template v-if="hiddenReleasedCount">
              已隐去 {{ hiddenReleasedCount }} 个已发布的版本——发出去的合不进东西了；
              确实要填的话直接手敲版本号。
            </template>
          </div>
        </el-form-item>
        <el-form-item label="实际合入构建">
          <el-select
            v-model="trackForm.merged_build"
            filterable
            allow-create
            clearable
            default-first-option
            placeholder="合完之后再填，选择或手敲构建号"
            style="width: 100%"
            :persistent="false"
          >
            <el-option v-for="v in iterationVersions" :key="v.id" :value="v.version_no"
              :label="v.release_version_no ? `${v.version_no}（${v.release_version_no}）` : v.version_no" />
          </el-select>
          <div class="cfg-hint">记的是已经发生的事，所以已发布的构建照常可选。</div>
        </el-form-item>
        <el-form-item label="进展">
          <el-input v-model="trackForm.progress" type="textarea" :rows="4"
            placeholder="定位到哪了、卡在什么上、什么时候能合" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="trackVisible = false">取消</el-button>
        <el-button type="primary" :loading="trackSaving" @click="saveTrack">保存</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="drillVisible" :title="drillTitle" size="72%" direction="rtl">
      <div class="muted" style="margin-bottom: 8px">共 {{ drillRows.length }} 条</div>
      <IssueRawTable :data="drillRows" max-height="calc(100vh - 150px)"
        :tracks="trackMap" @track="openTrack" />
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, defineComponent, h, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { ElButton, ElMessage, ElTable, ElTableColumn, ElTag } from 'element-plus'
import { Download, QuestionFilled, Refresh, Search } from '@element-plus/icons-vue'
import * as echarts from 'echarts'
import { apiError, downloadBlob, issueApi, issueTrackApi, majorVersionApi } from '../api'
import { auth } from '../store/auth'

const props = defineProps({
  project: { type: String, required: true },
})

const isAdmin = auth.isAdmin
const collecting = ref(false)
const pptExporting = ref(false)
async function exportReportPpt() {
  pptExporting.value = true
  try {
    await downloadPagePpt(await captureIssuePages({ issue_date: selDate.value }), props.project + '-问题单趋势与各组情况')
  } catch (e) {
    if (e.response?.data instanceof Blob) {
      try { e.response.data = JSON.parse(await e.response.data.text()) } catch { /* 使用统一错误提示。 */ }
    }
    ElMessage.error(apiError(e, '导出问题单 PPT 失败'))
  } finally { pptExporting.value = false }
}
const exporting = ref(false)

const PAL = ['#4073ba', '#67C23A', '#E6A23C', '#F56C6C', '#909399', '#8E7AD8', '#26C9C3', '#F9A825']
// 与后端 routers/issues.py 的 _SEV_ORDER **两端各一份，必须同步**。
// 致命排最前：DI 把它定为最重的一档（10 分），排到末尾的话一张表里最该先看的
// 那一列在最右边，而每一列单独看都没错。致命的紫色沿用导出 PPT 里的 C_CRIT。
const SEV_CLR = { 致命: '#8E24AA', 严重: '#F56C6C', 一般: '#E6A23C', 提示: '#909399' }
const SEV_ORDER = { 致命: 0, 严重: 1, 一般: 2, 提示: 3 }

// ── 内联子组件：统计交叉表 ───────────────────────────
const StatsTable = defineComponent({
  props: { columns: Array, rows: Array, head: { type: String, default: '分组' } },
  emits: ['cell-click'],
  setup(p, { emit }) {
    return () => h(ElTable, { data: p.rows || [], border: true, stripe: true, size: 'small' }, {
      default: () => [
        h(ElTableColumn, { prop: 'label', label: p.head, width: 150, fixed: true }),
        ...(p.columns || []).map((col) =>
          h(ElTableColumn, { key: col, label: col, align: 'center', minWidth: 80 }, {
            default: ({ row }) => {
              const val = row[col] ?? 0
              const isTotal = col === '合计' || row.label === '合计'
              // DI 是加权分不是条数：点它下钻会得到"这一档的全部单"，而人看到的
              // 是一个分数，对不上。所以整列不可点，并保留一位小数——
              // 提示单 0.1 分，取整会把一屏提示单显示成 0。
              const isDI = col === 'DI'
              if (isDI) {
                return h('span', { class: val ? 'num-di' : 'num-zero' }, val.toFixed(1))
              }
              return h('span', {
                class: val && !isTotal ? 'num-link' : (isTotal && val ? 'num-total' : 'num-zero'),
                onClick: (val && !isTotal) ? () => emit('cell-click', row.label, col, val) : undefined,
              }, String(val))
            },
          }),
        ),
      ],
    })
  },
})

// ── 内联子组件：问题单原始表格 ─────────────────────
const IssueRawTable = defineComponent({
  props: { data: Array, maxHeight: [String, Number], tracks: Object },
  emits: ['track'],
  setup(p, { emit }) {
    const sevType = (s) => (s === '严重' ? 'danger' : s === '一般' ? 'warning' : 'info')
    // 跟踪信息按缺陷编号并进来。**不改 row 本身**：raw 是快照明细，
    // 往上写字段会让"这一列是采集来的还是我们填的"分不清。
    const track = (row) => (p.tracks || {})[row.issue_id] || null
    const mergeType = (s) => (s === '已合入' ? 'success' : s === '开发中' ? 'warning'
      : s === '不合入' ? 'info' : s === '分析中' ? 'primary' : 'info')
    return () => h(ElTable, {
      data: p.data || [], border: true, stripe: true, size: 'small', maxHeight: p.maxHeight,
    }, {
      default: () => [
        h(ElTableColumn, { prop: 'version', label: '版本信息', width: 160, showOverflowTooltip: true }),
        h(ElTableColumn, { prop: 'issue_id', label: '缺陷业务编号', width: 190 }),
        h(ElTableColumn, { prop: 'title', label: '标题', minWidth: 240, showOverflowTooltip: true }),
        h(ElTableColumn, { prop: 'owner', label: '当前责任人', width: 100 }),
        h(ElTableColumn, { prop: 'group', label: '所属小组', width: 130 }),
        // 跟踪四列用**分组表头**圈起来，并排在小组后面：一是这几列是我们自己填的、
        // 不来自 DTS，混在采集列里分不清谁是事实谁是我们的判断；二是排到表尾的话
        // 十几列宽的表要横着拉到底才看得见，而这正是天天要填的那几格。
        h(ElTableColumn, { label: '跟踪（本系统记录）', align: 'center' }, {
          default: () => [
            h(ElTableColumn, { label: '合入状态', width: 96, align: 'center' }, {
              default: ({ row }) => {
                const t = track(row)
                return t?.merge_status
                  ? h(ElTag, { type: mergeType(t.merge_status), size: 'small' }, () => t.merge_status)
                  : h('span', { class: 'num-zero' }, '—')
              },
            }),
            h(ElTableColumn, { label: '计划合入版本', width: 132, showOverflowTooltip: true }, {
              default: ({ row }) => track(row)?.plan_version || h('span', { class: 'num-zero' }, '—'),
            }),
            h(ElTableColumn, { label: '实际合入构建', width: 142, showOverflowTooltip: true }, {
              default: ({ row }) => track(row)?.merged_build || h('span', { class: 'num-zero' }, '—'),
            }),
            h(ElTableColumn, { label: '进展说明', minWidth: 180, showOverflowTooltip: true }, {
              default: ({ row }) => track(row)?.progress || h('span', { class: 'num-zero' }, '—'),
            }),
          ],
        }),
        h(ElTableColumn, { prop: 'department', label: '责任人部门', width: 150, showOverflowTooltip: true }),
        h(ElTableColumn, { prop: 'customer', label: '客户面', width: 110 }),
        h(ElTableColumn, { prop: 'feature', label: '特性', width: 110, showOverflowTooltip: true }),
        h(ElTableColumn, { prop: 'subsystem', label: '子系统', width: 110, showOverflowTooltip: true }),
        h(ElTableColumn, { prop: 'module', label: '模块', width: 110, showOverflowTooltip: true }),
        h(ElTableColumn, { prop: 'progress', label: '进展', width: 90 }),
        h(ElTableColumn, { prop: 'severity', label: '严重程度', width: 90, align: 'center' }, {
          default: ({ row }) => h(ElTag, { type: sevType(row.severity), size: 'small' }, () => row.severity || '—'),
        }),
        h(ElTableColumn, { label: '操作', width: 82, fixed: 'right', align: 'center' }, {
          default: ({ row }) => h(ElButton, {
            size: 'small', link: true, type: 'primary',
            onClick: () => emit('track', row),
          }, () => (track(row) ? '编辑跟踪' : '跟踪')),
        }),
      ],
    })
  },
})

const loading = ref(false)
const snapshots = ref([])
const selDate = ref('')
const detail = ref(null)
const detailComplete = computed(() => detail.value?.detail_complete ?? (detail.value?.count === detail.value?.total))
const topTab = ref('snapshot')
const subTab = ref('stats')
const statsView = ref('both')
const search = ref('')
const trendDim = ref('group')
const trendMetric = ref('count')   // count=缺陷数 / di=DI 加权分
const diMissing = computed(() => trend.value?.di_missing_dates || [])
const diMissingText = computed(() => {
  const d = diMissing.value
  return d.length <= 3 ? d.join('、') : `${d[0]} … ${d[d.length - 1]}`
})
const trend = ref(null)
const flow = ref(null)
const flowMode = ref('snapshot')   // snapshot=按采集日差分；issue_no=按编号里的创建日

const raw = computed(() => detail.value?.raw || [])
// 客户面 / 研发 的口径：标题匹配到客户主数据的算客户面，匹配不到的算研发问题。
// 两者分表统计——客户面表里不再出现「未标注」那一行（它其实是研发问题，不是某个客户）。
const customerRows = computed(() => raw.value.filter((r) => (r.customer || '').trim()))
const devRows = computed(() => raw.value.filter((r) => !(r.customer || '').trim()))
function sevCount(s) { return detail.value?.by_severity?.[s] || 0 }

// ── DI（缺陷加权分）──────────────────────────────────────────────────
// 权重由服务端随快照明细一起发下来（routers/_issue_source.SEVERITY_WEIGHTS，
// 全系统只有那一份）。**这里刻意不写死一份 {致命:10,...}**：两端各存一份的话，
// 哪天调权重只改一边，页面上的 DI 和趋势里的 DI 就对不上，而两边看着都对。
const diWeights = computed(() => detail.value?.di_weights || null)
const round1 = (n) => Math.round(n * 10) / 10
function rowScore(r) {
  const w = diWeights.value
  if (!w) return 0
  return w[(r.severity || '').trim()] ?? 0   // 认不出的级别记 0 分，但条数照算
}
function fmtDI(v) { return v == null ? '—' : round1(v).toFixed(1) }
const diTip = computed(() => {
  const w = diWeights.value
  if (!w) return 'DI = 各缺陷按严重程度加权求和'
  return 'DI = ' + Object.entries(w).map(([k, v]) => `${k}×${v}`).join(' + ') +
         '；不在表内的级别记 0 分，但仍计入条数'
})

// ── 交叉表构建（行维度 × 严重程度）────────────────
function buildCross(rows, rowField, colField) {
  const rowFallback = rowField === 'group' ? '未分组' : '未标注'
  const colFallback = '未标注'
  const map = {}
  const colTotals = {}
  const colSet = new Set()
  let grand = 0
  const diRow = {}
  let diGrand = 0
  for (const r of rows) {
    const rv = r[rowField] || rowFallback
    const cv = r[colField] || colFallback
    colSet.add(cv)
    map[rv] = map[rv] || {}
    map[rv][cv] = (map[rv][cv] || 0) + 1
    colTotals[cv] = (colTotals[cv] || 0) + 1
    grand += 1
    const sc = rowScore(r)
    diRow[rv] = (diRow[rv] || 0) + sc
    diGrand += sc
  }
  let cols = [...colSet]
  if (colField === 'severity') cols.sort((a, b) => (SEV_ORDER[a] ?? 99) - (SEV_ORDER[b] ?? 99))
  else cols.sort()
  // DI 只在服务端把权重发下来时才出这一列。**前端不另存一份权重表**：
  // 两端各写一份的表现是同一批单在页面上和趋势里 DI 不一样，而两边看着都对。
  const wantDI = !!diWeights.value
  const columns = wantDI ? [...cols, '合计', 'DI'] : [...cols, '合计']
  const outRows = Object.keys(map).sort().map((rv) => {
    const rec = { label: rv }
    let t = 0
    for (const c of cols) { const n = map[rv][c] || 0; rec[c] = n; t += n }
    rec['合计'] = t
    if (wantDI) rec['DI'] = round1(diRow[rv] || 0)
    return rec
  })
  const totalRow = { label: '合计' }
  for (const c of cols) totalRow[c] = colTotals[c] || 0
  totalRow['合计'] = grand
  if (wantDI) totalRow['DI'] = round1(diGrand)
  outRows.push(totalRow)
  return { columns, rows: outRows }
}

const groupBySev = computed(() => buildCross(raw.value, 'group', 'severity'))
const customerBySev = computed(() => buildCross(customerRows.value, 'customer', 'severity'))
// 研发问题没有客户可分，改按小组看
const devByGroup = computed(() => buildCross(devRows.value, 'group', 'severity'))
const yearMonthBySev = computed(() => buildCross(raw.value, 'year_month', 'severity'))

// ── 每日新增 / 解决 ──────────────────────────────
// 两套口径的差别值得记住：
//   按采集日差分——新增与解决同口径，净增＝新增−解决＝存量差，图自洽，但只能从第二次采集算起；
//   按编号创建日——编号是 SDTS+YYYYMMDD+序号，能回溯到开始采集之前，但看不到"解决"，
//   也看不到首次采集前就已闭环的单（它们从没进过任何一次快照）。
const flowSnap = computed(() => flow.value?.by_snapshot || { dates: [], created: [], resolved: [], open: [], net: [] })
const flowNo = computed(() => flow.value?.by_issue_no || { dates: [], created: [] })
const flowHasData = computed(() =>
  flowMode.value === 'snapshot' ? flowSnap.value.dates.length > 0 : flowNo.value.dates.length > 0)

const flowEmptyText = computed(() => {
  if (flowMode.value === 'snapshot') {
    return flow.value?.baseline_date
      ? `只有 ${flow.value.baseline_date} 一次快照，它是基线；再采集一天才能算出新增与解决。`
      : '暂无快照数据，先采集几天再来看。'
  }
  return '没有能从缺陷编号里解析出创建日的单（编号需形如 SDTS+年月日+序号）。'
})

const flowHint = computed(() => {
  if (!flow.value) return ''
  if (flowMode.value === 'snapshot') {
    return flow.value.baseline_date
      ? `基线 ${flow.value.baseline_date}（首次采集，整份算存量不算新增）`
      : ''
  }
  const n = flow.value.unknown_no || 0
  return `覆盖 ${flowNo.value.dates.length} 天${n ? `，另有 ${n} 条编号取不到创建日` : ''}`
})

const flowNote = computed(() => (flowMode.value === 'snapshot'
  ? '「解决」＝该单从快照里消失：多数是闭环或撤销，也可能是责任人转出了统计部门。'
  + '转给不在小组名单里的人不再算解决（归到「未归组」保留）。采集中断的日子会并到恢复采集的那天。'
  : '按缺陷编号里的创建日统计，可回溯到开始采集之前；但首次采集前就已闭环的单不会出现在这里。'))

const flowTableRows = computed(() => {
  const f = flowSnap.value
  return f.dates.map((d, i) => ({
    date: d, created: f.created[i] || 0, resolved: f.resolved[i] || 0,
    net: f.net[i] || 0, open: f.open[i] || 0,
  })).reverse()
})

function flowChartOption() {
  if (flowMode.value === 'issue_no') {
    const f = flowNo.value
    return {
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      legend: { data: ['新增'], top: 0 },
      grid: { top: 34, left: 8, right: 16, bottom: 4, containLabel: true },
      xAxis: { type: 'category', data: f.dates, axisLabel: { rotate: f.dates.length > 12 ? 40 : 0, fontSize: 11 } },
      yAxis: { type: 'value', minInterval: 1, name: '新增' },
      dataZoom: f.dates.length > 30 ? [{ type: 'slider', start: 60, end: 100 }] : undefined,
      series: [{ name: '新增', type: 'bar', color: '#4073ba', data: f.created, barMaxWidth: 26 }],
    }
  }
  const f = flowSnap.value
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { data: ['新增', '解决', '存量'], top: 0 },
    grid: { top: 34, left: 8, right: 16, bottom: 4, containLabel: true },
    xAxis: { type: 'category', data: f.dates, axisLabel: { rotate: f.dates.length > 12 ? 40 : 0, fontSize: 11 } },
    yAxis: [
      { type: 'value', minInterval: 1, name: '当日' },
      { type: 'value', minInterval: 1, name: '存量', splitLine: { show: false } },
    ],
    dataZoom: f.dates.length > 30 ? [{ type: 'slider', start: 60, end: 100 }] : undefined,
    series: [
      { name: '新增', type: 'bar', color: '#4073ba', data: f.created, barMaxWidth: 22 },
      { name: '解决', type: 'bar', color: '#67C23A', data: f.resolved, barMaxWidth: 22 },
      { name: '存量', type: 'line', yAxisIndex: 1, smooth: true, symbolSize: 6,
        color: '#E6A23C', data: f.open, lineStyle: { width: 2.5 } },
    ],
  }
}

// ── ECharts ──────────────────────────────────────
const groupBarEl = ref(null)
const customerBarEl = ref(null)
const devBarEl = ref(null)
const yearMonthBarEl = ref(null)
const trendEl = ref(null)
const flowEl = ref(null)
const inst = {}
function setChart(key, el, option) {
  if (!el) return
  if (!inst[key]) inst[key] = echarts.init(el)
  inst[key].setOption(option, { notMerge: true })
}

// 交叉表柱状图：x = 行标签（小组/客户面），按严重程度堆叠
// 排版：图例放顶部、grid 开 containLabel（旋转后的长标签计入绘图区，不再与图例/边缘重叠）
function crossBarOption(cross) {
  const { columns = [], rows = [] } = cross
  // 「合计」和「DI」都不进堆叠柱：合计会把总量再叠一遍；DI 是加权分，
  // 和条数不是一个量纲，堆上去那一截比谁都高，而图例里看着像多了一个严重程度档。
  const cats = columns.filter((c) => c !== '合计' && c !== 'DI')
  const xRows = rows.filter((r) => r.label !== '合计')
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { data: cats, top: 0, type: 'scroll' },
    grid: { top: 32, left: 8, right: 12, bottom: 4, containLabel: true },
    xAxis: {
      type: 'category',
      data: xRows.map((r) => r.label),
      axisLabel: {
        rotate: xRows.length > 5 ? 35 : 0,
        interval: 0,                       // 全量显示，不隔项省略
        fontSize: 11,
        width: 84, overflow: 'truncate',   // 超长名截断（tooltip 里仍是全名）
      },
    },
    yAxis: { type: 'value', minInterval: 1 },
    series: cats.map((c, i) => ({
      name: c, type: 'bar', stack: 'total', color: SEV_CLR[c] || PAL[i % PAL.length],
      data: xRows.map((r) => r[c] ?? 0),
    })),
  }
}

function trendLineOption(t) {
  const dates = t.dates || []
  const color = (name, i) => (trendDim.value === 'severity' ? (SEV_CLR[name] || PAL[i % PAL.length]) : PAL[i % PAL.length])
  const isDI = trendMetric.value === 'di'
  // DI 走 null 而不是 0：没回算过的那几天要断线。ECharts 默认 connectNulls=false，
  // 断口正好把"这里没有数"和"这里是 0"分开——补成 0 就再也看不出区别了。
  const totalData = isDI ? (t.total_di || []) : (t.total || [])
  const pick = (s) => (isDI ? (s.di || []) : (s.data || []))
  return {
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v) => (v == null ? '未回算' : (isDI ? Number(v).toFixed(1) : v)),
    },
    legend: { data: ['合计', ...(t.series || []).map((s) => s.name)], top: 0, type: 'scroll' },
    grid: { top: 34, left: 8, right: 16, bottom: 4, containLabel: true },
    xAxis: { type: 'category', data: dates, axisLabel: { rotate: dates.length > 8 ? 30 : 0, fontSize: 11 } },
    // DI 有 0.1 这一档，minInterval:1 会把提示单的变化整个抹平
    yAxis: isDI ? { type: 'value', name: 'DI 值' } : { type: 'value', minInterval: 1, name: '缺陷数' },
    series: [
      {
        name: '合计', type: 'line', smooth: true, symbolSize: 8, lineStyle: { width: 2.5 },
        color: isDI ? '#c7000b' : '#4073ba', data: totalData, areaStyle: { opacity: 0.05 },
      },
      ...(t.series || []).map((s, i) => ({
        name: s.name, type: 'line', smooth: true, symbolSize: 6, color: color(s.name, i), data: pick(s),
      })),
    ],
  }
}

function renderSnapshotCharts() {
  if (groupBarEl.value) setChart('group', groupBarEl.value, crossBarOption(groupBySev.value))
  if (customerBarEl.value) setChart('customer', customerBarEl.value, crossBarOption(customerBySev.value))
  if (devBarEl.value) setChart('dev', devBarEl.value, crossBarOption(devByGroup.value))
  if (yearMonthBarEl.value) setChart('yearMonth', yearMonthBarEl.value, crossBarOption(yearMonthBySev.value))
}
function renderFlowChart() {
  if (flowEl.value && flowHasData.value) setChart('flow', flowEl.value, flowChartOption())
}
function renderTrendChart() {
  if (trendEl.value && trend.value?.dates?.length) setChart('trend', trendEl.value, trendLineOption(trend.value))
}
function renderActive() {
  nextTick(() => {
    if (topTab.value === 'snapshot' && subTab.value === 'stats') renderSnapshotCharts()
    else if (topTab.value === 'trend') renderTrendChart()
    else if (topTab.value === 'flow') renderFlowChart()
    Object.values(inst).forEach((c) => c.resize())
  })
}
function onTopTabChange() {
  if (topTab.value === 'trend' && !trend.value) loadTrend()
  else if (topTab.value === 'flow' && !flow.value) loadFlow()
  else if (topTab.value === 'logs') loadLogs()
  else renderActive()
}
function onSubTabChange() { renderActive() }

watch(statsView, () => nextTick(() => Object.values(inst).forEach((c) => c.resize())))

// ── 原始数据搜索 & 钻取 ──────────────────────────
// 小组下拉只列**这份快照里真有单的组**：把配置里所有组铺出来，点进去大半是空的。
const groupOptions = computed(() => {
  const seen = new Map()
  raw.value.forEach((r) => {
    const g = (r.group || '').trim() || '未归组'
    seen.set(g, (seen.get(g) || 0) + 1)
  })
  return [...seen.entries()].sort((a, b) => b[1] - a[1]).map(([name, count]) => ({ name, count }))
})

const filtered = computed(() => {
  const kw = search.value.trim().toLowerCase()
  const g = filterGroup.value
  const tf = trackFilter.value
  return raw.value.filter((r) => {
    if (g && ((r.group || '').trim() || '未归组') !== g) return false
    if (tf) {
      const has = !!trackMap.value[r.issue_id]
      if (tf === 'tracked' && !has) return false
      if (tf === 'untracked' && has) return false
    }
    if (!kw) return true
    return [r.title, r.issue_id, r.owner, r.group, r.department, r.customer]
      .some((v) => (v || '').toLowerCase().includes(kw))
  })
})

// ── 跟踪编辑 ──────────────────────────────────────
const trackVisible = ref(false)
const trackSaving = ref(false)
const trackRow = ref(null)
const trackForm = ref({ merge_status: '未开始', progress: '', plan_version: '', merged_build: '' })
const MERGE_STATUSES = ['未开始', '分析中', '开发中', '已合入', '不合入']
const releaseVersions = ref([])
const iterationVersions = ref([])
const hiddenReleasedCount = ref(0)

async function loadVersionOptions() {
  if (releaseVersions.value.length || iterationVersions.value.length) return
  try {
    const [{ data: rvs }, { data: ivs }] = await Promise.all([
      majorVersionApi.allReleaseVersions(),
      majorVersionApi.allIterationVersions(),
    ])
    // 「计划合入版本」滤掉已发布的：合入是往还没发的版本里合，已经发出去的合不进东西。
    // 但**要把隐去的条数说出来**——只滤不报的表现是"这个版本怎么选不到了"，
    // 而没人说得清少的是哪些（同 CustomerDetailPanel 的做法）。
    releaseVersions.value = rvs.filter((v) => !v.released)
    hiddenReleasedCount.value = rvs.length - releaseVersions.value.length
    // 「实际合入构建」**不滤**：它记的是已经发生的事，已发布的构建正是要选的那些。
    iterationVersions.value = ivs
  } catch (e) {
    console.error('[问题单] 版本下拉加载失败', e)
  }
}

function openTrack(row) {
  trackRow.value = row
  const t = trackMap.value[row.issue_id]
  trackForm.value = {
    merge_status: t?.merge_status || '未开始',
    progress: t?.progress || '',
    plan_version: t?.plan_version || '',
    merged_build: t?.merged_build || '',
  }
  trackVisible.value = true
  loadVersionOptions()
}

async function saveTrack() {
  const row = trackRow.value
  if (!row) return
  trackSaving.value = true
  try {
    const cur = trackMap.value[row.issue_id]
    const { data } = await issueTrackApi.save({
      project: props.project,
      issue_id: row.issue_id,
      owner_group: (row.group || '').trim(),
      // clearable 的 el-select 清空后是 undefined，会被 JSON.stringify 整个丢掉，
      // 后端按"没传＝不修改"处理——表现是"清空保存，一刷新又回来了"。折成空串。
      merge_status: trackForm.value.merge_status || '未开始',
      progress: trackForm.value.progress || '',
      plan_version: trackForm.value.plan_version || '',
      merged_build: trackForm.value.merged_build || '',
      version: cur?.version,
    })
    trackMap.value = { ...trackMap.value, [data.issue_id]: data }
    trackVisible.value = false
    ElMessage.success('已保存')
  } catch (e) {
    // 409 已由 api 拦截器弹过一次，这里只补别的情况
    if (e.response?.status !== 409) ElMessage.error(apiError(e, '保存失败'))
  } finally {
    trackSaving.value = false
  }
}

const drillVisible = ref(false)
const drillTitle = ref('')
const drillRows = ref([])
function openDrill(filters, title = '问题单明细') {
  let rows = raw.value
  if (filters.scope === 'customer') rows = rows.filter((r) => (r.customer || '').trim())
  if (filters.scope === 'dev') rows = rows.filter((r) => !(r.customer || '').trim())
  if (filters.severity) rows = rows.filter((r) => r.severity === filters.severity)
  if (filters.group) rows = rows.filter((r) => (r.group || '未分组') === filters.group)
  if (filters.customer) rows = rows.filter((r) => (r.customer || '未标注') === filters.customer)
  if (filters.year_month) rows = rows.filter((r) => (r.year_month || '未标注') === filters.year_month)
  drillRows.value = rows
  drillTitle.value = title
  drillVisible.value = true
}
function onCellClick(rowDim, label, col, v, scope) {
  if (!v) return
  const f = {}; const t = []
  if (scope) { f.scope = scope; if (scope === 'dev') t.push('研发问题') }
  if (label !== '合计') { f[rowDim] = label; t.push(label) }
  if (col !== '合计') { f.severity = col; t.push(col) }
  openDrill(f, t.join(' · ') || '全部')
}

async function openFlowDrill(date, kind) {
  try {
    const { data } = await issueApi.flowDetail(props.project, date, kind)
    drillRows.value = data.rows || []
    drillTitle.value = `${date} ${kind === 'created' ? '新增' : '解决'}（${data.count} 条）`
    drillVisible.value = true
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '明细加载失败')
  }
}

// ── 手动采集（仅管理员；调后端定时同款采集逻辑，采完刷新）──
// 采集脚本要跑几分钟，而 axios 全局超时只有 10s。以前同步等结果必然先弹「采集失败」，
// 但后台其实跑完了 —— 这就是"报错后过会儿刷新数据又出来了"的原因。
// 现在后端起线程立即返回，这里轮询 collect-status 拿真实结果。
let _pollTimer = null
function stopPoll() {
  if (_pollTimer) { clearInterval(_pollTimer); _pollTimer = null }
}

async function finishCollect(results) {
  collecting.value = false
  const r = (results || []).find((x) => x.project === props.project) || (results || [])[0]
  if (r && r.ok) {
    ElMessage.success(`采集完成：${r.total} 条（${r.date}）`)
    // 归不到小组的责任人当场提醒：这些单已经**留在**统计里了（丢掉会变成假「解决」），
    // 但没归组就进不了按小组的那几张表。名单在「配置 → 小组配置」底下补。
    const ung = r.ungrouped || []
    if (ung.length) {
      const top = ung.slice(0, 5).map((x) => `${x.owner}(${x.count})`).join('、')
      ElMessage({
        type: 'warning', duration: 8000, showClose: true,
        message: `有 ${ung.length} 位责任人不在任何小组名单：${top}${ung.length > 5 ? ` 等 ${ung.length} 人` : ''}。`
          + '这些单已归到「未归组」不会丢，请到「配置 → 小组配置」补名单。',
      })
    }
    trend.value = null       // 让趋势下次进入时按最新数据重算
    flow.value = null        // 新增/解决同理：多了一天，差分要重取
    selDate.value = ''       // 强制选中最新一天
    await loadSnapshots()
    if (topTab.value === 'trend') await loadTrend()
    else if (topTab.value === 'flow') await loadFlow()
  } else {
    ElMessage.error(`采集失败：${(r && r.error) || '未知错误'}，详情见「采集日志」`)
  }
  if (topTab.value === 'logs') loadLogs()
}

async function pollCollect() {
  try {
    const { data } = await issueApi.collectStatus()
    if (!data.running) {
      stopPoll()
      await finishCollect(data.results)
    }
  } catch { /* 单次轮询失败继续下一轮 */ }
}

async function collectNow() {
  collecting.value = true
  try {
    await issueApi.snapshotCollect(props.project)
    ElMessage.info('已开始采集，可能需要几分钟，完成后自动刷新')
    stopPoll()
    _pollTimer = setInterval(pollCollect, 3000)
  } catch (e) {
    collecting.value = false
    ElMessage.error(e.response?.data?.detail || '采集启动失败')
  }
}

// ── 采集日志 ─────────────────────────────────────
const logs = ref([])
const logsLoading = ref(false)
async function loadLogs() {
  logsLoading.value = true
  try {
    const { data } = await issueApi.collectLogs(props.project, 50)
    logs.value = data || []
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '日志加载失败')
  } finally {
    logsLoading.value = false
  }
}

// ── 导出 Excel（原始数据 + 统计分析 两张表）──
async function doExport() {
  exporting.value = true
  try {
    const resp = await issueApi.snapshotExport(props.project, selDate.value || undefined)
    downloadBlob(resp.data, `问题单_${props.project}_${selDate.value || 'latest'}.xlsx`)
    ElMessage.success('已导出')
  } catch (e) {
    let msg = '导出失败'
    try {
      if (e.response?.data instanceof Blob) msg = JSON.parse(await e.response.data.text()).detail || msg
      else msg = e.response?.data?.detail || msg
    } catch { /* ignore */ }
    ElMessage.error(msg)
  } finally {
    exporting.value = false
  }
}

// ── 加载 ─────────────────────────────────────────
async function loadSnapshots(strict = false) {
  loading.value = true
  try {
    const { data } = await issueApi.snapshotList(props.project)
    snapshots.value = data || []
    if (snapshots.value.length) {
      if (!selDate.value || !snapshots.value.find((s) => s.date === selDate.value)) {
        selDate.value = snapshots.value[0].date
      }
      await loadDetail(strict)
    } else {
      detail.value = null
    }
  } catch (e) {
    if (strict === true) throw e
    ElMessage.error(e.response?.data?.detail || '加载失败')
  } finally {
    loading.value = false
  }
}

// ── 跟踪（进展 + 合入计划）────────────────────────────
// 跟踪记录按缺陷编号存，与快照解耦：今天填的，明天的快照里照样看得到。
const trackMap = ref({})
const trackFilter = ref('')       // '' 全部 / tracked 已跟踪 / untracked 未跟踪
const filterGroup = ref('')

async function loadTracks() {
  try {
    const { data } = await issueTrackApi.list(props.project)
    const m = {}
    data.forEach((t) => { m[t.issue_id] = t })
    trackMap.value = m
  } catch (e) {
    // 跟踪拉不到只是少几列，别让整屏问题单跟着一起失败
    console.error('[问题单] 跟踪记录加载失败', e)
    trackMap.value = {}
  }
}

async function loadDetail(strict = false) {
  if (!selDate.value) return
  try {
    const { data } = await issueApi.snapshotDetail(props.project, selDate.value)
    detail.value = data
    loadTracks()
    await nextTick()
    if (topTab.value === 'snapshot' && subTab.value === 'stats') renderSnapshotCharts()
  } catch (e) {
    if (strict === true) throw e
    ElMessage.error(e.response?.data?.detail || '加载失败')
  }
}

async function loadFlow() {
  try {
    const { data } = await issueApi.snapshotFlow(props.project)
    flow.value = data
    await nextTick()
    renderFlowChart()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '新增/解决加载失败')
  }
}

async function loadTrend(strict = false) {
  try {
    const { data } = await issueApi.snapshotTrend(props.project, trendDim.value)
    trend.value = data
    await nextTick()
    renderTrendChart()
  } catch (e) {
    if (strict === true) throw e
    ElMessage.error(e.response?.data?.detail || '趋势加载失败')
  }
}

function onResize() { Object.values(inst).forEach((c) => c.resize()) }

watch(() => props.project, () => {
  detail.value = null
  trackMap.value = {}
  trend.value = null
  flow.value = null
  logs.value = []
  selDate.value = ''
  topTab.value = 'snapshot'
  loadSnapshots()
})
onMounted(() => {
  window.addEventListener('resize', onResize)
  loadSnapshots()
  // 别的页面/别人触发的采集也可能正在跑，进来就接上进度
  issueApi.collectStatus().then(({ data }) => {
    if (data.running) {
      collecting.value = true
      stopPoll()
      _pollTimer = setInterval(pollCollect, 3000)
    }
  }).catch(() => {})
})
onUnmounted(() => {
  stopPoll()
  Object.values(inst).forEach((c) => c.dispose())
  window.removeEventListener('resize', onResize)
})

import { usePagePpt, settlePage, captureElement, downloadPagePpt } from '../utils/pagePptExport'
async function captureIssuePages(opts = {}) {
  const old = { tab: topTab.value, sub: subTab.value, view: statsView.value, metric: trendMetric.value, date: selDate.value }
  const pages = []
  try {
    await loadSnapshots(true)
    if (opts.issue_date) {
      const snapshot = snapshots.value.find(s => s.date <= opts.issue_date)
      if (!snapshot) throw new Error('所选截止日前没有问题单快照')
      selDate.value = snapshot.date
    }
    topTab.value = 'snapshot'; subTab.value = 'stats'; statsView.value = 'both'
    await loadDetail(true)
    if (!detail.value?.exists) throw new Error(`${props.project} / ${selDate.value || '最新日期'} 没有问题单快照`)
    await settlePage()
    renderSnapshotCharts()
    Object.values(inst).forEach(chart => chart.setOption({ animation: false }))
    await settlePage()
    const groupElement = detailComplete.value ? groupBarEl.value?.closest('.el-row') : document.querySelector('.snapshot-summary')
    pages.push(...await captureElement(groupElement, props.project + ' · 各组问题单情况', true))
    topTab.value = 'trend'
    await loadTrend(true)
    for (const metric of ['count', 'di']) {
      trendMetric.value = metric
      await settlePage()
      renderTrendChart()
      inst.trend?.setOption({ animation: false })
      await settlePage()
      pages.push(...await captureElement(trendEl.value, props.project + (metric === 'di' ? ' · DI 趋势' : ' · 问题单趋势')))
    }
    return pages
  } finally {
    topTab.value = old.tab; subTab.value = old.sub; statsView.value = old.view; trendMetric.value = old.metric
    selDate.value = old.date; await settlePage(); renderActive()
  }
}
usePagePpt(captureIssuePages)

</script>

<style scoped>
.api-panel { min-height: 200px; }
.api-bar { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }
.muted { color: #909399; font-size: 13px; }
.err-text { color: #f56c6c; }

.snap-bar, .trend-bar { display: flex; align-items: center; gap: 10px; margin: 4px 0 14px; flex-wrap: wrap; }

/* 统计卡片 */
.stat-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 12px; margin-bottom: 12px; }
.stat-card {
  background: #fff; border: 1px solid #eaecef; border-radius: 10px;
  padding: 16px 24px; cursor: pointer; text-align: center; transition: all .2s;
}
.stat-card:hover { transform: translateY(-2px); box-shadow: 0 8px 20px -12px rgba(31,45,61,.3); border-color: #c6e2ff; }
.stat-num { font-size: 30px; font-weight: 700; color: #303133; line-height: 1.1; }
.stat-label { font-size: 13px; color: #909399; margin-top: 6px; }
.crit .stat-num { color: #8e24aa; } .crit:hover { border-color: #d9b3e6; }
.sev .stat-num { color: #f56c6c; } .sev:hover { border-color: #fab6b6; }
.nor .stat-num { color: #e6a23c; } .nor:hover { border-color: #f3d19e; }
.tip .stat-num { color: #909399; }
.cus .stat-num { color: #4073ba; } .cus:hover { border-color: #c6e2ff; }
.dev .stat-num { color: #8e7ad8; } .dev:hover { border-color: #d6ccf2; }
.di .stat-num { color: #c7000b; }
.stat-card.nolink { cursor: default; }
.stat-card.nolink:hover { transform: none; box-shadow: none; border-color: #ebeef5; }
.di-help { margin-left: 3px; vertical-align: -1px; color: #c0c4cc; cursor: help; }
.num-di { color: #c7000b; font-weight: 600; font-variant-numeric: tabular-nums; }

.main-card :deep(.el-card__body) { padding: 0 16px 16px; }

.stats-toolbar { display: flex; align-items: center; gap: 8px; padding: 12px 0 8px; }
.stats-toolbar-label { color: #606266; font-size: 13px; }

.section-title {
  font-size: 14px; font-weight: 600; color: #303133;
  margin: 12px 0 8px; padding-left: 8px; border-left: 3px solid #4073ba;
}
.title-hint { margin-left: 8px; font-size: 12px; font-weight: 400; color: #909399; }
.flow-note { margin-top: 6px; font-size: 12px; line-height: 1.6; }
.net-up { color: #f56c6c; font-weight: 600; }
.net-down { color: #67c23a; font-weight: 600; }

.chart-sm { width: 100%; height: 260px; }
.chart-sm.chart-wide { height: 380px; }
.chart-lg { width: 100%; height: 380px; margin-top: 8px; }

.raw-bar { display: flex; align-items: center; gap: 12px; margin: 8px 0 10px; }
.raw-bar .muted { margin-left: auto; }
.track-head { padding: 10px 12px; background: var(--el-fill-color-light); border-radius: 4px; }
.track-id { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; color: var(--el-text-color-secondary); }
.track-title { font-weight: 600; margin: 2px 0 4px; line-height: 1.5; }
.cfg-hint { font-size: 12px; color: var(--el-text-color-secondary); line-height: 1.6; margin-top: 2px; }

/* 数字链接（StatsTable 子组件渲染，需穿透） */
:deep(.num-link) {
  color: #409EFF; font-weight: 600; cursor: pointer;
  padding: 2px 6px; border-radius: 4px; display: inline-block; min-width: 24px;
}
:deep(.num-link:hover) { background: #ecf5ff; }
:deep(.num-total) { color: #303133; font-weight: 700; display: inline-block; }
:deep(.num-zero) { color: #c0c4cc; }
</style>
