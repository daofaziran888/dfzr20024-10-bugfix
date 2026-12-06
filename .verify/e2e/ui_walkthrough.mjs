import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'

const BASE = 'http://127.0.0.1:5174'
const SHOTS = '/workspace/.verify/e2e/shots'
mkdirSync(SHOTS, { recursive: true })

const failures = []
function check(name, cond, detail = '') {
  console.log(`${cond ? 'PASS' : 'FAIL'}  ${name}${cond ? '' : `  -- ${detail}`}`)
  if (!cond) failures.push(name)
}

const browser = await chromium.launch({ headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
page.on('pageerror', (err) => failures.push(`pageerror: ${err.message}`))
page.on('console', (msg) => {
  if (msg.type() === 'error') console.log('  [console.error]', msg.text().slice(0, 300))
})

const shot = async (name) => {
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true }).catch(() => {})
}

try {
  // ---------- 古籍登记页：同号冲突徽标 ----------
  await page.goto(`${BASE}/book`, { waitUntil: 'networkidle' })
  await page.waitForSelector('[data-testid="row-1"]', { timeout: 15000 })
  await page.waitForSelector('[data-testid="book-conflict-badge-1"]', { timeout: 10000 })
  const badge1 = await page.textContent('[data-testid="book-conflict-badge-1"]')
  const badge5 = await page.textContent('[data-testid="book-conflict-badge-5"]')
  check('古籍列表两条 BK-0001 均显示同号冲突徽标',
    badge1.includes('同号冲突×2') && badge5.includes('同号冲突×2'), `${badge1} | ${badge5}`)
  await shot('01-book-conflicts')

  // ---------- 更正乙本编号 ----------
  await page.click('[data-testid="book-correct-5"]')
  await page.waitForSelector('[data-testid="correct-modal"]', { timeout: 5000 })
  await page.fill('[data-testid="correct-new-number"]', 'BK-0001-乙')
  await page.fill('[data-testid="correct-app-no"]', 'CORR-UI-YI-001')
  await page.fill('[data-testid="correct-operator"]', '王馆员')
  await page.fill('[data-testid="correct-reason"]', 'UI 现场确认与甲本为不同实物')
  await page.click('[data-testid="correct-submit"]')
  await page.waitForSelector('[data-testid="receipt-modal"]', { timeout: 10000 })
  const corrNo = await page.textContent('[data-testid="receipt-no"]')
  const receiptFields = await page.textContent('[data-testid="receipt-fields"]')
  check('更正成功弹出更正回执（GZHZ）并标明乙本记录#5',
    corrNo.startsWith('GZHZ-') && receiptFields.includes('BK-0001') && receiptFields.includes('BK-0001-乙') && receiptFields.includes('#5'),
    `${corrNo} | ${receiptFields.slice(0, 200)}`)
  await shot('02-correction-receipt')
  await page.click('[data-testid="receipt-close"]')
  await page.waitForSelector('[data-testid="correct-modal"]', { state: 'detached', timeout: 5000 })
  await page.waitForFunction(() => document.querySelectorAll('[data-testid^="book-conflict-badge-"]').length === 0, null, { timeout: 10000 })
  const row5Text = await page.locator('[data-testid="row-5"]').textContent()
  check('更正后乙本显示新编号、冲突徽标消失', row5Text.includes('BK-0001-乙'))
  const notice1 = await page.textContent('[data-testid="notice-banner"]')
  check('成功回执提示已展示', notice1.includes('更正回执'), notice1.slice(0, 120))

  // 重复提交同一更正申请（重开弹窗、同申请号）→ 幂等回放
  await page.click('[data-testid="book-correct-5"]')
  await page.waitForSelector('[data-testid="correct-modal"]')
  await page.fill('[data-testid="correct-new-number"]', 'BK-0001-乙')
  await page.fill('[data-testid="correct-app-no"]', 'CORR-UI-YI-001')
  await page.click('[data-testid="correct-submit"]')
  await page.waitForSelector('[data-testid="receipt-modal"]', { timeout: 10000 })
  await page.click('[data-testid="receipt-close"]')
  await page.waitForTimeout(500)
  const notice2 = await page.textContent('[data-testid="notice-banner"]')
  check('重复同一更正申请提示未再次改号',
    notice2.includes('重复提交') && (notice2.includes('未再次改号') || notice2.includes('不会再次改号')),
    notice2.slice(0, 160))

  // ---------- 修复工序页：历史 H 待核对状态 ----------
  await page.goto(`${BASE}/restore`, { waitUntil: 'networkidle' })
  await page.waitForSelector('[data-testid="row-4"]', { timeout: 15000 })
  await page.waitForSelector('[data-testid="restore-badge-4-identity"]', { timeout: 10000 })
  const hIdentity = await page.textContent('[data-testid="restore-badge-4-identity"]')
  const hStage = await page.textContent('[data-testid="restore-badge-4-stage"]')
  check('历史第8页工单 H 显示实物待核对 + 已领取',
    hIdentity.includes('实物待核对') && hStage.includes('已领取'), `${hIdentity} | ${hStage}`)
  check('H 行提供领取与核对实际册按钮',
    await page.locator('[data-testid="restore-claim-4"]').count() === 1 &&
    await page.locator('[data-testid="restore-verify-4"]').count() === 1)
  await shot('03-restore-h-pending')

  // ---------- 修复登记窗：核对甲本并凭回执登记 N ----------
  await page.click('[data-testid="open-create"]')
  await page.waitForSelector('[data-testid="create-modal"]')
  await page.fill('[data-testid="create-古籍编号"]', 'BK-0001')
  await page.click('[data-testid="restore-ref-check"]')
  await page.waitForSelector('[data-testid="restore-candidate-1"]', { timeout: 10000 })
  const candidateCount = await page.locator('[data-testid="restore-candidate-list"] > button.candidate-card').count()
  check('核对引用列出候选实物（甲当前同号 + 乙曾用号已更正）', candidateCount === 2, `count=${candidateCount}`)
  await page.click('[data-testid="restore-candidate-1"]')
  await page.fill('[data-testid="restore-ref-verifier"]', '李修复师')
  await page.click('[data-testid="restore-issue-receipt"]')
  await page.waitForSelector('[data-testid="restore-receipt-card"]', { timeout: 10000 })
  const refNo = await page.textContent('[data-testid="restore-receipt-no"]')
  const targetText = await page.textContent('[data-testid="restore-receipt-target"]')
  check('登记窗内取得标明甲本#1的核对回执',
    refNo.startsWith('HDHZ-') && targetText.includes('#1') && targetText.includes('甲本'), `${refNo} | ${targetText}`)
  await shot('04-restore-receipt-picker')

  await page.fill('[data-testid="create-损坏描述"]', '第8页虫蛀（UI 新工序）')
  await page.fill('[data-testid="create-修复方案"]', '补虫孔、托裱第8页')
  await page.fill('[data-testid="create-修复师"]', '赵师傅')
  await page.fill('[data-testid="create-页号"]', '8')
  await page.fill('[data-testid="create-损坏类别"]', '虫蛀')
  await page.click('[data-testid="submit-create"]')
  await page.waitForSelector('[data-testid="create-modal"]', { state: 'detached', timeout: 10000 })
  await page.waitForSelector('[data-testid="row-5"]', { timeout: 10000 })
  const nIdentity = await page.textContent('[data-testid="restore-badge-5-identity"]')
  const nStage = await page.textContent('[data-testid="restore-badge-5-stage"]')
  check('新甲本工序 N 已绑定且实物已核对、状态待领取',
    nIdentity.includes('实物已核对') && nStage.includes('待领取'), `${nIdentity} | ${nStage}`)
  check('N 行提供领取按钮', await page.locator('[data-testid="restore-claim-5"]').count() === 1)
  await shot('05-new-n-created')

  // 未取得回执的提交拦截（重开弹窗直接提交应被前端拦住）
  await page.click('[data-testid="open-create"]')
  await page.waitForSelector('[data-testid="create-modal"]')
  await page.fill('[data-testid="create-损坏描述"]', 'x')
  await page.fill('[data-testid="create-修复方案"]', 'y')
  await page.click('[data-testid="submit-create"]')
  await page.waitForSelector('[data-testid="create-error"]', { timeout: 5000 })
  const createErr = await page.textContent('[data-testid="create-error"]')
  check('未核对回执时前端阻止提交', createErr.includes('馆藏核对回执'), createErr)
  await page.locator('[data-testid="create-modal"] button:has-text("取消")').first().click()
  await page.waitForSelector('[data-testid="create-modal"]', { state: 'detached' })

  // ---------- 领取 N ----------
  await page.click('[data-testid="restore-claim-5"]')
  await page.waitForFunction(() => {
    const el = document.querySelector('[data-testid="restore-badge-5-stage"]')
    return el && el.textContent.includes('处理中')
  }, null, { timeout: 10000 })
  const claimNotice = await page.textContent('[data-testid="notice-banner"]')
  check('N 领取后进入处理中且提示绑定甲本', claimNotice.includes('已由 赵师傅 领取') && claimNotice.includes('记录#1'), claimNotice.slice(0, 160))

  // ---------- H 核对实际册 → 甲 → 同页段重复 ----------
  await page.click('[data-testid="restore-verify-4"]')
  await page.waitForSelector('[data-testid="restore-verify-modal"]')
  await page.waitForSelector('[data-testid="restore-verify-candidate-1"]', { timeout: 10000 })
  await page.click('[data-testid="restore-verify-candidate-1"]')
  await page.fill('[data-testid="restore-verify-person"]', '王馆员')
  await page.fill('[data-testid="restore-verify-note"]', 'UI 现场比对第8页虫孔，确认为甲本')
  await page.click('[data-testid="restore-verify-submit"]')
  await page.waitForSelector('[data-testid="restore-verify-modal"]', { state: 'detached', timeout: 10000 })
  await page.waitForSelector('[data-testid="restore-merge-4"]', { timeout: 10000 })
  const dupNotice = await page.textContent('[data-testid="notice-banner"]')
  check('H 核对为甲本后提示同册同页同类重复工单',
    dupNotice.includes('同册同页同类损坏') && dupNotice.includes('重复工单') && dupNotice.includes('记录 #1'),
    dupNotice.slice(0, 300))
  const hDupBadge = await page.textContent('[data-testid="restore-badge-4-stage"]')
  check('H 出现同页段重复状态徽标', hDupBadge.includes('同页段重复'), hDupBadge)
  await shot('06-duplicate-determined')

  // ---------- 合并 N into H ----------
  await page.click('[data-testid="restore-merge-4"]')
  await page.waitForSelector('[data-testid="restore-merge-modal"]')
  const mergeOptions = await page.locator('[data-testid="restore-merge-select"] option').allTextContents()
  check('合并弹窗列出关联重复单 #5', mergeOptions.some((o) => o.includes('#5')), JSON.stringify(mergeOptions))
  await page.click('[data-testid="restore-merge-submit"]')
  await page.waitForSelector('[data-testid="restore-merge-modal"]', { state: 'detached', timeout: 10000 })
  const mergeNotice = await page.textContent('[data-testid="notice-banner"]')
  check('合并成功，N 并入保留原编号的 H',
    mergeNotice.includes('已将重复修复单 #5 合并到') && mergeNotice.includes('修复单 #4') && mergeNotice.includes('#1'),
    mergeNotice.slice(0, 200))

  // ---------- H 结案 ----------
  await page.click('[data-testid="restore-complete-4"]')
  await page.waitForSelector('[data-testid="restore-complete-modal"]')
  await page.fill('[data-testid="restore-complete-result"]', 'UI 验收：第8页虫孔补缀完成')
  await page.click('[data-testid="restore-complete-submit"]')
  await page.waitForSelector('[data-testid="restore-complete-modal"]', { state: 'detached', timeout: 10000 })
  await page.waitForFunction(() => {
    const el = document.querySelector('[data-testid="restore-badge-4-stage"]')
    return el && el.textContent.includes('已结案')
  }, null, { timeout: 10000 })
  const finalNotice = await page.textContent('[data-testid="notice-banner"]')
  check('H 结案且成果归属记录#1甲本', finalNotice.includes('已结案') && finalNotice.includes('记录 #1'), finalNotice.slice(0, 200))
  check('被合并的 N 不再提供结案按钮', await page.locator('[data-testid="restore-complete-5"]').count() === 0)
  await shot('07-final-closed')

  // ---------- 回执中心 ----------
  await page.click('[data-testid="open-receipts"]')
  await page.waitForSelector('[data-testid="receipt-list-modal"]')
  await page.waitForSelector('[data-testid^="receipt-item-"]', { timeout: 10000 })
  const receiptItems = await page.locator('[data-testid^="receipt-item-"]').count()
  check('回执中心列出多张核对/更正回执', receiptItems >= 2, `items=${receiptItems}`)
  await shot('08-receipt-center')
  await page.click('[data-testid="receipt-list-close"]')

  await shot('09-restore-final-table')
} catch (err) {
  failures.push(`exception: ${err.message}`)
  console.error('E2E EXCEPTION:', err.message)
  await page.screenshot({ path: `${SHOTS}/error.png`, fullPage: true }).catch(() => {})
} finally {
  await browser.close()
}

console.log()
if (failures.length) {
  console.log(`UI E2E FAILURES (${failures.length}):`)
  for (const f of failures) console.log(' -', f)
  process.exit(1)
}
console.log('UI E2E ALL PASSED')
