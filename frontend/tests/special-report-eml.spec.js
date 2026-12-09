import fs from 'node:fs/promises'
import { expect, test } from '@playwright/test'

test('专项周报真实下载保留中文主题、HTML 表格与原始邮件字节', async ({ page }, testInfo) => {
  test.setTimeout(60000)
  page.setDefaultTimeout(12000)
  const login = await page.request.post('/api/auth/login', { data: { username: 'admin', password: 'admin123' } })
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  const created = await page.request.post('/api/specials', { headers, data: {
    name: '开发验证专项周报-' + Date.now(), owner: '周报测试责任人', email_to: 'reader@example.invalid',
  } })
  expect(created.ok()).toBeTruthy()
  const special = await created.json()
  const current = await (await page.request.get(`/api/specials/${special.id}`, { headers })).json()
  const saved = await page.request.put(`/api/specials/${special.id}/content`, { headers, data: {
    version: current.content.version, goal: '<p><b>中文加粗目标</b>：完成稳定性验证</p><ul><li>覆盖边界场景</li></ul>',
    progress_summary: '<p><span style="color:#ff0000">待复核的现场进展</span></p>',
  } })
  expect(saved.ok(), await saved.text()).toBeTruthy()
  await page.request.post(`/api/specials/${special.id}/risks`, { headers, data: {
    content: '现场风险与措施', progress: '已协调备用验证资源', owner: '风险测试责任人', planned_close_date: '2026-12-18',
  } })
  try {
    await page.goto('/login')
    await page.getByPlaceholder('用户名').fill('admin')
    await page.getByPlaceholder('密码').fill('admin123')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await expect(page.locator('.el-main')).toBeVisible()
    await page.goto(`/specials/${special.id}`)
    await page.getByRole('button', { name: '发周报', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: '专项周报草稿', exact: true })
    await expect(dialog.getByRole('textbox', { name: '主送', exact: true })).toHaveValue('reader@example.invalid')
    await dialog.getByRole('textbox', { name: '主题', exact: true }).fill('【专项周报】中文与格式验证')
    const responseWait = page.waitForResponse(r => r.url().endsWith(`/api/specials/${special.id}/report.eml`))
    const downloadWait = page.waitForEvent('download')
    await dialog.getByRole('button', { name: '下载 .eml', exact: true }).click()
    const response = await responseWait
    expect(response.ok()).toBeTruthy()
    const raw = await response.body()
    const download = await downloadWait
    expect(download.suggestedFilename()).toMatch(/\.eml$/)
    const path = testInfo.outputPath('中文专项周报.eml')
    await download.saveAs(path)
    expect((await fs.readFile(path)).equals(raw)).toBeTruthy()
    expect(raw.every(b => b < 128)).toBeTruthy()
    const text = raw.toString('ascii')
    expect(text.replaceAll('\r\n', '')).not.toContain('\n')
    expect(text).toContain('X-Unsent: 1')
    expect(text.match(/Content-Transfer-Encoding: base64/g)).toHaveLength(2)
    const boundary = text.match(/boundary="([^"]+)"/)[1]
    const htmlPart = text.split('--' + boundary).find(p => p.includes('Content-Type: text/html'))
    const html = Buffer.from(htmlPart.split('\r\n\r\n')[1].trim(), 'base64').toString('utf8')
    expect(html).toContain('<b>中文加粗目标</b>')
    expect(html).toContain('现场风险与措施')
    expect(html).toContain('<table border="1"')
    expect(html).not.toContain('�')
    await fs.writeFile(testInfo.outputPath('周报HTML.html'), html, 'utf8')
  } finally {
    await page.request.delete(`/api/specials/${special.id}`, { headers })
  }
})
