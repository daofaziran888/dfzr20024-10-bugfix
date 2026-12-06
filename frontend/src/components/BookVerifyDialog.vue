<template>
  <div class="modal-backdrop" data-testid="book-verify-modal" @click.self="emit('close')">
    <form class="modal" role="dialog" aria-modal="true" @submit.prevent="submit">
      <h3>馆藏核对 · 出具核对回执</h3>
      <p class="dialog-hint" style="margin: 0 0 12px">
        请现场核对实物与著录一致；回执将明确标明实际古籍记录，修复登记凭回执绑定本册。
      </p>
      <div class="ref-picker">
        <div class="ref-picker-title">待核对古籍记录</div>
        <dl class="receipt-grid">
          <dt>记录 id</dt><dd data-testid="verify-book-id">#{{ book.id }}</dd>
          <dt>馆藏编号</dt><dd data-testid="verify-book-number">{{ book['馆藏编号'] ?? '—' }}</dd>
          <dt>书名</dt><dd>{{ book['书名'] ?? '—' }}</dd>
          <dt>版本年代</dt><dd>{{ book['版本年代'] ?? '—' }}</dd>
          <dt>册数 / 状态</dt><dd>{{ book['册数'] ?? '—' }} / {{ book.status }}</dd>
        </dl>
      </div>
      <label class="dialog-field">
        <span>核对人（修复师/馆员）</span>
        <input v-model="verifier" data-testid="verify-verifier" placeholder="例如：李修复师" />
      </label>
      <label class="dialog-field">
        <span>核对说明（实物特征、页码虫蛀等）</span>
        <textarea v-model="note" data-testid="verify-note" placeholder="例如：比对第8页虫孔位置与纸张纹路，确认为甲本"></textarea>
      </label>
      <p v-if="error" class="error-text" data-testid="verify-error">{{ error }}</p>
      <div class="page-actions" style="justify-content: flex-end">
        <button class="btn" type="button" data-testid="verify-cancel" @click="emit('close')">取消</button>
        <button class="btn primary" type="submit" data-testid="verify-submit" :disabled="loading">
          {{ loading ? '出具中…' : '核对并出具回执' }}
        </button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

import { verifyBookRecord } from '@/api/identity'
import type { EntryRow } from '@/data/types'
import type { CollectionReceipt } from '@/data/types'

const props = defineProps<{ book: EntryRow }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'issued', receipt: CollectionReceipt): void
}>()

const verifier = ref('')
const note = ref('')
const loading = ref(false)
const error = ref('')

async function submit() {
  loading.value = true
  error.value = ''
  try {
    const result = await verifyBookRecord(Number(props.book.id), {
      核对人: verifier.value.trim(),
      核对说明: note.value.trim(),
    })
    if (!result.ok || !result.receipt) {
      error.value = result.message || '馆藏核对失败'
      return
    }
    emit('issued', result.receipt)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '馆藏核对失败'
  } finally {
    loading.value = false
  }
}
</script>
