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
