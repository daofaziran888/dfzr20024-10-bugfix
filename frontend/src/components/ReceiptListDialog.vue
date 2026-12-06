<template>
  <div class="modal-backdrop" data-testid="receipt-list-modal" @click.self="emit('close')">
    <div class="modal" role="dialog" aria-modal="true" style="width: min(680px, 100%)">
      <div class="receipt-head">
        <h3>馆藏核对回执</h3>
        <button class="btn" type="button" data-testid="receipt-list-refresh" @click="load">刷新</button>
      </div>
      <p v-if="loading" class="dialog-hint" data-testid="receipt-list-loading">正在读取回执…</p>
      <p v-if="error" class="error-text" data-testid="receipt-list-error">{{ error }}</p>
      <div v-if="!loading && receipts.length === 0" class="empty-state" data-testid="receipt-list-empty">
        暂无核对回执。在古籍登记行内执行「馆藏核对」，或在修复登记窗核对引用后生成。
      </div>
      <div v-else class="receipt-list" data-testid="receipt-list">
        <button
          v-for="receipt in receipts"
          :key="receipt['回执编号']"
          type="button"
          class="receipt-list-item"
          :data-testid="`receipt-item-${receipt['回执编号']}`"
          @click="emit('select', receipt)"
        >
          <div class="rl-no">{{ receipt['回执编号'] }}</div>
          <div class="rl-meta">
            {{ receipt['类型'] ?? '馆藏核对回执' }} · 编号 {{ receipt['馆藏编号'] }}
            → 记录 #{{ receipt['古籍记录id'] }}《{{ receipt['书名'] }}》 · {{ receipt['核对时间'] }}
          </div>
        </button>
      </div>
      <div class="page-actions" style="justify-content: flex-end; margin-top: 14px">
        <button class="btn primary" type="button" data-testid="receipt-list-close" @click="emit('close')">关闭</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { fetchReceipts } from '@/api/identity'
import type { CollectionReceipt } from '@/data/types'

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'select', receipt: CollectionReceipt): void
}>()

const receipts = ref<CollectionReceipt[]>([])
const loading = ref(false)
const error = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await fetchReceipts()
    receipts.value = data.items ?? []
  } catch (err) {
    error.value = err instanceof Error ? err.message : '回执读取失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>
