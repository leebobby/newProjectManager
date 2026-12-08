import { nextTick, onBeforeUnmount, onMounted } from 'vue'
import { toPng } from 'html-to-image'
import { reportApi, downloadBlob } from '../api'
import { svgToPngBlob } from './svgExport'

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
async function dataUrl(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.onerror = reject
    reader.readAsDataURL(blob)
  })
}
export async function captureSvg(element, title) {
  const clone = element.cloneNode(true)
  const box = element.viewBox.baseVal
  clone.setAttribute('width', box.width)
  clone.setAttribute('height', box.height)
  clone.removeAttribute('style')
  clone.style.fontFamily = 'Microsoft YaHei, 微软雅黑, sans-serif'
  const xml = new XMLSerializer().serializeToString(clone)
  return { title, png: await dataUrl(await svgToPngBlob(xml, box.width, box.height)) }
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
export async function captureElement(element, title, paginate = false) {
  if (!element) throw new Error('页面图表尚未加载')
  const style = document.createElement('style')
  style.textContent = RULES
  document.head.appendChild(style)
  element.setAttribute('data-ppt-capture', '')
  const oldWidth = element.style.width
  const rows = paginate ? Array.from(element.querySelectorAll('.el-table__body > tbody > tr.el-table__row')) : []
  const displays = rows.map(row => row.style.display)
  try {
    const tableWidths = Array.from(element.querySelectorAll('.el-table__header,.el-table__body'), table => table.scrollWidth)
    const fullWidth = Math.max(element.scrollWidth, element.clientWidth, ...tableWidths) + 2
    // Element Plus 会在布局更新时恢复组件的 width:100%，导出宽度需由临时样式固定。
    style.textContent = RULES + `[data-ppt-capture] {width:${fullWidth}px!important;}`
    await settlePage()
    const maxHeight = Math.max(420, element.scrollWidth * 0.47)
    const groups = [[]]
    let used = 0
    for (const row of rows) {
      const h = row.getBoundingClientRect().height
      if (used + h > maxHeight && groups.at(-1).length) { groups.push([]); used = 0 }
      groups.at(-1).push(row)
      used += h
    }
    const slides = []
    for (const group of groups) {
      for (const row of rows) row.style.display = group.includes(row) ? '' : 'none'
      await settlePage()
      const width = Math.ceil(element.scrollWidth), height = Math.ceil(element.scrollHeight)
      if (!width || !height) throw new Error('页面图表不可见，无法导出')
      const ratio = Math.min(2, 16000 / Math.max(width, height), Math.sqrt(24000000 / (width * height)))
      const png = await toPng(element, { width, height, pixelRatio: ratio, backgroundColor: '#ffffff',
        skipFonts: true, filter: node => !(node instanceof HTMLElement && ((node.matches('button') && !node.classList.contains('light-btn')) || node.classList.contains('edit-link') || node.classList.contains('el-loading-mask'))) })
      slides.push({ title, png })
    }
    return slides
  } finally {
    rows.forEach((row, i) => { row.style.display = displays[i] })
    element.style.width = oldWidth
    element.removeAttribute('data-ppt-capture')
    style.remove()
    await settlePage()
  }
}
export async function downloadPagePpt(slides, title) {
  const response = await reportApi.pages({ title, slides })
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
