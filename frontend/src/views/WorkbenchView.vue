<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button
          v-if="meta.key === 'book' || meta.key === 'restore'"
          class="btn"
          data-testid="open-receipts"
          type="button"
          @click="showReceiptList = true"
        >
          馆藏核对回执
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div v-if="notice" class="notice-banner" :class="notice.type" data-testid="notice-banner" role="status">
      <span>{{ notice.text }}</span>
      <button class="link mini" type="button" style="margin-left: auto" @click="notice = null">关闭</button>
    </div>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">
            <span class="cell-with-badge">
              <span>{{ row[column] ?? '—' }}</span>
              <template v-if="column === '馆藏编号' && conflictMap[String(row[column])]">
                <button
                  class="conflict-badge"
                  type="button"
                  :data-testid="`book-conflict-badge-${row.id}`"
                  :title="conflictMap[String(row[column])] ? `同号 ${conflictMap[String(row[column])].当前同号数} 条记录` : ''"
                  @click="openConflictDetail(row)"
                >
                  同号冲突×{{ conflictMap[String(row[column])].当前同号数 }}
                </button>
              </template>
              <template v-if="meta.key === 'restore' && column === '古籍编号'">
                <span
                  v-for="badge in restoreBadges(row)"
                  :key="badge.text"
                  class="state-badge"
                  :class="badge.cls"
                  :data-testid="`restore-badge-${row.id}-${badge.key}`"
                >{{ badge.text }}</span>
              </template>
            </span>
          </td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>

            <template v-if="meta.key === 'book'">
              <button
                class="btn mini"
                type="button"
                :data-testid="`book-verify-${row.id}`"
                @click="verifyBookRow = row"
              >馆藏核对</button>
              <button
                class="btn mini"
                type="button"
                :data-testid="`book-correct-${row.id}`"
                @click="correctBookRow = row"
              >更正编号</button>
            </template>

            <template v-if="meta.key === 'restore'">
              <button
                v-if="canClaim(row)"
                class="btn mini"
                type="button"
                :data-testid="`restore-claim-${row.id}`"
                @click="claim(row)"
              >领取</button>
              <button
                v-if="needsObjectVerify(row)"
                class="btn mini"
                type="button"
                :data-testid="`restore-verify-${row.id}`"
                @click="verifyObjectRow = row"
              >核对实际册</button>
              <button
                v-if="canComplete(row)"
                class="btn mini"
                type="button"
                :data-testid="`restore-complete-${row.id}`"
                @click="completeRow = row"
              >结案</button>
              <button
                v-if="row['页段重复'] && row['工序状态'] === '重复待处理'"
                class="btn mini"
                type="button"
                :data-testid="`restore-merge-${row.id}`"
                @click="mergeRow = row"
              >合并重复</button>
            </template>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 通用登记弹窗；修复工序使用带馆藏核对回执的专用表单 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form v-if="meta.key !== 'restore'" class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div v-if="meta.key === 'book' && bookCreateConflict" class="notice-banner warning" data-testid="book-create-conflict">
          <span>
            冲突提示：馆藏编号「{{ createValues['馆藏编号'] }}」已存在
            {{ bookCreateConflict.当前同号数 }} 条记录：
            <template v-for="(c, idx) in bookCreateConflict.候选实物" :key="c.book_id">{{ idx ? '；' : '' }}#{{ c.book_id }}《{{ c.书名 }}》</template>。
            请先核对实物或更正编号；未处理前本记录不能提交为已确认馆藏。
          </span>
        </div>
        <p v-if="createError" class="error-text" data-testid="create-error">{{ createError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>

      <form v-else class="modal" style="width: min(720px, 100%)" @submit.prevent="submitRestoreCreate">
        <h3>登记修复工序（凭馆藏核对回执绑定实际册）</h3>
        <RestoreReferencePicker
          :number="String(createValues['古籍编号'] ?? '')"
          @update:number="onRestoreNumberInput"
          @issued="onReferenceIssued"
          @show-receipt="receiptToShow = $event"
        />
        <label class="create-field">
          <span>损坏描述</span>
          <textarea v-model="createValues['损坏描述']" data-testid="create-损坏描述" required style="min-height: 64px"></textarea>
        </label>
        <label class="create-field">
          <span>修复方案</span>
          <textarea v-model="createValues['修复方案']" data-testid="create-修复方案" required style="min-height: 64px"></textarea>
        </label>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0 12px">
          <label class="create-field"><span>修复师</span><input v-model="createValues['修复师']" data-testid="create-修复师" /></label>
          <label class="create-field"><span>预计工时</span><input v-model="createValues['预计工时']" data-testid="create-预计工时" /></label>
          <label class="create-field"><span>开始日期（YYYY-MM-DD）</span><input v-model="createValues['开始日期']" data-testid="create-开始日期" placeholder="2026-12-06" /></label>
          <label class="create-field"><span>当前状态</span><input v-model="createValues['当前状态']" data-testid="create-当前状态" /></label>
          <label class="create-field"><span>页号（如第8页填 8）</span><input v-model="pageNo" data-testid="create-页号" placeholder="8" /></label>
          <label class="create-field"><span>损坏类别</span><input v-model="damageCategory" data-testid="create-损坏类别" placeholder="虫蛀 / 开裂 / 水渍 …" /></label>
        </div>
        <p v-if="createError" class="error-text" data-testid="create-error">{{ createError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '凭回执确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 古籍：行内核对 / 更正 -->
    <BookVerifyDialog
      v-if="verifyBookRow"
      :book="verifyBookRow"
      @close="verifyBookRow = null"
      @issued="onBookVerified"
    />
    <CorrectNumberDialog
      v-if="correctBookRow"
      :book="correctBookRow"
      @close="correctBookRow = null"
      @done="onCorrectDone"
    />

    <!-- 修复工序：核对实际册 / 结案 / 合并 -->
    <RestoreObjectDialog
      v-if="verifyObjectRow"
      :row="verifyObjectRow"
      @close="verifyObjectRow = null"
      @done="onRestoreDialogDone"
    />
    <CompleteDialog
      v-if="completeRow"
      :row="completeRow"
      @close="completeRow = null"
      @done="onRestoreDialogDone"
    />
    <MergeDialog
      v-if="mergeRow"
      :row="mergeRow"
      @close="mergeRow = null"
      @done="onRestoreDialogDone"
    />

    <!-- 回执展示与回执中心 -->
    <ReceiptDialog v-if="receiptToShow" :receipt="receiptToShow" @close="receiptToShow = null" />
    <ReceiptListDialog
      v-if="showReceiptList"
      @close="showReceiptList = false"
      @select="onReceiptSelected"
    />

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import { claimRestore, fetchAllConflicts, fetchConflict } from '@/api/identity'
import type {
  ActionResult,
  CollectionReceipt,
  ConflictSnapshot,
  CorrectionReceipt,
  EntryRow,
} from '@/data/types'
import BookVerifyDialog from '@/components/BookVerifyDialog.vue'
import CorrectNumberDialog from '@/components/CorrectNumberDialog.vue'
import RestoreReferencePicker from '@/components/RestoreReferencePicker.vue'
import RestoreObjectDialog from '@/components/RestoreObjectDialog.vue'
import CompleteDialog from '@/components/CompleteDialog.vue'
import MergeDialog from '@/components/MergeDialog.vue'
import ReceiptDialog from '@/components/ReceiptDialog.vue'
import ReceiptListDialog from '@/components/ReceiptListDialog.vue'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const notice = ref<{ type: 'success' | 'error' | 'warning'; text: string } | null>(null)
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const createError = ref('')
const pageNo = ref('')
const damageCategory = ref('')
const referenceReceipt = ref<CollectionReceipt | null>(null)
const bookCreateConflict = ref<ConflictSnapshot | null>(null)
let conflictTimer: ReturnType<typeof setTimeout> | undefined

const conflictMap = ref<Record<string, ConflictSnapshot>>({})

// 弹窗状态
const verifyBookRow = ref<EntryRow | null>(null)
const correctBookRow = ref<EntryRow | null>(null)
const verifyObjectRow = ref<EntryRow | null>(null)
const completeRow = ref<EntryRow | null>(null)
const mergeRow = ref<EntryRow | null>(null)
const receiptToShow = ref<Record<string, unknown> | null>(null)
const showReceiptList = ref(false)

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function showNotice(type: 'success' | 'error' | 'warning', text: string) {
  notice.value = { type, text }
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  createError.value = ''
  bookCreateConflict.value = null
  pageNo.value = ''
  damageCategory.value = ''
  referenceReceipt.value = null
  notice.value = null
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  createError.value = ''
  try {
    const result: ActionResult = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    showNotice(result.conflict ? 'warning' : 'success', result.message)
    await reload()
  } catch (error) {
    createError.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function submitRestoreCreate() {
  if (!referenceReceipt.value) {
    createError.value = '请先在上方核对修复引用、选择实际册并取得馆藏核对回执，再提交修复工序。'
    return
  }
  creating.value = true
  createError.value = ''
  try {
    const values: Record<string, string> = { ...createValues.value }
    values['核对回执编号'] = referenceReceipt.value['回执编号']
    if (pageNo.value.trim()) values['页号'] = pageNo.value.trim()
    if (damageCategory.value.trim()) values['损坏类别'] = damageCategory.value.trim()
    const result: ActionResult = await createEntry(meta.key, values)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    showNotice('success', result.message)
    await reload()
  } catch (error) {
    createError.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

function onRestoreNumberInput(value: string) {
  createValues.value['古籍编号'] = value
}

function onReferenceIssued(receipt: CollectionReceipt | null) {
  referenceReceipt.value = receipt
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  notice.value = null
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) {
      showNotice('error', result.message)
      return
    }
    showNotice('success', result.message)
    await reload()
  } catch (error) {
    showNotice('error', error instanceof Error ? error.message : '操作失败')
  }
}

async function claim(row: EntryRow) {
  notice.value = null
  try {
    const result = await claimRestore(Number(row.id), String(row['修复师'] ?? '') || undefined)
    if (!result.ok) {
      showNotice('error', result.message)
      return
    }
    showNotice('success', result.message)
    await reload()
  } catch (error) {
    showNotice('error', error instanceof Error ? error.message : '领取失败')
  }
}

function onBookVerified(receipt: CollectionReceipt) {
  verifyBookRow.value = null
  receiptToShow.value = receipt
  showNotice('success', `已出具馆藏核对回执 ${receipt['回执编号']}，标明实际古籍记录 #${receipt['古籍记录id']}《${receipt['书名']}》`)
  void reload()
}

function onCorrectDone(result: ActionResult & { receipt?: CorrectionReceipt }) {
  correctBookRow.value = null
  if (result.receipt) receiptToShow.value = result.receipt as unknown as Record<string, unknown>
  showNotice(result.duplicated ? 'warning' : 'success', result.message)
  void reload()
}

function onRestoreDialogDone(message: string) {
  verifyObjectRow.value = null
  completeRow.value = null
  mergeRow.value = null
  showNotice('success', message)
  void reload()
}

function onReceiptSelected(receipt: CollectionReceipt) {
  showReceiptList.value = false
  receiptToShow.value = receipt
}

function openConflictDetail(row: EntryRow) {
  // 冲突徽标点击后直接打开该行的核对弹窗，引导取得回执。
  verifyBookRow.value = row
}

function restoreBadges(row: EntryRow): { key: string; text: string; cls: string }[] {
  const badges: { key: string; text: string; cls: string }[] = []
  const identity = String(row['实物核对状态'] ?? '')
  if (identity === '待核对') badges.push({ key: 'identity', text: '实物待核对', cls: 'pending' })
  if (identity === '已核对') badges.push({ key: 'identity', text: '实物已核对', cls: 'verified' })
  const stage = String(row['工序状态'] ?? '')
  if (stage === '待领取') badges.push({ key: 'stage', text: '待领取', cls: 'pending' })
  else if (stage === '已领取') badges.push({ key: 'stage', text: '已领取', cls: 'pending' })
  else if (stage === '处理中') badges.push({ key: 'stage', text: '处理中', cls: 'verified' })
  else if (stage === '重复待处理') badges.push({ key: 'stage', text: '同页段重复', cls: 'duplicate' })
  else if (stage === '已结案') badges.push({ key: 'stage', text: '已结案', cls: 'closed' })
  else if (stage === '已合并') badges.push({ key: 'stage', text: '已合并', cls: 'merged' })
  return badges
}

function canClaim(row: EntryRow): boolean {
  const stage = String(row['工序状态'] ?? '')
  return stage !== '已结案' && stage !== '已合并'
}

function needsObjectVerify(row: EntryRow): boolean {
  // 仅当编号存在同号实物歧义、尚未绑定实际册时，才给出「核对实际册」入口；
  // 编号唯一的历史工单由唯一记录自动对应，不需要重复核对。
  return String(row['实物核对状态'] ?? '') === '待核对'
}

function canComplete(row: EntryRow): boolean {
  const stage = String(row['工序状态'] ?? '')
  return Boolean(row['实际古籍id']) && stage !== '已结案' && stage !== '已合并'
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
    if (meta.key === 'book' || meta.key === 'restore') {
      try {
        const conflicts = await fetchAllConflicts()
        const map: Record<string, ConflictSnapshot> = {}
        for (const item of conflicts.items ?? []) map[item.馆藏编号] = item
        conflictMap.value = map
      } catch {
        conflictMap.value = {}
      }
    }
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

// 古籍登记弹窗中对馆藏编号做轻量冲突预检（防抖）。
watch(
  () => createValues.value['馆藏编号'],
  (value) => {
    if (meta.key !== 'book' || !showCreate.value) return
    if (conflictTimer) clearTimeout(conflictTimer)
    const number = (value ?? '').trim()
    if (!number) {
      bookCreateConflict.value = null
      return
    }
    conflictTimer = setTimeout(async () => {
      try {
        const snapshot = await fetchConflict(number)
        // 仅当弹窗仍开着且输入未再变化时展示。
        if (showCreate.value && createValues.value['馆藏编号']?.trim() === number) {
          bookCreateConflict.value = snapshot.存在冲突 ? snapshot : null
        }
      } catch {
        bookCreateConflict.value = null
      }
    }, 350)
  },
)

onMounted(reload)
</script>
