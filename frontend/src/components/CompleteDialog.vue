<template>
  <div class="modal-backdrop" data-testid="restore-complete-modal" @click.self="emit('close')">
    <form class="modal" role="dialog" aria-modal="true" @submit.prevent="submit">
      <h3>修复单 #{{ row.id }} 结案</h3>
      <p class="dialog-hint" style="margin: 0 0 12px">
        实际册：记录 #{{ row['实际古籍id'] ?? '未绑定' }}
        《{{ row['实际古籍书名'] ?? '—' }}》。同一页段存在已结案重复工单时会被拦截。
      </p>
      <label class="dialog-field">
        <span>修复成果 / 完成说明</span>
        <textarea v-model="result" data-testid="restore-complete-result" placeholder="例如：第8页虫孔补缀、托裱完成，验收合格"></textarea>
      </label>
      <p v-if="error" class="error-text" data-testid="restore-complete-error">{{ error }}</p>
      <div class="page-actions" style="justify-content: flex-end">
        <button class="btn" type="button" data-testid="restore-complete-cancel" @click="emit('close')">取消</button>
        <button class="btn primary" type="submit" data-testid="restore-complete-submit" :disabled="loading">
          {{ loading ? '提交中…' : '确认结案' }}
        </button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

import { completeRestore } from '@/api/identity'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ row: EntryRow }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'done', message: string): void }>()

const result = ref(String(props.row['当前状态'] ?? ''))
const loading = ref(false)
const error = ref('')

async function submit() {
  loading.value = true
  error.value = ''
  try {
    const r = await completeRestore(Number(props.row.id), result.value.trim())
    if (!r.ok) {
      error.value = r.message || '结案失败'
      return
    }
    emit('done', r.message)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '结案失败'
  } finally {
    loading.value = false
  }
}
</script>
