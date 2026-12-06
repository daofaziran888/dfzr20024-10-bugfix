<template>
  <div class="ref-picker" data-testid="restore-ref-picker">
    <p class="ref-picker-title">① 核对修复引用：馆藏编号 → 实际册（必须取得馆藏核对回执）</p>
    <div class="ref-number-row">
      <input
        :value="number"
        data-testid="create-古籍编号"
        placeholder="输入馆藏编号，如 BK-0001"
        @input="onNumberInput"
        @keydown.enter.prevent="check"
      />
      <button class="btn" type="button" data-testid="restore-ref-check" :disabled="loading" @click="check">
        {{ loading ? '查询中…' : '查询同号记录' }}
      </button>
    </div>
    <label class="dialog-field" style="margin: 8px 0 0">
      <span>核对人（修复师）</span>
      <input v-model="verifier" data-testid="restore-ref-verifier" placeholder="修复师姓名（可选）" />
    </label>

    <p v-if="checked && snapshot && !snapshot.存在冲突" class="dialog-hint" data-testid="restore-ref-unique">
      该编号当前仅对应一条古籍记录，仍请核对实物并出具回执后再提交。
    </p>
    <p v-if="error" class="error-text" data-testid="restore-ref-error">{{ error }}</p>

    <div v-if="candidates.length" class="candidate-list" data-testid="restore-candidate-list">
      <button
        v-for="candidate in candidates"
        :key="candidate.book_id"
        type="button"
        class="candidate-card"
        :class="{ selected: selectedId === candidate.book_id }"
        :data-testid="`restore-candidate-${candidate.book_id}`"
        @click="selectedId = candidate.book_id"
      >
        <span class="candidate-main">
          <span class="candidate-title">#{{ candidate.book_id }}《{{ candidate.书名 }}》</span>
          <span class="candidate-meta">
            {{ candidate.版本年代 || '年代未著录' }} · 册数 {{ candidate.册数 || '—' }} ·
            编号 {{ candidate.馆藏编号 }} · 状态 {{ candidate.status || '—' }}
          </span>
          <span class="candidate-relation">身份关系：{{ candidate.身份关系 }}</span>
        </span>
      </button>
    </div>

    <div v-if="candidates.length" class="page-actions" style="margin-top: 10px">
      <button
        class="btn primary"
        type="button"
        data-testid="restore-issue-receipt"
        :disabled="!selectedId || issuing"
        @click="issue"
      >
        {{ issuing ? '出具回执中…' : '核对所选实物并出具馆藏核对回执' }}
      </button>
    </div>

    <div v-if="receipt" class="receipt-card" data-testid="restore-receipt-card">
      <div>
        ✅ 已取得馆藏核对回执
        <span class="receipt-card-no" data-testid="restore-receipt-no">{{ receipt['回执编号'] }}</span>
      </div>
      <div data-testid="restore-receipt-target">
        实际古籍记录 #{{ receipt['古籍记录id'] }}《{{ receipt['书名'] }}》（编号 {{ receipt['馆藏编号'] }}）
      </div>
      <button class="link mini" type="button" data-testid="restore-receipt-detail" @click="emit('show-receipt', receipt)">
        查看完整回执
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

import { fetchConflict, issueReceipt } from '@/api/identity'
import type { CollectionReceipt, ConflictSnapshot } from '@/data/types'

const props = defineProps<{ number: string }>()
const emit = defineEmits<{
  (e: 'update:number', value: string): void
  (e: 'issued', receipt: CollectionReceipt | null): void
  (e: 'show-receipt', receipt: CollectionReceipt): void
}>()

const verifier = ref('')
const loading = ref(false)
const issuing = ref(false)
const checked = ref(false)
const error = ref('')
const snapshot = ref<ConflictSnapshot | null>(null)
const candidates = ref<ConflictSnapshot['候选实物']>([])
const selectedId = ref<number | null>(null)
const receipt = ref<CollectionReceipt | null>(null)

function onNumberInput(event: Event) {
  const value = (event.target as HTMLInputElement).value
  emit('update:number', value)
  // 编号变化后作废此前的候选与回执，避免回执与输入编号脱节。
  checked.value = false
  snapshot.value = null
  candidates.value = []
  selectedId.value = null
  receipt.value = null
  error.value = ''
  emit('issued', null)
}

async function check() {
  const number = props.number.trim()
  if (!number) {
    error.value = '请先输入馆藏编号'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const data = await fetchConflict(number)
    snapshot.value = data
    candidates.value = data.候选实物
    checked.value = true
    selectedId.value = data.候选实物.length === 1 ? data.候选实物[0].book_id : null
    receipt.value = null
    emit('issued', null)
    if (!data.候选实物.length) {
      error.value = '该编号在古籍登记中未找到任何记录，请先登记古籍'
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '同号记录查询失败'
  } finally {
    loading.value = false
  }
}

async function issue() {
  if (selectedId.value === null) return
  const candidate = candidates.value.find((c) => c.book_id === selectedId.value)
  if (!candidate) return
  issuing.value = true
  error.value = ''
  try {
    const result = await issueReceipt({
      book_id: candidate.book_id,
      馆藏编号: props.number.trim(),
      核对人: verifier.value.trim(),
    })
    if (!result.ok || !result.receipt) {
      error.value = result.message || '回执出具失败'
      return
    }
    receipt.value = result.receipt
    emit('issued', result.receipt)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '回执出具失败'
  } finally {
    issuing.value = false
  }
}
</script>
