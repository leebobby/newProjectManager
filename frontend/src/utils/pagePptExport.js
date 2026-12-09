import { nextTick, onBeforeUnmount, onMounted } from 'vue'
import { reportApi, downloadBlob } from '../api'

export const settlePage = async () => {
  await nextTick()
  await document.fonts.ready
  await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
}
export async function waitFor(test, message = '页面加载超时') {
  for (let i = 0; i < 200; i++) {
    if (test()) return
    await new Promise(resolve => setTimeout(resolve, 100))
  }
  throw new Error(message)
}
export function usePagePpt(handler) {
  onMounted(() => { window.capturePagePpt = handler })
  onBeforeUnmount(() => { if (window.capturePagePpt === handler) delete window.capturePagePpt })
}
function hex(color, fallback = '#303133') {
  if (typeof color !== 'string') return fallback
  if (!color || color === 'none' || color === 'transparent') return fallback
  if (/^#[0-9a-f]{6}$/i.test(color)) return color
  if (/^#[0-9a-f]{3}$/i.test(color)) return '#' + [...color.slice(1)].map(c => c + c).join('')
  const rgb = color.match(/rgba?\(([^)]+)\)/)
  if (!rgb) return fallback
  const values = rgb[1].split(',').map(Number)
  if (values.length > 3 && values[3] === 0) return fallback
  return '#' + values.slice(0, 3).map(n => Math.round(n).toString(16).padStart(2, '0')).join('')
}
export async function captureSvg(element, title) {
  const { width, height } = element.viewBox.baseVal
  const primitives = []
  const gradient = element.querySelector('linearGradient')
  const stops = gradient ? Array.from(gradient.querySelectorAll('stop')) : []
  const boundary = stops.length > 2 ? parseFloat(stops[1].getAttribute('offset')) / 100 * width : width
  const past = hex(stops[0]?.getAttribute('stop-color'), '#999999')
  const future = hex(stops.at(-1)?.getAttribute('stop-color'), '#000000')
  const paint = (value, x) => value?.startsWith('url(') ? (x < boundary ? past : future) : (value && value !== 'none' ? hex(value) : null)
  for (const node of element.querySelectorAll('line,path,polygon,rect,text')) {
    if (node.closest('defs')) continue
    const kind = node.tagName.toLowerCase(), style = getComputedStyle(node)
    const common = { strokeWidth: parseFloat(node.getAttribute('stroke-width') || style.strokeWidth) || 1,
      dash: !!node.getAttribute('stroke-dasharray') }
    if (kind === 'text') {
      const clone = node.cloneNode(true)
      clone.querySelectorAll('title').forEach(n => n.remove())
      const box = node.getBBox(), fontSize = parseFloat(style.fontSize) || 12
      primitives.push({ kind, x: box.x, y: box.y, w: box.width + fontSize * .5, h: box.height * 1.3,
        text: clone.textContent.trim(), fontSize, bold: parseInt(style.fontWeight) >= 600, fill: hex(style.fill) })
    } else if (kind === 'rect') {
      primitives.push({ kind, x: node.x.baseVal.value, y: node.y.baseVal.value,
        w: node.width.baseVal.value, h: node.height.baseVal.value, round: !!node.rx.baseVal.value,
        fill: paint(style.fill, node.x.baseVal.value), stroke: paint(style.stroke, node.x.baseVal.value), ...common })
    } else if (kind === 'polygon') {
      const points = Array.from(node.points, p => [p.x, p.y])
      primitives.push({ kind, points, fill: paint(style.fill, points[0][0]), stroke: paint(style.stroke, points[0][0]), ...common })
    } else {
      const points = kind === 'line'
        ? [[node.x1.baseVal.value, node.y1.baseVal.value], [node.x2.baseVal.value, node.y2.baseVal.value]]
        : Array.from({ length: 129 }, (_, i) => { const p = node.getPointAtLength(node.getTotalLength() * i / 128); return [p.x, p.y] })
      const expanded = [points[0]]
      for (let i = 1; i < points.length; i++) {
        const a = points[i - 1], b = points[i]
        if ((a[0] - boundary) * (b[0] - boundary) < 0) {
          const t = (boundary - a[0]) / (b[0] - a[0])
          expanded.push([boundary, a[1] + t * (b[1] - a[1])])
        }
        expanded.push(b)
      }
      let segment = [], color
      for (let i = 1; i < expanded.length; i++) {
        const a = expanded[i - 1], b = expanded[i]
        const next = paint(node.getAttribute('stroke') || style.stroke, (a[0] + b[0]) / 2)
        if (color !== next && segment.length) { primitives.push({ kind: 'polyline', points: segment, stroke: color, ...common }); segment = [] }
        color = next
        if (!segment.length) segment.push(a)
        segment.push(b)
      }
      if (segment.length) primitives.push({ kind: 'polyline', points: segment, stroke: color, ...common })
    }
  }
  const clone = element.cloneNode(true)
  clone.removeAttribute('style')
  clone.setAttribute('width', width)
  clone.setAttribute('height', height)
  return { title, width, height, elements: [{ kind: 'vector', x: 0, y: 0, w: width, h: height, primitives }],
    previewSvg: new XMLSerializer().serializeToString(clone) }
}
const RULES = `
[data-ppt-capture] {font-family:"Microsoft YaHei","微软雅黑",sans-serif!important; background:white!important;max-width:none!important;}
[data-ppt-capture] .el-scrollbar__wrap,[data-ppt-capture] .el-scrollbar__view,
[data-ppt-capture] .el-table__body-wrapper {max-height:none!important;height:auto!important;overflow:visible!important;}
[data-ppt-capture] .cell,[data-ppt-capture] .cell-multiline,[data-ppt-capture] .text-cell,
[data-ppt-capture] .rich-cell {max-height:none!important;overflow:visible!important;white-space:normal!important;
-webkit-line-clamp:unset!important;display:block!important;text-overflow:clip!important;}
[data-ppt-capture] .el-scrollbar__bar,[data-ppt-capture] .el-table__column-resize-proxy {display:none!important;}
[data-ppt-capture] .el-table-fixed-column--left,[data-ppt-capture] .el-table-fixed-column--right {
position:static!important;left:auto!important;right:auto!important;box-shadow:none!important;}
`
function readable(node) {
  if (node.nodeType === Node.TEXT_NODE) return node.textContent
  if (!(node instanceof Element)) return ''
  if (node.matches('svg,script,style,.edit-link,.el-loading-mask,.el-scrollbar__bar,button:not(.light-btn)')) return ''
  const style = getComputedStyle(node)
  if (style.display === 'none' || style.visibility === 'hidden') return ''
  if (node.classList.contains('cl-box')) return node.classList.contains('checked') ? '[已闭环] ' : ''
  if (node.tagName === 'BR') return '\n'
  const block = /^(DIV|P|LI|SECTION)$/.test(node.tagName)
  const text = Array.from(node.childNodes, readable).join('')
  return (block ? '\n' : '') + (node.tagName === 'LI' ? '• ' : '') + text + (block ? '\n' : node.classList.contains('el-tag') ? ' ' : '')
}
function textOf(node) { return readable(node).replace(/[ \t]+\n/g, '\n').replace(/\n[ \t]+/g, '\n').replace(/\n{3,}/g, '\n\n').trim() }
function cellOf(node) {
  const style = getComputedStyle(node), lamp = node.querySelector('.light-btn .dot')
  const value = { text: textOf(node), color: hex(style.color), background: hex(style.backgroundColor, '#ffffff'),
    bold: parseInt(style.fontWeight) >= 600, align: ['center', 'right'].includes(style.textAlign) ? style.textAlign : 'left' }
  if (lamp) value.color = hex(getComputedStyle(lamp).backgroundColor)
  return value
}
export async function captureElement(element, title) {
  if (!element) throw new Error('页面图表尚未加载')
  const style = document.createElement('style')
  style.textContent = RULES
  document.head.appendChild(style)
  element.setAttribute('data-ppt-capture', '')
  try {
    const tableWidths = Array.from(element.querySelectorAll('.el-table__header,.el-table__body'), table => table.scrollWidth)
    style.textContent = RULES + `[data-ppt-capture] {width:${Math.max(element.scrollWidth, element.clientWidth, ...tableWidths) + 2}px!important;}`
    await settlePage()
    const root = element.getBoundingClientRect(), elements = []
    const box = node => { const r = node.getBoundingClientRect(); return { x: Math.max(0, r.left - root.left), y: Math.max(0, r.top - root.top), w: r.width, h: r.height } }
    const tables = element.matches('.el-table') ? [element] : Array.from(element.querySelectorAll('.el-table'))
    for (const table of tables) {
      const headings = Array.from(table.querySelectorAll('.el-table__header thead tr:last-child th'))
      const indexes = headings.flatMap((head, i) => textOf(head) && textOf(head) !== '操作' ? [i] : [])
      if (!indexes.length) continue
      const rows = Array.from(table.querySelectorAll('.el-table__body > tbody > tr.el-table__row'))
        .filter(row => getComputedStyle(row).display !== 'none')
        .map(row => indexes.map(i => cellOf(row.children[i])))
      const widths = indexes.map(i => headings[i].getBoundingClientRect().width)
      elements.push({ kind: 'table', ...box(table), headers: indexes.map(i => cellOf(headings[i])), widths, rows })
    }
    const charts = element.matches('[_echarts_instance_]') ? [element] : Array.from(element.querySelectorAll('[_echarts_instance_]'))
    if (charts.length) {
      const echarts = await import('echarts')
      for (const node of charts) {
        const option = echarts.getInstanceByDom(node)?.getOption()
        if (!option?.series?.length) continue
        const categories = (option.xAxis?.[0]?.data || []).map(String)
        if (!categories.length) continue
        const series = option.series.map((s, i) => ({ name: s.name || '数量',
          data: (s.data || []).map(v => { const n = v && typeof v === 'object' ? v.value : v; return n == null || n === '-' || !Number.isFinite(Number(n)) ? null : Number(n) }),
          color: hex(s.color || s.itemStyle?.color || s.lineStyle?.color || option.color?.[i], '#4073ba') }))
        const chartType = option.series[0].type === 'line' ? 'line' : option.series.some(s => s.stack) ? 'stackedColumn' : 'column'
        elements.push({ kind: 'chart', ...box(node), categories, series, chartType, yName: option.yAxis?.[0]?.name || '' })
      }
    }
    if (!elements.length) throw new Error('当前页面没有可导出的表格或图表')
    // 说明文字与业务表格一起进入 PPT；不把按钮、编辑入口写进正文。
    let notice = ''
    if (!element.matches('.el-table,[_echarts_instance_]')) {
      const paragraphs = element.querySelectorAll('.el-alert__title,p')
      notice = Array.from(paragraphs).filter(n => !n.closest('.el-table,[_echarts_instance_]')).map(textOf).filter(Boolean).join('\n')
    }
    const firstY = Math.min(...elements.map(e => e.y))
    elements.forEach(e => { e.y -= firstY })
    return [{ title, width: element.scrollWidth, height: Math.max(...elements.map(e => e.y + e.h)), elements, notice }]
  } finally {
    element.removeAttribute('data-ppt-capture')
    style.remove()
    await settlePage()
  }
}
export async function downloadPagePpt(slides, title) {
  const response = await reportApi.editable({ title, slides })
  downloadBlob(response.data, title + '.pptx')
}
export async function captureRoute(route, options) {
  const frame = document.createElement('iframe')
  frame.title = 'PPT 导出画布'
  frame.style.cssText = 'position:fixed;left:-16000px;top:0;width:1600px;height:1000px;border:0'
  frame.src = route
  document.body.appendChild(frame)
  try {
    await waitFor(() => frame.contentWindow?.capturePagePpt, '页面导出入口加载超时')
    return await frame.contentWindow.capturePagePpt(options)
  } finally { frame.remove() }
}
