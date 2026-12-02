import fs from 'node:fs/promises'
import { expect, test } from '@playwright/test'

test('时间轴直接显示发布日期，悬停按版本与构建展示合入需求，导出保留日期', async ({ page }, testInfo) => {
  test.setTimeout(120000)
  await page.clock.setFixedTime(new Date('2026-12-02T12:00:00+08:00'))
  const login = await page.request.post('/api/auth/login', { data: { username: 'admin', password: 'admin123' } })
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  const created = []
  async function post(path, data) {
    const r = await page.request.post('/api' + path, { headers, data }); expect(r.ok(), await r.text()).toBeTruthy()
    const row = await r.json(); created.push([path, row.id]); return row
  }
  const key = String(Date.now())
  try {
    const project = await post('/roadmap/projects', { name: '悬停日期-' + key })
    const major = await post('/major-versions', { project_id: project.id, version_no: 'DATE-' + key, range_start: '2026-01-01' })
    const release = await post('/release-versions', { major_version_id: major.id, version_no: 'R-' + key, planned_date: '2026-03-01', actual_release_date: '2026-04-02' })
    const planned = await post('/release-versions', { major_version_id: major.id, version_no: 'PLAN-' + key, planned_date: '2027-02-10' })
    const build = await post('/iteration-versions', { release_version_id: release.id, version_no: 'B-' + key, planned_date: '2026-03-01', actual_release_date: '2026-03-03' })
    const iteration = (await (await page.request.get('/api/annual-iterations?year=2072', { headers })).json())[0]
    for (let i = 0; i < 10; i++) await post('/iteration-product-requirements', { iteration_id: iteration.id, title: '产品-' + i + '-' + key, target_version_id: build.id })
    await post('/iteration-requirements', { iteration_id: iteration.id, title: '领域-' + key, ar_no: 'AR-' + key, target_version_id: build.id })
    await post('/iteration-requirements', { iteration_id: iteration.id, title: '已变更-' + key, progress_coding: '已变更', target_version_id: build.id })
    await page.goto('/login'); await page.getByPlaceholder('用户名').fill('admin'); await page.getByPlaceholder('密码').fill('admin123')
    await page.getByRole('button', { name: '登录', exact: true }).click(); await expect(page.locator('.el-main')).toBeVisible()
    await page.goto('/versions'); await page.getByRole('tab', { name: project.name, exact: true }).click()
    const chart = page.locator('.vt-wrap')
    const node = chart.locator('.vt-version-node').filter({ hasText: release.version_no })
    await expect(node.locator('.vt-node-date')).toHaveText('2026-04-02')
    await expect(chart.locator('.vt-version-node').filter({ hasText: planned.version_no }).locator('.vt-node-date')).toHaveText('2027-02-10')
    const geometry = await chart.locator('.vt-version-node').evaluateAll(nodes => nodes.map(node => {
      const marker = node.querySelector('.vt-node-marker'), label = node.querySelector('.vt-node-label'), date = node.querySelector('.vt-node-date')
      const point = marker.getBoundingClientRect()
      return { triangle: marker.tagName.toLowerCase() === 'polygon' && marker.points.length === 3,
        nameAbove: label.getBoundingClientRect().bottom < point.top,
        dateBelow: date.getBoundingClientRect().top > point.bottom,
        text: date.textContent.trim(), color: marker.getAttribute('fill') }
    }))
    expect(geometry.every(n => n.triangle && n.nameAbove && n.dateBelow && /^\d{4}-\d{2}-\d{2}$/.test(n.text))).toBeTruthy()
    expect(geometry.find(n => n.text === '2026-04-02').color).toBe('#999999')
    expect(geometry.find(n => n.text === '2027-02-10').color).toBe('#000000')
    expect(await chart.locator('.vt-svg circle').count()).toBe(0)
    const gradient = chart.locator('linearGradient')
    await expect(gradient.locator('stop').nth(1)).toHaveAttribute('stop-color', '#999999')
    await expect(gradient.locator('stop').nth(2)).toHaveAttribute('stop-color', '#000000')
    await expect(gradient.locator('stop').nth(1)).toHaveAttribute('offset', await gradient.locator('stop').nth(2).getAttribute('offset'))
    await node.locator('.vt-node-marker').hover()
    const popup = page.locator('.version-req-popover:visible')
    await expect(popup.getByRole('tab', { name: '产品需求 (10)', exact: true })).toBeVisible()
    await popup.hover()
    await expect(popup).toContainText('产品-0-' + key)
    await popup.getByRole('button', { name: 'Go to next page' }).click()
    await expect(popup).toContainText('产品-9-' + key)
    await popup.getByRole('tab', { name: '领域需求 (1)', exact: true }).click()
    await expect(popup).toContainText('领域-' + key)
    await expect(popup).toContainText('另有 1 条已变更需求')
    await chart.getByText('时间范围', { exact: true }).hover()
    await expect(popup).not.toBeVisible()
    let openSlow, markStarted
    const gate = new Promise(resolve => { openSlow = resolve })
    const started = new Promise(resolve => { markStarted = resolve })
    await page.route('**/api/version-requirements?**', async route => {
      const params = new URL(route.request().url()).searchParams
      if (params.get('version_id') === String(release.id)) {
        markStarted(); await gate
        await route.fulfill({ json: { version_no: release.version_no,
          products: [{ id: 999, title: '过期响应不应展示' }], domains: [], changed: { products: 0, domains: 0 } } })
      } else await route.continue()
    })
    await node.locator('.vt-node-marker').hover(); await started
    await chart.locator('.vt-version-node').filter({ hasText: planned.version_no }).locator('.vt-node-marker').hover()
    await expect(popup).toContainText(planned.version_no)
    await expect(popup).toContainText('该版本暂无关联需求')
    const oldFinished = page.waitForResponse(r => r.url().includes('/api/version-requirements?') && new URL(r.url()).searchParams.get('version_id') === String(release.id))
    openSlow(); await oldFinished
    await expect(popup).not.toContainText('过期响应不应展示')
    await page.unroute('**/api/version-requirements?**')
    await chart.getByText('时间范围', { exact: true }).hover()
    await chart.locator('.el-select').nth(1).click(); await page.getByRole('option', { name: '迭代版本（B 版）', exact: true }).click()
    const buildNode = chart.locator('.vt-version-node').filter({ hasText: build.version_no })
    await expect(buildNode.locator('.vt-node-date')).toHaveText('2026-03-03')
    await expect(chart.locator('.vt-lane-arrow')).toHaveAttribute('fill', '#999999')
    let fail = true
    await page.route('**/api/version-requirements?**', async route => {
      if (fail) await route.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"故障测试"}' })
      else await route.continue()
    })
    await buildNode.locator('.vt-node-marker').hover(); await expect(popup).toContainText('HTTP 500')
    fail = false; await popup.getByRole('button', { name: '重试', exact: true }).click()
    await expect(popup.getByRole('tab', { name: '产品需求 (10)', exact: true })).toBeVisible()
    await chart.getByText('时间范围', { exact: true }).hover()
    const downloading = page.waitForEvent('download')
    await chart.getByRole('button', { name: '导出图', exact: true }).click()
    await page.getByRole('menuitem', { name: 'SVG 矢量图（放大不糊）', exact: true }).click()
    const path = testInfo.outputPath('date-requirements.svg'); await (await downloading).saveAs(path)
    expect(await fs.readFile(path, 'utf8')).toContain('2026-03-03')
    await chart.screenshot({ path: testInfo.outputPath('date-requirements.png'), animations: 'disabled' })
  } finally {
    for (const [path, id] of created.reverse()) await page.request.delete('/api' + path + '/' + id, { headers })
  }
})
