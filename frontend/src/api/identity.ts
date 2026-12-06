/** 同号馆藏编号实物身份核对相关接口：冲突查询、核对回执、编号更正、工序核对。 */
import { request } from './client'
import type {
  ActionResult,
  CollectionReceipt,
  ConflictSnapshot,
  CorrectionReceipt,
} from '@/data/types'

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await response.json()) as T
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}，数据未更新`)
  return (await response.json()) as T
}

/** 查询单个编号的同号冲突与候选实物。 */
export function fetchConflict(number: string): Promise<ConflictSnapshot> {
  return getJson<ConflictSnapshot>(`/api/book/conflicts?${new URLSearchParams({ 馆藏编号: number })}`)
}

/** 查询全部当前重号。 */
export function fetchAllConflicts(): Promise<{
  items: ConflictSnapshot[]
  duplicate_numbers: Record<string, number[]>
}> {
  return getJson('/api/book/conflicts')
}

/** 为选定的实际古籍记录出具馆藏核对回执。 */
export function issueReceipt(payload: {
  book_id: number
  馆藏编号: string
  核对人?: string
  核对说明?: string
}): Promise<ActionResult & { receipt?: CollectionReceipt }> {
  return postJson('/api/book/verify', payload)
}

/** 古籍列表行内核对：直接对指定记录出回执。 */
export function verifyBookRecord(
  bookId: number,
  payload: { 核对人?: string; 核对说明?: string } = {},
): Promise<ActionResult & { receipt?: CollectionReceipt }> {
  return postJson(`/api/book/${bookId}/verify`, payload)
}

/** 编号更正（带申请编号即幂等；重复提交回放原回执）。 */
export function correctBookNumber(
  bookId: number,
  payload: {
    申请编号?: string
    新馆藏编号: string
    更正人?: string
    原因?: string
  },
): Promise<ActionResult & { receipt?: CorrectionReceipt }> {
  return postJson(`/api/book/${bookId}/correct-number`, payload)
}

/** 全部馆藏核对回执。 */
export function fetchReceipts(): Promise<{ items: CollectionReceipt[]; total: number }> {
  return getJson('/api/identity/receipts')
}

/** 历史修复工序现场核对实际册。 */
export function verifyRestoreObject(
  restoreId: number,
  payload: { book_id: number; 核对人?: string; 核对说明?: string },
): Promise<ActionResult> {
  return postJson(`/api/restore/${restoreId}/verify-object`, payload)
}

/** 修复工序领取。 */
export function claimRestore(restoreId: number, 修复师?: string): Promise<ActionResult> {
  return postJson(`/api/restore/${restoreId}/claim`, { values: { 修复师 } })
}

/** 修复工序结案（可附修复成果）。 */
export function completeRestore(
  restoreId: number,
  修复成果: string,
): Promise<ActionResult> {
  return postJson(`/api/restore/${restoreId}/complete`, { 修复成果 })
}
