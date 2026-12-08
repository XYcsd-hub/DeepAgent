<template>
  <div class="history-card card">
    <div class="card__head">
      <span class="card__title">客户历史记录</span>
      <div class="flex-center">
        <el-tag size="small" type="info" round>共 {{ records.length }} 条</el-tag>
        <el-button text size="small" :loading="innerLoading" @click="load">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="innerLoading || loading" class="card__body">
      <el-timeline v-if="records.length">
        <el-timeline-item
          v-for="(item, index) in records"
          :key="item.id || index"
          :timestamp="formatDateTime(item.created_at || item.time || item.occurred_at)"
          placement="top"
          :type="dotType(item)"
        >
          <div class="history-item">
            <div class="history-item__head">
              <span class="history-item__title">
                {{ item.title || item.type_label || typeLabel(item.type || item.category) }}
              </span>
              <StatusTag
                v-if="item.status"
                :status="item.status"
                :category="statusCategory(item)"
              />
            </div>
            <p class="history-item__desc">{{ item.description || item.content || item.summary || '—' }}</p>
            <div v-if="item.operator || item.agent" class="history-item__meta text-muted text-small">
              处理人：{{ item.operator || item.agent }}
            </div>
          </div>
        </el-timeline-item>
      </el-timeline>

      <el-empty v-else description="暂无历史记录" :image-size="80" />
    </div>
  </div>
</template>

<script setup>
/** 客户历史记录时间线：支持外部传入 records，或按 customerId 自动加载。 */
import { computed, onMounted, ref, watch } from 'vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as customerApi from '@/api/customer'
import { formatDateTime, formatMoney, pickItems } from '@/utils/format'

const props = defineProps({
  customerId: { type: [String, Number], default: null },
  records: { type: Array, default: null },
  loading: { type: Boolean, default: false }
})

const innerRaw = ref(null)
const innerLoading = ref(false)

const TYPE_LABEL = {
  order: '订单',
  conversation: '会话',
  ticket: '工单',
  complaint: '投诉',
  refund: '退款',
  logistics: '物流',
  message: '消息'
}

function typeLabel(type) {
  return TYPE_LABEL[type] || type || '记录'
}

function statusCategory(item) {
  const type = item.type || item.category
  if (['order', 'ticket', 'refund', 'complaint', 'logistics'].includes(type)) return type
  return 'ticket'
}

function dotType(item) {
  const status = String(item.status || '')
  if (['closed', 'cancelled', 'rejected', 'failed'].includes(status)) return 'info'
  if (['resolved', 'succeeded', 'completed', 'delivered', 'approved'].includes(status)) return 'success'
  if (['open', 'urgent'].includes(status)) return 'danger'
  return 'primary'
}

/**
 * 后端 /customers/{id}/history 返回聚合结构：
 * {customer, orders: [], tickets: [], refunds: [], complaints: []}
 * 这里扁平化为时间线记录；若传入数组则直接使用。
 */
function flattenHistory(raw) {
  if (!raw || Array.isArray(raw)) return pickItems(raw)
  const list = []
  pickItems(raw.orders).forEach((item) => {
    list.push({
      id: `order-${item.id}`,
      type: 'order',
      title: `订单 ${item.order_no || `#${item.id}`}`,
      status: item.order_status,
      description: `金额 ${formatMoney(item.payable_amount ?? item.total_amount)}${
        item.shipping_address ? ` · 收货地址 ${item.shipping_address}` : ''
      }`,
      created_at: item.created_at
    })
  })
  pickItems(raw.tickets).forEach((item) => {
    list.push({
      id: `ticket-${item.id}`,
      type: 'ticket',
      title: `工单 ${item.ticket_no || `#${item.id}`}：${item.title || ''}`,
      status: item.status,
      description: item.description,
      created_at: item.created_at
    })
  })
  pickItems(raw.refunds).forEach((item) => {
    list.push({
      id: `refund-${item.id}`,
      type: 'refund',
      title: `退款 ${item.refund_no || `#${item.id}`}`,
      status: item.refund_status,
      description: `${item.refund_reason || '退款申请'} · ${formatMoney(item.refund_amount)}`,
      created_at: item.created_at
    })
  })
  pickItems(raw.complaints).forEach((item) => {
    list.push({
      id: `complaint-${item.id}`,
      type: 'complaint',
      title: `投诉 ${item.complaint_no || `#${item.id}`}`,
      status: item.status,
      description: item.complaint_content,
      created_at: item.created_at
    })
  })
  pickItems(raw.conversations).forEach((item) => {
    list.push({
      id: `conversation-${item.id}`,
      type: 'conversation',
      title: item.title || `会话 ${item.session_id || `#${item.id}`}`,
      status: item.status,
      description: `会话 ${item.session_id || item.id}`,
      created_at: item.created_at
    })
  })
  pickItems(raw.messages).forEach((item) => {
    list.push({
      id: `message-${item.id}`,
      type: 'message',
      title: `消息 #${item.id}`,
      status: null,
      description: item.content,
      created_at: item.created_at
    })
  })
  return list.sort((a, b) => {
    const timeA = new Date(a.created_at || 0).getTime() || 0
    const timeB = new Date(b.created_at || 0).getTime() || 0
    return timeB - timeA
  })
}

const records = computed(() =>
  props.records ? props.records : flattenHistory(innerRaw.value)
)

async function load() {
  if (!props.customerId) return
  innerLoading.value = true
  try {
    innerRaw.value = await customerApi.getCustomerHistory(props.customerId)
  } catch {
    innerRaw.value = null
  } finally {
    innerLoading.value = false
  }
}

watch(
  () => props.customerId,
  () => {
    if (!props.records) load()
  },
  { immediate: true }
)

onMounted(() => {
  if (!props.records && props.customerId) load()
})
</script>

<style scoped>
.history-card {
  min-height: 200px;
}

.history-item__head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.history-item__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--cs-text);
}

.history-item__desc {
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--cs-text-secondary);
  word-break: break-all;
}

.history-item__meta {
  margin-top: 4px;
}
</style>
