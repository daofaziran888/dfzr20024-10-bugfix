<template>
  <div class="modal-backdrop" data-testid="restore-merge-modal" @click.self="emit('close')">
    <form class="modal" role="dialog" aria-modal="true" @submit.prevent="submit">
      <h3>合并同页段重复工序</h3>
      <p class="dialog-hint" style="margin: 0 0 12px">
        当前工单 #{{ row.id }} 已认定与以下工单同册、同页、同类损坏。
        合并后被合并单保留可追溯记录但不再单独结案，同一页段只保留一份修复成果。
      </p>
      <label class="dialog-field">
        <span>被合并的重复工单</span>
        <select v-model="mergedId" data-testid="restore-merge-select">
          <option v-for="id in linkedIds" :key="id" :value="id">修复单 #{{ id }}</option>
        </select>
      </label>
      <label class="dialog-field">
        <span>合并说明（可选）</span>
        <textarea v-model="note" data-testid="restore-merge-note" placeholder="例如：现场核对为同一册第8页虫蛀，新单为重复登记"></textarea>
      </label>
      <p v-if="error" class="error-text" data-testid="restore-merge-error">{{ error }}</p>
      <div class="page-actions" style="justify-content: flex-end">
        <button class="btn" type="button" data-testid="restore-merge-cancel" @click="emit('close')">取消</button>
        <button class="btn primary" type="submit" data-testid="restore-merge-submit" :disabled="loading || mergedId === null">
          {{ loading ? '合并中…' : '确认合并' }}
        </button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

import { runAction } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ row: EntryRow }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'done', message: string): void }>()

const linkedIds = computed<number[]>(() => {
  const raw = props.row['重复关联id']
  if (Array.isArray(raw)) return raw.map((v) => Number(v)).filter((v) => Number.isInteger(v) && v !== Number(props.row.id))
  return []
})
const mergedId = ref<number | null>(linkedIds.value[0] ?? null)
const note = ref('')
const loading = ref(false)
const error = ref('')

async function submit() {
  if (mergedId.value === null) {
    error.value = '请选择要合并的重复工单'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const result = await runAction('restore', Number(props.row.id), '合并重复工序', {
      重复id: mergedId.value,
      合并说明: note.value.trim(),
    })
    if (!result.ok) {
      error.value = result.message || '合并失败'
      return
    }
    emit('done', result.message)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '合并失败'
  } finally {
    loading.value = false
  }
}
</script>
