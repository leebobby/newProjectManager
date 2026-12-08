import fs from 'node:fs/promises'
import { expect, test } from '@playwright/test'

test('汇报 PPT 按页面记录预览，选择章节后导出真实数据', async ({ page }, testInfo) => {
  test.setTimeout(90000)
  page.setDefaultTimeout(10000)
  const login = await page.request.post('/api/auth/login', { data: { username: 'admin', password: 'admin123' } })
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  const created = await page.request.post('/api/specials', { headers, data: { name: `汇报导出验证-${Date.now()}`, owner: '汇报验证负责人' } })
  expect(created.ok()).toBeTruthy()
  const special = await created.json()
  try {
    await page.goto('/login')
    await page.getByPlaceholder('用户名').fill('admin')
    await page.getByPlaceholder('密码').fill('admin123')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await expect(page.locator('.el-main')).toBeVisible()
    await page.goto('/reports')
    await expect(page.getByText('汇报 PPT', { exact: true }).last()).toBeVisible()
    for (const title of ['版本计划', '问题单状态与趋势', '客户面版本与关键问题', '领域进展']) {
      await page.locator('.report-export').getByText(title, { exact: true }).click()
      await expect(page.getByRole('checkbox', { name: title, exact: true })).not.toBeChecked()
    }
    const scope = page.locator('.el-select').filter({ has: page.getByRole('combobox', { name: '专项范围' }) })
    await scope.click()
    await page.getByRole('option', { name: special.name, exact: true }).click()
    await page.getByRole('heading', { name: '汇报 PPT', exact: true }).click()
    await page.getByRole('button', { name: '预览导出内容', exact: true }).click()
    await expect(page.locator('.preview-card img')).toHaveCount(1)
    await expect(page.locator('.preview-card img')).toHaveAttribute('src', /^data:image\/png/)
    const downloading = page.waitForEvent('download')
    await page.getByRole('button', { name: '导出汇报 PPT', exact: true }).click()
    const download = await downloading
    const path = testInfo.outputPath('report.pptx')
    await download.saveAs(path)
    expect(await download.failure()).toBeNull()
    const bytes = await fs.readFile(path)
    expect(bytes.subarray(0, 2).toString()).toBe('PK')
    await page.screenshot({ path: testInfo.outputPath('report-preview.png'), fullPage: true })
    await page.goto('/domains')
    for (const label of ['导出风险表格 PPT', '导出领域进展 PPT']) {
      const waiting = page.waitForEvent('download')
      await page.getByRole('button', { name: label, exact: true }).click()
      const file = await waiting
      expect(await file.failure()).toBeNull()
    }
  } finally {
    await page.request.delete(`/api/specials/${special.id}`, { headers })
  }
})

test('网页版本图整体导出，保留两个大版本与 B 节点', async ({ page }) => {
  test.setTimeout(90000)
  const login = await page.request.post('/api/auth/login', { data: { username: 'admin', password: 'admin123' } })
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  const post = async (path, data) => {
    const response = await page.request.post('/api' + path, { headers, data })
    expect(response.ok(), await response.text()).toBeTruthy()
    return response.json()
  }
  const project = await post('/roadmap/projects', { name: '完整版本图-' + Date.now() })
  try {
    for (let index = 1; index <= 3; index++) {
      const major = await post('/major-versions', { project_id: project.id, version_no: 'WEB-MAJOR-' + index, range_start: `2026-0${index}-01` })
      const release = await post('/release-versions', { major_version_id: major.id, version_no: 'WEB-RELEASE-' + index, planned_date: '2026-11-01' })
      await post('/iteration-versions', { release_version_id: release.id, major_version_id: major.id, version_no: 'WEB-B001-' + index, planned_date: '2026-11-02' })
    }
    await page.goto('/login')
    await page.getByPlaceholder('用户名').fill('admin')
    await page.getByPlaceholder('密码').fill('admin123')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await expect(page.locator('.el-main')).toBeVisible()
    await page.goto('/versions')
    await page.waitForFunction(() => !!window.capturePagePpt)
    const pages = await page.evaluate(id => window.capturePagePpt({ project_id: id }), project.id)
    expect(pages).toHaveLength(1)
    expect(pages[0].png).toMatch(/^data:image\/png/)
    const graph = await page.locator('svg.vt-svg').textContent()
    expect(graph).toContain('WEB-MAJOR-2')
    expect(graph).toContain('WEB-MAJOR-3')
    expect(graph).toContain('WEB-B001-2')
    expect(graph).toContain('WEB-RELEASE-3')
    expect(graph).not.toContain('WEB-MAJOR-1')
  } finally {
    await page.request.delete('/api/roadmap/projects/' + project.id, { headers })
  }
})

test('宽表导出展开全部列并恢复网页宽度', async ({ page }) => {
  test.setTimeout(60000)
  await page.goto('/login')
  await page.getByPlaceholder('用户名').fill('admin')
  await page.getByPlaceholder('密码').fill('admin123')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.locator('.el-main')).toBeVisible()
  await page.goto('/customer-status')
  await expect(page.locator('#pane-overview .el-table__body tr').first()).toBeVisible()
  const result = await page.evaluate(async () => {
    const { captureElement } = await import('/src/utils/pagePptExport.js')
    const element = document.querySelector('#pane-overview .el-table')
    const requiredWidth = element.querySelector('.el-table__header').scrollWidth
    const originalWidth = element.getBoundingClientRect().width
    const pages = await captureElement(element, '完整客户表格', true)
    const image = new Image()
    image.src = pages[0].png
    await image.decode()
    return { requiredWidth, originalWidth, imageWidth: image.naturalWidth, restoredWidth: element.getBoundingClientRect().width }
  })
  expect(result.requiredWidth).toBeGreaterThan(result.originalWidth)
  expect(result.imageWidth / 2).toBeGreaterThanOrEqual(result.requiredWidth)
  expect(result.restoredWidth).toBeCloseTo(result.originalWidth, 0)
})


test('快照明细丢失时保留真实小组汇总、趋势和其他汇报章节', async ({ page }, testInfo) => {
  test.setTimeout(90000)
  page.setDefaultTimeout(12000)
  const project = '缺失明细验证项目'
  const login = await page.request.post('/api/auth/login', { data: { username: 'admin', password: 'admin123' } })
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  const created = await page.request.post('/api/specials', { headers, data: { name: '缺失快照汇报专项-' + Date.now(), owner: '验证负责人' } })
  expect(created.ok()).toBeTruthy()
  const special = await created.json()
  let legacyPreviewCalls = 0
  await page.route('**/api/reports/preview', route => {
    legacyPreviewCalls++
    return route.fulfill({ status: 409, json: { detail: '明细不完整' } })
  })
  await page.route('**/api/reports/options', route => route.fulfill({ json: {
    version_projects: [], customers: [], specials: [{ ...special, active: true }], issue_projects: [project],
  } }))
  await page.route('**/api/issues/snapshots?**', route => route.fulfill({ json: [{ date: '2026-12-01', total: 12 }] }))
  await page.route('**/api/issues/snapshot-detail?**', route => route.fulfill({ json: {
    exists: true, project, date: '2026-12-01', total: 12, count: 0, raw: [], detail_complete: false,
    detail_warning: '快照明细文件缺失或无法读取', group_summary: [{ group: '控制组', count: 9, di: 13.1 }, { group: '视觉组', count: 3, di: null }],
  } }))
  await page.route('**/api/issues/snapshot-trend?**', route => route.fulfill({ json: {
    project, dates: ['2026-11-30', '2026-12-01'], total: [14, 12], total_di: [17, 13.1], di_missing_dates: [],
    series: [{ name: '控制组', data: [10, 9], di: [14, 13.1] }],
  } }))
  try {
    await page.goto('/login')
    await page.getByPlaceholder('用户名').fill('admin')
    await page.getByPlaceholder('密码').fill('admin123')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await expect(page.locator('.el-main')).toBeVisible()
    await page.goto('/issues?ppt_project=' + encodeURIComponent(project))
    const summary = page.locator('.snapshot-summary')
    await expect(summary).toContainText('快照明细文件缺失')
    await expect(summary).toContainText('采集记录共 12 条')
    await expect(summary.locator('.el-table__body')).toContainText('13.1')
    await expect(summary.locator('.el-table__body tr').nth(1)).toContainText('—')
    await expect(page.locator('.stat-row')).toHaveCount(0)
    await summary.screenshot({ path: testInfo.outputPath('snapshot-summary.png') })
    await page.goto('/reports')
    for (const title of ['版本计划', '客户面版本与关键问题', '领域进展']) {
      await page.locator('.report-export').getByText(title, { exact: true }).click()
      await expect(page.getByRole('checkbox', { name: title, exact: true })).not.toBeChecked()
    }
    const issueScope = page.locator('.el-select').filter({ has: page.getByRole('combobox', { name: '问题单采集项目' }) })
    await issueScope.click()
    await page.getByRole('option', { name: project, exact: true }).click()
    await page.getByRole('heading', { name: '汇报 PPT', exact: true }).click()
    const specialScope = page.locator('.el-select').filter({ has: page.getByRole('combobox', { name: '专项范围' }) })
    await specialScope.click()
    await page.getByRole('option', { name: special.name, exact: true }).click()
    await page.getByRole('heading', { name: '汇报 PPT', exact: true }).click()
    await page.getByRole('button', { name: '预览导出内容', exact: true }).click()
    await expect(page.locator('.preview-card img')).toHaveCount(4, { timeout: 30000 })
    const downloaded = page.waitForEvent('download')
    await page.getByRole('button', { name: '导出汇报 PPT', exact: true }).click()
    expect(await (await downloaded).failure()).toBeNull()
    expect(legacyPreviewCalls).toBe(0)
  } finally {
    await page.request.delete(`/api/specials/${special.id}`, { headers })
  }
})

test('业务异常与真正的后端连接失败使用不同提示', async ({ page }) => {
  await page.goto('/login')
  const messages = await page.evaluate(async () => {
    const { apiError } = await import('/src/api/index.js')
    return [apiError(new Error('没有问题单快照'), '导出失败'),
      apiError({ isAxiosError: true, code: 'ERR_NETWORK', message: 'Network Error' }, '导出失败'),
      apiError({ response: { status: 500, data: { detail: '服务异常' } } }, '导出失败')]
  })
  expect(messages[0]).toBe('导出失败：没有问题单快照')
  expect(messages[1]).toContain('连不上后端')
  expect(messages[2]).toContain('HTTP 500')
})
