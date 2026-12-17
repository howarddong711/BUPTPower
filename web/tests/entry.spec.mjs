import { test, expect } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { resolve } from 'node:path'

test('mobile website: paste, check, save once, share with roommate', async ({ page }) => {
  const origin = 'http://127.0.0.1:18766'
  const invite = (name) =>
    execFileSync(
      'python',
      [
        '-m',
        'buptpower',
        'invite',
        '--name',
        name,
        '--campus',
        '西土城',
        '--building',
        '学五楼',
        '--number',
        '5-306',
      ],
      {
        cwd: resolve('..'),
        env: {
          ...process.env,
          BP_MODE: 'local',
          BP_ORIGIN: origin,
          BP_DATA: process.env.BP_TEST_DB,
          PYTHONUTF8: '1',
        },
        encoding: 'utf8',
      },
    )
      .trim()
      .split(/\r?\n/)
      .at(-1)
  const users = [invite('同学甲'), invite('同学乙')]
  await page.setViewportSize({ width: 390, height: 845 })
  await page.goto(origin)
  async function login(code) {
    await page.getByPlaceholder(/部署者/).fill(code)
    await page.getByRole('button', { name: '登录', exact: true }).click()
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
