<template>
  <div v-if="receipt" class="modal-backdrop" data-testid="receipt-modal" @click.self="emit('close')">
    <div class="modal receipt-modal" role="dialog" aria-modal="true" aria-label="馆藏核对回执">
      <div class="receipt-head">
        <h3>{{ title }}</h3>
        <span class="receipt-stamp">凭证</span>
      </div>
      <div class="receipt-no" data-testid="receipt-no">{{ receipt['回执编号'] }}</div>
      <dl class="receipt-grid" data-testid="receipt-fields">
        <template v-for="row in entries" :key="row.label">
          <dt>{{ row.label }}</dt>
          <dd data-testid="receipt-field">{{ row.value }}</dd>
        </template>
      </dl>      <p v-if="hint" class="dialog-hint">{{ hint }}</p>
      <div class="page-actions" style="justify-content: flex-end; margin-top: 14px">
        <button class="btn primary" data-testid="receipt-close" type="button" @click="emit('close')">
          收下回执
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

type ReceiptLike = Record<string, unknown>

const props = defineProps<{
  receipt: ReceiptLike | null
  title?: string
  hint?: string
}>()

const emit = defineEmits<{ (e: 'close'): void }>()

const LABELS: Record<string, string> = {
  类型: '凭证类型',
  状态: '状态',
  馆藏编号: '登记编号',
  核对时当前编号: '该册当前编号',
  古籍记录id: '实际古籍记录 id',
  book_id: '古籍记录 id',
  书名: '书名',
  著者: '著者',
  版本年代: '版本年代',
  册数: '册数',
  保存状态: '保存状态',
  实物身份: '实物身份',
  核对人: '核对人',
  核对时间: '核对时间',
  核对说明: '核对说明',
  同号候选数: '同号候选数',
  申请编号: '更正申请编号',
  原馆藏编号: '原馆藏编号',
  新馆藏编号: '更正后编号',
  更正人: '更正人',
  更正时间: '更正时间',
  原因: '更正原因',
  来源工序id: '来源修复单 id',
}

const ORDER = [
  '类型', '状态', '申请编号', '原馆藏编号', '新馆藏编号', '馆藏编号',
  '核对时当前编号', '古籍记录id', 'book_id', '书名', '著者', '版本年代', '册数',
  '保存状态', '实物身份', '同号候选数', '核对人', '更正人', '核对时间', '更正时间',
  '核对说明', '原因', '来源工序id',
]
const HIDDEN_KEYS = new Set(['回执编号', 'receipt_no', '同号候选ids'])

const entries = computed(() => {
  if (!props.receipt) return []
  const receipt = props.receipt
  const orderedKeys = [
    ...ORDER.filter((key) => key in receipt && !HIDDEN_KEYS.has(key)),
    ...Object.keys(receipt).filter(
      (key) => !ORDER.includes(key) && !HIDDEN_KEYS.has(key),
    ),
  ]
  const result: { label: string; value: string }[] = []
  for (const key of orderedKeys) {
    const raw = receipt[key]
    if (raw === null || raw === undefined || raw === '') continue
    if (Array.isArray(raw)) continue
    let value = String(raw)
    // 古籍/工序记录 id 统一加 #，让回执“标明实际记录”一目了然。
    if (['古籍记录id', 'book_id', '来源工序id'].includes(key) && /^\d+$/.test(value)) {
      value = `#${value}`
    }
    result.push({ label: LABELS[key] ?? key, value })
  }
  return result
})

const title = computed(() => props.title ?? String(props.receipt?.['类型'] ?? '馆藏核对回执'))
</script>
