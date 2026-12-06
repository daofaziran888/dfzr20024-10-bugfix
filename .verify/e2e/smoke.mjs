import { chromium } from 'playwright'
try {
  const browser = await chromium.launch({ headless: true })
  const page = await browser.newPage()
  await page.goto('http://127.0.0.1:5173/book', { waitUntil: 'networkidle', timeout: 15000 })
  await page.waitForSelector('[data-testid="row-1"]', { timeout: 10000 })
  const title = await page.textContent('h2')
  const badges = await page.locator('[data-testid^="book-conflict-badge-"]').count()
  console.log('LAUNCH OK; h2 =', title, '; conflict badges =', badges)
  await browser.close()
} catch (e) {
  console.error('LAUNCH FAILED:', e.message.split('\n').slice(0, 6).join('\n'))
  process.exit(1)
}
