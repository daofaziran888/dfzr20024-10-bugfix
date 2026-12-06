<template>
  <div class="modal-backdrop" data-testid="correct-modal" @click.self="emit('close')">
    <form class="modal" role="dialog" aria-modal="true" @submit.prevent="submit">
      <h3>更正馆藏编号</h3>
      <p class="dialog-hint" style="margin: 0 0 12px">
        仅更正本册记录的编号；修复工序按古籍记录 id 绑定实物，不会因改号串位。
        同一申请编号重复提交只会回放原回执，不会再次改号。
      </p>
      <div class="ref-picker">
        <div class="ref-picker-title">当前记录</div>
        <dl class="receipt-grid">
          <dt>记录 id</dt><dd>#{{ book.id }}</dd>
          <dt>当前编号</dt><dd data-testid="correct-old-number">{{ book['馆藏编号'] ?? '—' }}</dd>
          <dt>书名</dt><dd>{{ book['书名'] ?? '—' }}</dd>
        </dl>
      </div>
      <label class="dialog-field">
        <span>更正后馆藏编号（须唯一）</span>
        <input v-model="newNumber" data-testid="correct-new-number" placeholder="例如：BK-0001-乙" required />
      </label>
      <label class="dialog-field">
        <span>更正申请编号（幂等键，留空自动生成）</span>
        <input v-model="applicationNo" data-testid="correct-app-no" :placeholder="suggestedAppNo" />
      </label>
      <label class="dialog-field">
        <span>更正人</span>
        <input v-model="operator" data-testid="correct-operator" placeholder="馆员姓名" />
      </label>
      <label class="dialog-field">
        <span>更正原因</span>
        <textarea v-model="reason" data-testid="correct-reason" placeholder="例如：现场确认 BK-0001 对应甲、乙两册不同实物，乙本改用 BK-0001-乙"></textarea>
      </label>
      <p v-if="error" class="error-text" data-testid="correct-error">{{ error }}</p>
      <p v-if="duplicatedNotice" class="notice-banner success" data-testid="correct-duplicated">{{ duplicatedNotice }}</p>
      <div class="page-actions" style="justify-content: flex-end">
        <button class="btn" type="button" data-testid="correct-cancel" @click="emit('close')">取消</button>
        <button class="btn primary" type="submit" data-testid="correct-submit" :disabled="loading">
          {{ loading ? '提交中…' : '提交更正申请' }}
        </button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

import { correctBookNumber } from '@/api/identity'
import type { ActionResult, CorrectionReceipt, EntryRow } from '@/data/types'

const props = defineProps<{ book: EntryRow }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'done', result: ActionResult & { receipt?: CorrectionReceipt }): void
}>()

const suggestedAppNo = `CORR-${new Date().toISOString().slice(0, 10).replace(/-/g, '')}-${String(Number(props.book.id)).padStart(3, '0')}`
const newNumber = ref('')
const applicationNo = ref(suggestedAppNo)
const operator = ref('')
const reason = ref('')
const loading = ref(false)
const error = ref('')
const duplicatedNotice = ref('')

async function submit() {
  if (!newNumber.value.trim()) {
    error.value = '请填写更正后的馆藏编号'
    return
  }
  loading.value = true
  error.value = ''
  duplicatedNotice.value = ''
  try {
    const result = await correctBookNumber(Number(props.book.id), {
      申请编号: applicationNo.value.trim(),
      新馆藏编号: newNumber.value.trim(),
      更正人: operator.value.trim(),
      原因: reason.value.trim(),
    })
    if (!result.ok) {
      error.value = result.message || '更正失败'
      return
    }
    if (result.duplicated) {
      duplicatedNotice.value = result.message
    }
    emit('done', result)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '更正失败'
  } finally {
    loading.value = false
  }
}
</script>
