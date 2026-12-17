import { test, expect } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

test('mobile website: paste, check, save once, share with roommate', async ({ page }) => {
  const origin = 'http://127.0.0.1:18766'
  const users = ['a@bupt.edu.cn', 'b@bupt.edu.cn']
  await page.setViewportSize({ width: 390, height: 845 })
  await page.goto(origin)
  async function login(email) {
    await page.getByRole('button', { name: '邮箱登录' }).click()
    await page.getByLabel('邮箱地址').fill(email)
    await page.getByRole('button', { name: '发送验证码' }).click()
    await expect(page.getByLabel('验证码')).toBeVisible()
    const code = readFileSync(resolve('..', process.env.BP_TEST_DB, 'local', 'test-mail'), 'utf8')
    await page.getByLabel('验证码').fill(code)
    await page.getByRole('button', { name: '登录并继续' }).click()
    await expect(page.locator('.level')).toBeVisible()
  }
  await login(users[0])
  await expect(page.locator('body')).not.toContainText('采集器')
  await page.getByText('查询并记录电量').click()
  await expect(page.getByText('打开学校查电页')).toHaveAttribute(
    'href',
    'https://app.bupt.edu.cn/buptdf/wap/default/chong',
  )
  const stamp = new Date(Date.now() + 28800000).toISOString().slice(0, 19).replace('T', ' ')
  const text =
    '校区\n西土城\n公寓\n学五楼\n楼层\n3楼\n宿舍\n5-306\n查询\n更新时间:\n' +
    stamp +
    '\n剩余电量:\n7.16度\n管理员联系电话: 00000\n剩余赠送电量:\n31度'
  const paste = async (value) =>
    page.getByLabel(/粘贴查电结果/).evaluate((el, v) => {
      const clipboardData = new DataTransfer()
      clipboardData.setData('text/plain', v)
      el.dispatchEvent(new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }))
    }, value)
  await paste(text.replace('5-306', '5-307'))
  await expect(page.getByText(/结果与绑定宿舍不一致/)).toBeVisible()
  await paste(text)
  await expect(page.getByLabel('剩余电量（度）')).toHaveValue('7.16')
  const request = page.waitForRequest((r) => r.url().endsWith('/api/manual'))
  await page.getByRole('button', { name: '保存读数' }).click()
  expect((await request).postDataJSON()).toEqual({
    remaining: 7.16,
    observed: Date.parse(stamp.replace(' ', 'T') + '+08:00') / 1000,
  })
  await expect(page.locator('.level')).toContainText('7.16')
  await page.getByRole('button', { name: '我的账户' }).click()
  await page.getByText('退出登录').click()
  await login(users[1])
  await expect(page.locator('.level')).toContainText('7.16')
  await page.getByRole('button', { name: '站内消息', exact: true }).click()
  await expect(page.getByText('宿舍电量偏低', { exact: true })).toBeVisible()
})

test('guest lookup is private and has no old login gate', async ({ page }) => {
  const posts = []
  page.on('request', (r) => {
    if (r.method() === 'POST') posts.push(r.url())
  })
  await page.goto('http://127.0.0.1:18767')
  await expect(page.getByRole('heading', { name: '宿舍电量查询' })).toBeVisible()
  await expect(page.getByRole('link', { name: '去学校查电' })).toHaveAttribute(
    'href',
    'https://app.bupt.edu.cn/buptdf/wap/default/chong',
  )
  await expect(page.locator('body')).not.toContainText('访问码')
  await expect(page.getByText('邮箱登录')).toHaveCount(0)
  await expect(page.getByText(/订阅暂未开放/)).toBeVisible()
  for (const width of [1200, 390, 320]) {
    await page.setViewportSize({ width, height: 850 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    if (process.env.BP_SHOTS)
      await page.screenshot({
        path: resolve(process.env.BP_SHOTS, 'guest-' + width + '.png'),
        fullPage: true,
      })
  }
  await page.getByLabel('粘贴查电结果').evaluate((el) => {
    const clipboardData = new DataTransfer()
    clipboardData.setData('text/plain', '更新时间: 2026-01-01 08:05:00 剩余电量: 7.20度 剩余赠送电量: 30度')
    el.dispatchEvent(new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }))
  })
  await expect(page.getByText('7.2', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '沙河' }).click()
  await expect(page.getByText('7.2', { exact: true })).toHaveCount(0)
  await expect(page.getByText('查看学校用电指南')).toBeVisible()
  expect(posts).toEqual([])
})
