<template>
  <div ref="wrapRef" class="wt-wrap" :class="{ 'wt-fullscreen': fullscreen }" v-loading="loading">
    <div class="wt-bar">
      <span class="wt-hint">
        横轴是<b>真日期</b>；任务编号、名称和进度直接写在框内，框里套的是下一层。
        当前层级的全部任务均展示，可横向、纵向滚动查看。<b class="wt-late">红框</b>＝已过计划完成日还没做完。
      </span>
      <span class="wt-grow" />
      <el-select :model-value="maxDepth || 0" aria-label="A 图展示层级" size="small" style="width: 150px"
                 :persistent="false" @update:model-value="emit('update:maxDepth', $event)">
        <el-option v-for="option in depthOptions" :key="option.value" :value="option.value"
                   :label="option.value ? `展示到第 ${option.value} 层` : '展示全部层级'" />
      </el-select>
      <el-select :model-value="dependencyMode" aria-label="依赖关系显示" size="small" style="width: 150px"
                 @update:model-value="emit('update:dependencyMode', $event)">
        <el-option label="显示依赖箭头" value="arrows" />
        <el-option label="仅显示依赖连线" value="lines" />
        <el-option label="隐藏依赖关系" value="hidden" />
      </el-select>
      <el-button size="small" :type="viewMode === 'fit' ? 'primary' : ''" :plain="viewMode === 'fit'" :disabled="!drawable" @click="fitWidth">适应宽度</el-button>
      <el-button size="small" :type="viewMode === 'comfortable' ? 'primary' : ''" :plain="viewMode === 'comfortable'" :disabled="!drawable" @click="viewMode = 'comfortable'; zoom = 1">舒适展开</el-button>
      <el-select v-model="zoom" aria-label="A 图缩放" size="small" style="width: 95px">
        <el-option v-for="value in [0.75, 1, 1.25, 1.5]" :key="value" :value="value" :label="`${value * 100}%`" />
      </el-select>
      <el-button size="small" :loading="exporting" :disabled="loading" @click="onExport('png')">导出 PNG</el-button>
      <el-button size="small" :loading="exporting" :disabled="loading" @click="onExport('svg')">导出 SVG</el-button>
    </div>
    <div v-if="spec" class="wt-count">当前展示 {{ spec.row_count }} 项任务 · {{ viewMode === 'comfortable' ? '舒适展开，可横向滚动' : '适应窗口，字号保持原大小' }} · 缩放 {{ Math.round(zoom * 100) }}%<span v-if="spec.today.visible === false"> · 今天在计划范围之外</span></div>

    <!-- 版面（每一行、每个框的 x/y/w/h）由服务端 wbs_timeline 算，这里只负责画。
         前端再排一次的话，同一份 WBS 在页面上和导出的 PNG 里框的位置不一样，
         而两边单独看都正常（见 CLAUDE.md「WBS · 导出与调试框图」）。 -->
    <div v-if="drawable" ref="viewportRef" class="wt-scroll" tabindex="0" role="region" aria-label="A 图完整内容">
      <svg class="wt-sticky-axis" :viewBox="`0 0 ${spec.width} ${spec.top}`"
           :width="spec.width * zoom" :height="spec.top * zoom" :style="{ marginBottom: -spec.top * zoom + 'px' }">
        <rect x="0" y="0" :width="spec.width" :height="spec.top" fill="#fff" />
        <line v-for="(l, i) in spec.lines" :key="i" :x1="l.x1" :y1="l.y1" :x2="l.x2" :y2="l.y2" :stroke="l.color" :stroke-width="l.w" />
        <text v-for="(t, i) in spec.ticks" :key="i" :x="t.label_x" :y="spec.top - 20" font-size="11" fill="#808080">{{ t.label }}</text>
        <g v-if="spec.today.visible !== false">
          <rect :x="spec.today.pill_x" :y="spec.today.pill_y" :width="spec.today.pill_w" :height="spec.today.pill_h" :rx="spec.today.pill_h / 2" :fill="spec.today.color" />
          <text :x="spec.today.x" :y="spec.today.text_y" :font-size="spec.today.pill_px" font-weight="700" text-anchor="middle" fill="#fff">{{ spec.today.label }}</text>
        </g>
      </svg>
      <!-- 画笔一律写成**元素属性**，不写在 <style scoped> 里：scoped CSS 靠 data-v
           属性挂在页面 DOM 上，XMLSerializer 序列化出去的那份带不走它，表现是
           「页面上好好的，导出来全变成黑的默认色」 -->
      <svg ref="svgRef" :viewBox="`0 0 ${spec.width} ${spec.height}`"
           :width="spec.width * zoom" :height="spec.height * zoom" class="wt-svg">
        <defs>
          <marker id="wt-arrow" viewBox="0 0 10 10" refX="9" refY="5"
                  markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" fill="#606266" />
          </marker>
        </defs>
        <!-- bands 保留为空数组以兼容旧版版面协议。 -->
        <rect v-for="(b, i) in spec.bands" :key="'z' + i"
              :x="b.x" :y="b.y" :width="b.w" :height="b.h" :fill="b.fill" />

        <line v-for="(g, i) in spec.grid" :key="'g' + i"
              :x1="g.x" :y1="g.y1" :x2="g.x" :y2="g.y2" :stroke="g.color" stroke-width="1" />
        <line v-for="(l, i) in spec.lines" :key="'l' + i"
              :x1="l.x1" :y1="l.y1" :x2="l.x2" :y2="l.y2" :stroke="l.color" :stroke-width="l.w" />
        <text v-for="(t, i) in spec.ticks" :key="'t' + i"
              :x="t.label_x" :y="spec.top - 20" font-size="11" fill="#808080">{{ t.label }}</text>

        <!-- 框按行的顺序画：父框先画、子框压在上面，这就是「框里套框」看得见的原因 -->
        <g v-for="(b, i) in spec.boxes" :key="'b' + i" class="wt-task-box" :data-code="b.code">
          <rect :x="b.x" :y="b.y" :width="b.w" :height="b.h" :rx="b.rx"
                :fill="b.fill" :stroke="b.stroke" :stroke-width="b.stroke_w">
            <title>{{ b.tip }}</title>
          </rect>
          <template v-if="b.bar">
            <rect :x="b.bar.x" :y="b.bar.y" :width="b.bar.track_w" :height="b.bar.h"
                  rx="1.2" :fill="b.bar.track" />
            <rect v-if="b.bar.w > 0.5" :x="b.bar.x" :y="b.bar.y" :width="b.bar.w"
                  :height="b.bar.h" rx="1.2" :fill="b.bar.fill" />
          </template>
          <text :x="b.label_x" :y="b.label_y" :font-size="b.label_px"
                :font-weight="b.label_bold ? 700 : 400" :fill="b.label_color">{{ b.label }}</text>
          <text v-if="b.meta" :x="b.meta_x" :y="b.meta_y" :font-size="b.meta_px"
                :fill="b.meta_color">{{ b.meta }}</text>
        </g>

        <!-- 依赖线压在父级底色上；折线路由避开框内文字，只在终点接触任务框。 -->
        <polyline v-for="(a, i) in spec.arrows" :key="'a' + i" class="wt-dependency"
                  :points="a.points.map(p => p.join(',')).join(' ')" fill="none"
                  :stroke="a.color" stroke-width="1.5" :marker-end="spec.arrowheads ? 'url(#wt-arrow)' : undefined" />

        <!-- 今天：整张图唯一一处红 -->
        <g v-if="spec.today.visible !== false">
          <line :x1="spec.today.x" :y1="spec.today.y1" :x2="spec.today.x" :y2="spec.today.y2"
                :stroke="spec.today.color" stroke-width="1.5" />
          <rect :x="spec.today.pill_x" :y="spec.today.pill_y" :width="spec.today.pill_w"
                :height="spec.today.pill_h" :rx="spec.today.pill_h / 2" :fill="spec.today.color" />
          <text :x="spec.today.x" :y="spec.today.text_y" :font-size="spec.today.pill_px"
                font-weight="700" text-anchor="middle" fill="#FFFFFF">{{ spec.today.label }}</text>
        </g>

        <!-- 图例与底注画进图里：导出的那张图经常被单独截进别的材料，
             落单的一张没有说明就找不回出处（这张图刻意不画标题，出处写在底注第一行） -->
        <g v-for="(lg, i) in spec.legend" :key="'lg' + i">
          <rect :x="lg.x" :y="spec.legend_y" :width="spec.legend_px" :height="spec.legend_px"
                :fill="lg.fill" :stroke="lg.stroke || '#BFBFBF'"
                :stroke-width="lg.stroke ? 2 : 1" />
          <text :x="lg.x + spec.legend_px + 5" :y="spec.legend_y + spec.legend_px - 1"
                :font-size="spec.legend_px" fill="#262626">{{ lg.label }}</text>
        </g>
        <text v-for="(l, i) in spec.note_lines" :key="'n' + i" :x="spec.pad"
              :y="spec.note_y + i * spec.legend_px * 1.6"
              :font-size="spec.legend_px" fill="#808080">{{ l }}</text>
      </svg>
    </div>

    <el-empty v-else-if="spec" description="这份 WBS 还没有任何工作包，A 图是空的" />

    <!-- 被折叠 / 排不上时间轴 / 没画进去的条数要如实摆出来：
         只筛不报的表现是「这行怎么不在图上」 -->
    <div v-if="warnText" class="wt-note">{{ warnText }}</div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { apiError, downloadBlob, wbsApi } from '../api'
import { serializeSvg, stamp, svgBlob, svgToPngBlob } from '../utils/svgExport'

const props = defineProps({
  planId: { type: [String, Number], required: true },
  maxDepth: { type: [String, Number], default: null },
  dependencyMode: { type: String, default: 'arrows' },
  depthOptions: { type: Array, default: () => [{ value: 0 }] },
  fullscreen: { type: Boolean, default: false },
})
const emit = defineEmits(['update:dependencyMode', 'update:maxDepth', 'view-change'])

const spec = ref(null)
const loading = ref(false)
const exporting = ref(false)
const svgRef = ref(null)
const viewportRef = ref(null)
const zoom = ref(1)
const viewMode = ref('comfortable')
const wrapRef = ref(null)
const availableWidth = ref(null)
let observer
let resizeTimer
onMounted(() => {
  observer = new ResizeObserver(([entry]) => {
    const width = Math.min(16000, Math.max(320, Math.floor(viewportRef.value?.clientWidth || entry.contentRect.width)))
    if (!entry.contentRect.width || width === availableWidth.value) return
    clearTimeout(resizeTimer)
    if (availableWidth.value === null) availableWidth.value = width
    else resizeTimer = setTimeout(() => { availableWidth.value = width }, 120)
  })
  observer.observe(wrapRef.value)
  if (viewportRef.value) observer.observe(viewportRef.value)
})
watch(viewportRef, (element, previous) => {
  if (previous) observer?.unobserve(previous)
  if (element) observer?.observe(element)
})
onBeforeUnmount(() => { observer?.disconnect(); clearTimeout(resizeTimer); loadVersion++ })
const viewOptions = computed(() => ({
  ...(availableWidth.value ? { viewport_width: availableWidth.value } : {}),
  fit_width: viewMode.value === 'fit',
}))
function fitWidth() {
  viewMode.value = 'fit'
  zoom.value = 1
}

const drawable = computed(() => (spec.value?.row_count || 0) > 0)
const warnText = computed(() => {
  const s = spec.value
  if (!s) return ''
  const p = []
  if (s.undated) p.push(`有 ${s.undated} 行没填计划完成日，已放在时间轴起点并在框内标明。`)
  if (s.folded) p.push(`只画到第 ${s.max_depth} 层，另有 ${s.folded} 行折在上级框里（名字后面的 +N）；它们的工期仍然算在上级框的汇总里。`)
  if (s.skipped) p.push(`有 ${s.skipped} 行的上级结构不完整，无法放入阶段，请检查任务层级。`)
  return p.join(' ')
})

let loadVersion = 0
async function load() {
  const version = ++loadVersion
  if (!props.planId) return
  emit('view-change', { ...viewOptions.value })
  loading.value = true
  try {
    const { data } = await wbsApi.timeline(props.planId, props.maxDepth, props.dependencyMode, viewOptions.value)
    if (version === loadVersion) spec.value = data
  } catch (e) {
    if (version === loadVersion) { spec.value = null; ElMessage.error(apiError(e, '加载 A 图失败')) }
  } finally {
    if (version === loadVersion) loading.value = false
  }
}
watch(() => [props.planId, props.maxDepth, props.dependencyMode, availableWidth.value, viewMode.value], load, { immediate: true })
defineExpose({ reload: load })

async function onExport(kind) {
  if (!drawable.value) { ElMessage.warning('图上还没有可导出的内容'); return }
  exporting.value = true
  const base = `wbs-a-${stamp()}`
  try {
    const xml = serializeSvg(svgRef.value, spec.value.width, spec.value.height)
    if (!xml) throw new Error('图还没画出来')
    if (kind === 'svg') {
      downloadBlob(svgBlob(xml), `${base}.svg`)
      ElMessage.success('已导出 SVG')
      return
    }
    downloadBlob(await svgToPngBlob(xml, spec.value.width, spec.value.height), `${base}.png`)
    ElMessage.success('已导出 PNG')
  } catch (e) {
    ElMessage.error(e?.message || '导出失败')
  } finally {
    exporting.value = false
  }
}
</script>

<style scoped>
.wt-wrap { background: #fff; }
.wt-bar { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; flex-wrap: wrap; }
.wt-hint { color: #909399; font-size: 12px; line-height: 1.6; flex: 1 1 300px; }
.wt-late { color: #F56C6C; }
.wt-grow { flex: 1 1 auto; }
/* 图比屏幕宽是常态，让它自己横向滚，别让整页跟着横向滚 */
.wt-scroll { overflow: auto; max-height: 64vh; border: 1px solid #ebeef5; border-radius: 6px; }
.wt-fullscreen { display: flex; flex-direction: column; flex: 1; min-width: 0; min-height: 0; }
.wt-fullscreen .wt-scroll { flex: 1; min-height: 0; max-height: none; }
.wt-fullscreen > .wt-bar,
.wt-fullscreen > .wt-count,
.wt-fullscreen > .wt-note { flex-shrink: 0; }
.wt-svg { display: block; max-width: none; flex-shrink: 0; }
.wt-sticky-axis { display: block; position: sticky; top: 0; z-index: 2; max-width: none; }
.wt-count { color: #909399; font-size: 12px; margin-bottom: 6px; }
.wt-note { margin-top: 8px; background: #fdf6ec; border-left: 3px solid #E6A23C;
  border-radius: 3px; padding: 6px 10px; color: #8a6d3b; font-size: 12px; line-height: 1.7; }
</style>
