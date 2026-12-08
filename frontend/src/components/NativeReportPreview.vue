<template>
  <div class="native-report-preview">
    <p v-if="page.notice" class="notice">{{ page.notice }}</p>
    <div v-if="page.previewSvg" class="version-vector" v-html="page.previewSvg" />
    <div v-for="(element, index) in page.elements.filter(e => e.kind !== 'vector')" :key="index" class="native-element">
      <table v-if="element.kind === 'table'" class="native-table">
        <colgroup><col v-for="(width, col) in element.widths" :key="col" :style="{ width: width / element.widths.reduce((a, b) => a + b, 0) * 100 + '%' }" /></colgroup>
        <thead><tr><th v-for="(cell, col) in element.headers" :key="col" :style="cellStyle(cell)">{{ cell.text }}</th></tr></thead>
        <tbody>
          <tr v-for="(row, rowIndex) in element.rows" :key="rowIndex"><td v-for="(cell, col) in row" :key="col" :style="cellStyle(cell)">{{ cell.text }}</td></tr>
          <tr v-if="!element.rows.length"><td :colspan="element.headers.length">当前范围暂无记录</td></tr>
        </tbody>
      </table>
      <div v-else-if="element.kind === 'chart'" :ref="node => chartNodes[index] = node" class="native-chart" />
    </div>
  </div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, watch } from 'vue'
import * as echarts from 'echarts'
const props = defineProps({ page: { type: Object, required: true } })
const chartNodes = {}, charts = []
const cellStyle = cell => ({ fontWeight: cell.bold ? 'bold' : '', textAlign: cell.align })
function dispose() { charts.splice(0).forEach(chart => chart.dispose()) }
async function render() {
  dispose()
  await nextTick()
  props.page.elements.filter(e => e.kind !== 'vector').forEach((element, index) => {
    if (element.kind !== 'chart' || !chartNodes[index]) return
    const chart = echarts.init(chartNodes[index])
    chart.setOption({ animation: false, legend: { type: 'scroll' }, tooltip: { trigger: 'axis' },
      grid: { top: 40, left: 55, right: 20, bottom: 45, containLabel: true },
      xAxis: { type: 'category', data: element.categories }, yAxis: { type: 'value', name: element.yName },
      series: element.series.map(s => ({ name: s.name, data: s.data, type: element.chartType === 'line' ? 'line' : 'bar',
        stack: element.chartType === 'stackedColumn' ? 'total' : undefined, color: s.color })) })
    charts.push(chart)
  })
}
onMounted(render)
watch(() => props.page, render)
onBeforeUnmount(dispose)
</script>

<style scoped>
.native-report-preview { font-family: 'Microsoft YaHei','微软雅黑',sans-serif; }
.notice { white-space: pre-wrap; padding: 12px; background: #fdf6ec; color: #8a5b15; }
.version-vector :deep(svg) { display: block; width: 100%; height: auto; }
.native-element { margin: 12px 0; }
.native-table { width: 100%; border-collapse: collapse; table-layout: fixed; font-family: 'Microsoft YaHei','微软雅黑',sans-serif; color: #000; font-size: 13px; }
.native-table th,.native-table td { border: 1px solid #000; padding: 8px; white-space: pre-wrap; overflow-wrap: anywhere; color: #000; }
.native-table th { background: #f2f2f2; }
.native-table td { background: #fff; }
.native-chart { height: 340px; width: 100%; }
</style>
