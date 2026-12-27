import { test, expect } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const site = 'http://127.0.0.1:18766'
const button = (page, name) => page.getByRole('button', { name, exact: true })
const shot = async (page, name) => {
  if (process.env.BP_SHOTS)
    await page.screenshot({ path: resolve(process.env.BP_SHOTS, name + '.png'), fullPage: true })
}
async function login(page, email) {
  await page.getByLabel('邮箱地址').fill(email)
  await button(page, '发送验证码').click()
  await expect(page.getByLabel('验证码')).toBeVisible()
  const code = readFileSync(resolve('..', process.env.BP_TEST_DB, 'local', 'test-mail'), 'utf8')
  await page.getByLabel('验证码').fill(code)
  await button(page, '登录并继续').click()
  await expect(button(page, '我的账户')).toBeVisible()
}
async function choose(page, number = '306') {
  await page.getByLabel('公寓', { exact: true }).selectOption('学五楼')
  await page.getByLabel('宿舍号').fill(number)
  await expect(page.getByLabel('楼层')).toHaveValue('3')
}
test('landing on different screens and campus change clears incompatible selections', async ({ page }) => {
  await page.goto(site)
  await expect(page.getByRole('heading', { name: '宿舍电量查询' })).toBeVisible()
  for (const width of [1280, 820, 720, 390, 320]) {
    await page.setViewportSize({ width, height: 850 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    const fields = await page
      .locator('select')
      .evaluateAll((items) => items.map((el) => el.getBoundingClientRect().height))
    expect(fields).toHaveLength(3)
    expect(Math.max(...fields)).toBeLessThanOrEqual(50)
    await expect(button(page, '查询电量')).toBeInViewport()
    await shot(page, 'lookup-' + width)
  }
  await choose(page)
  await page.getByLabel('校区').selectOption('沙河')
  await expect(page.getByLabel('宿舍号')).toHaveValue('')
  await page.getByLabel('公寓', { exact: true }).selectOption('S2')
  await page.getByLabel('楼层').selectOption('3')
  await page.getByLabel('宿舍号').fill('311')
  await button(page, '查询电量').click()
  await expect(page.getByText(/暂未接入可用的查电服务/)).toBeVisible()
  await expect(page.getByText('未扣除访客次数。')).toBeVisible()
  await expect(page.locator('a[href*="bupt.edu.cn"]')).toHaveCount(0)
})
test('guest success once, same room after email login, repeated query and two independent subscriptions', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 845 })
  await page.goto(site)
  await choose(page, '307')
  await button(page, '查询电量').click()
  await expect(page.getByText(/只有过期读数/)).toBeVisible()
  await page.getByLabel('宿舍号').fill('5-306')
  const request = page.waitForRequest((r) => r.url().endsWith('/api/query'))
  await button(page, '查询电量').click()
  expect((await request).postDataJSON()).toEqual({
    campus: '西土城',
    building: '学五楼',
    floor: 3,
    number: '306',
  })
  await expect(page.locator('.watts')).toContainText('7.16')
  await expect(button(page, '登录后继续查询')).toBeVisible()
  await shot(page, 'guest-result')
  await button(page, '登录后继续查询').click()
  await shot(page, 'login')
  await login(page, 'a@bupt.edu.cn')
  await expect(page.getByLabel('宿舍号')).toHaveValue('5-306')
  await button(page, '再次查询').click()
  await expect(page.locator('.watts')).toContainText('7.16')
  await button(page, '提醒设置').click()
  await page.getByLabel('推送时间（北京时间）').fill('21:45')
  await expect(page.getByRole('switch', { name: '邮件推送' })).toHaveAttribute('aria-checked', 'true')
  await shot(page, 'plan')
  await button(page, '保存提醒计划').click()
  await expect(page.getByText(/每天 21:45/)).toBeVisible()
  await button(page, '站内消息').click()
  await expect(page.getByText('宿舍电量偏低', { exact: true })).toBeVisible()
  await button(page, '关闭').click()
  await page.reload()
  await expect(page.getByLabel('宿舍号')).toHaveValue('306')
  await expect(page.getByText(/每天 21:45/)).toBeVisible()
  await button(page, '查询电量').click()
  await expect(page.locator('.watts')).toContainText('7.16')
  await shot(page, 'member-result')
  await button(page, '我的账户').click()
  await button(page, '退出登录').click()
  await expect(page.getByText('访客次数已用完')).toBeVisible()
  await expect(page.locator('.watts')).toHaveCount(0)
  await expect(page.getByLabel('宿舍号')).toHaveValue('')
  await button(page, '邮箱登录').click()
  await login(page, 'b@bupt.edu.cn')
  await choose(page)
  await button(page, '查询电量').click()
  await expect(page.locator('.watts')).toContainText('7.16')
  await button(page, '提醒设置').click()
  await page.getByRole('switch', { name: '低电量提醒' }).click()
  await button(page, '保存提醒计划').click()
  await expect(page.getByText(/2 人订阅/)).toBeVisible()
  await button(page, '查看全部').click()
  await expect(page.locator('table')).toContainText('7.16')
  await expect(page.locator('body')).not.toContainText('粘贴')
})
test('a pending plan never unlocks a reading, zero is a successful query', async ({ page }) => {
  await page.goto(site)
  await page.getByLabel('校区').selectOption('沙河')
  await page.getByLabel('公寓', { exact: true }).selectOption('A')
  await page.getByLabel('宿舍号').fill('301')
  await button(page, '登录并设置提醒').click()
  await login(page, 'new@bupt.edu.cn')
  await button(page, '保存提醒计划').click()
  await expect(page.getByText('等待接入', { exact: true })).toBeVisible()
  await button(page, '查询电量').click()
  await expect(page.getByText(/暂未接入可用的查电服务/)).toBeVisible()
  await expect(page.locator('.watts')).toHaveCount(0)
  await page.getByLabel('校区').selectOption('西土城')
  await choose(page, '308')
  await button(page, '查询电量').click()
  await expect(page.locator('.watts')).toContainText('0.00')
  await expect(page.getByText('沙河 · A · 301')).toBeVisible()
})
test('no account and no data service: clear status, no fabricated reading or unrelated navigation', async ({
  page,
}) => {
  await page.goto('http://127.0.0.1:18767')
  await choose(page)
  await button(page, '查询电量').click()
  await expect(page.getByText(/暂时没有可用的电量数据源/)).toBeVisible()
  await expect(page.getByText('未扣除访客次数。')).toBeVisible()
  await expect(page.locator('.watts')).toHaveCount(0)
  await expect(page.getByText('北邮统一认证', { exact: true })).toHaveCount(0)
  await expect(page.locator('input[type=password]')).toHaveCount(0)
})

test('guest is prompted only when the source asks, then sees the result without logging into the site', async ({
  page,
}) => {
  const room = { campus: '西土城', building: '学五楼', floor: 3, number: '306' }
  let authorization,
    redeems = 0
  await page.route('**/api/query', (r) => r.fulfill({ json: { state: 'authorization_required' } }))
  await page.route('**/api/query/authorize', (r) => {
    authorization = r.request().postDataJSON()
    return r.fulfill({ json: { url: site + '/?lookup=ready' } })
  })
  await page.route('**/api/query/result', (r) => {
    redeems++
    return r.fulfill({
      json: {
        state: 'ok',
        room,
        remaining: 20.01,
        source: 'authorized',
        observed: Math.floor(Date.now() / 1000),
      },
    })
  })
  await page.goto(site)
  await expect(button(page, '北邮统一认证')).toHaveCount(0)
  await choose(page)
  await button(page, '查询电量').click()
  await expect(button(page, '北邮统一认证')).toBeVisible()
  await expect(page.locator('input[type=checkbox]')).toHaveCount(0)
  await shot(page, 'authorization-choice')
  await button(page, '北邮统一认证').click()
  await expect(page.locator('.watts')).toContainText('20.01')
  expect(authorization).toEqual({ room, monitor: false })
  expect(redeems).toBe(1)
  await expect(page).toHaveURL(site + '/')
  await expect(button(page, '登录后继续查询')).toBeVisible()
  await expect(page.getByLabel('宿舍号')).toHaveValue('306')
})
