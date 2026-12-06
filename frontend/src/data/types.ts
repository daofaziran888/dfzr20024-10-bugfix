/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean | string[] | number[] | undefined
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
  receipt?: CollectionReceipt | CorrectionReceipt | null
  conflict?: ConflictSnapshot | null
  duplicated?: boolean
}

/** 馆藏核对回执：明确指向某一条古籍记录（实际实物册）。 */
export type CollectionReceipt = {
  回执编号: string
  receipt_no?: string
  类型?: string
  状态?: string
  馆藏编号: string
  古籍记录id: number
  book_id?: number
  书名: string
  著者?: string
  版本年代?: string
  册数?: string
  保存状态?: string
  实物身份?: string
  核对人: string
  核对时间: string
  核对说明?: string
  同号候选数?: number
  同号候选ids?: number[]
  来源工序id?: number | null
  核对时当前编号?: string
}

/** 编号更正回执/申请记录（同时作为幂等凭证）。 */
export type CorrectionReceipt = {
  申请编号: string
  回执编号: string
  类型: string
  状态: string
  book_id: number
  书名?: string
  原馆藏编号: string
  新馆藏编号: string
  更正人: string
  原因?: string
  更正时间: string
}

export type BookCandidate = {
  book_id: number
  古籍记录id: number
  馆藏编号: string
  书名: string
  著者?: string
  版本年代?: string
  册数?: string
  保存状态?: string
  登记员?: string
  status?: string
  身份关系: string
  更正回执编号?: string
}

export type ConflictSnapshot = {
  馆藏编号: string
  当前同号数: number
  存在冲突: boolean
  候选实物: BookCandidate[]
  当前同号记录ids: number[]
  本次登记记录id?: number
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
