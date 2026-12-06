import { createServer } from 'vite'

const vite = await createServer({
  root: '/workspace/frontend',
  server: { middlewareMode: true },
  appType: 'custom',
  logLevel: 'error',
})

try {
  const entry = await vite.ssrLoadModule('/ssr-smoke-entry.ts')
  for (const key of ['book', 'restore', 'paper_test']) {
    const html = await entry.renderModule(key)
    const markers = {
      book: ['古籍登记', '馆藏核对回执', '登记古籍'],
      restore: ['修复工序', '凭馆藏核对回执绑定实际册'],
      paper_test: ['纸页检测'],
    }[key] ?? []
    const missing = markers.filter((m) => !html.includes(m))
    console.log(`SSR ${key}: html=${html.length} chars, markers missing=${JSON.stringify(missing)}`)
    if (missing.length) process.exitCode = 1
    // 关键：渲染过程中若有运行时错误会直接抛异常。
  }
  console.log('SSR SMOKE OK')
} catch (err) {
  console.error('SSR SMOKE FAILED:', err)
  process.exit(1)
} finally {
  await vite.close()
}
