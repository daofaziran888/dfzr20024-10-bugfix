<template>
  <div class="modal-backdrop" data-testid="restore-verify-modal" @click.self="emit('close')">
    <form class="modal" role="dialog" aria-modal="true" @submit.prevent="submit">
      <h3>核对历史工序的实际册</h3>
      <p class="dialog-hint" style="margin: 0 0 12px">
        修复单 #{{ row.id }} 原编号「{{ row['古籍编号'] }}」与原处理事实保留不变；
        请在现场核对后选定实际册，系统据此认定是否与新工序同册同页同类。
      </p>

      <div v-if="loadingCandidates" class="dialog-hint" data-testid="restore-verify-loading">正在加载同号候选实物…</div>
      <p v-if="loadError" class="error-text" data-testid="restore-verify-load-error">{{ loadError }}</p>

      <div v-if="candidates.length" class="candidate-list" data-testid="restore-verify-candidates">
        <button
          v-for="candidate in candidates"
          :key="candidate.book_id"
          type="button"
          class="candidate-card"
          :class="{ selected: selectedId === candidate.book_id }"
          :data-testid="`restore-verify-candidate-${candidate.book_id}`"
          @click="selectedId = candidate.book_id"
        >
          <span class="candidate-main">
            <span class="candidate-title">#{{ candidate.book_id }}《{{ candidate.书名 }}》</span>
            <span class="candidate-meta">
              {{ candidate.版本年代 || '年代未著录' }} · 册数 {{ candidate.册数 || '—' }} ·
              当前编号 {{ candidate.馆藏编号 }}
            </span>
            <span class="candidate-relation">身份关系：{{ candidate.身份关系 }}</span>
          </span>
        </button>
      </div>
      <p v-else-if="!loadingCandidates" class="dialog-hint">未找到该编号的候选实物记录。</p>

      <label class="dialog-field" style="margin-top: 12px">
        <span>核对人</span>
        <input v-model="verifier" data-testid="restore-verify-person" placeholder="馆员/修复师姓名" />
      </label>
      <label class="dialog-field">
        <span>现场核对说明</span>
        <textarea v-model="note" data-testid="restore-verify-note" placeholder="例如：比对第8页虫孔位置，确认为乙本"></textarea>
      </label>
      <p v-if="error" class="error-text" data-testid="restore-verify-error">{{ error }}</p>
      <div class="page-actions" style="justify-content: flex-end">
        <button class="btn" type="button" data-testid="restore-verify-cancel" @click="emit('close')">取消</button>
        <button class="btn primary" type="submit" data-testid="restore-verify-submit" :disabled="submitting || selectedId === null">
          {{ submitting ? '核对提交中…' : '确认实际册并核对' }}
        </button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { fetchConflict, verifyRestoreObject } from '@/api/identity'
import type { EntryRow, BookCandidate } from '@/data/types'

const props = defineProps<{ row: EntryRow }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'done', message: string): void
}>()

const candidates = ref<BookCandidate[]>([])
const selectedId = ref<number | null>(null)
const verifier = ref('')
const note = ref('')
const loadingCandidates = ref(true)
const loadError = ref('')
const submitting = ref(false)
const error = ref('')

onMounted(async () => {
  try {
    const number = String(props.row['古籍编号'] ?? '').trim()
    const snapshot = await fetchConflict(number)
    candidates.value = snapshot.候选实物
    // 若工单已绑定实际册，默认选中该册。
    const bound = Number(props.row['实际古籍id'] ?? 0)
    if (bound && candidates.value.some((c) => c.book_id === bound)) {
      selectedId.value = bound
    }
  } catch (err) {
    loadError.value = err instanceof Error ? err.message : '候选实物加载失败'
  } finally {
    loadingCandidates.value = false
  }
})

async function submit() {
  if (selectedId.value === null) {
    error.value = '请选择现场核对确认的实际册'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const result = await verifyRestoreObject(Number(props.row.id), {
      book_id: selectedId.value,
      核对人: verifier.value.trim(),
      核对说明: note.value.trim(),
    })
    if (!result.ok) {
      error.value = result.message || '核对失败'
      return
    }
    emit('done', result.message)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '核对失败'
  } finally {
    submitting.value = false
  }
}
</script>
