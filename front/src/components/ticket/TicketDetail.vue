<template>
  <div class="ticket-detail card">
    <div class="card__head">
      <div class="flex-center">
        <span class="card__title">工单详情</span>
        <span class="mono text-muted">{{ ticket?.ticket_no || '—' }}</span>
      </div>
      <div class="flex-center">
        <StatusTag v-if="ticket" category="priority" :status="ticket.priority" />
        <StatusTag v-if="ticket" category="ticket" :status="ticket.status" />
        <slot name="actions" />
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <el-skeleton v-if="loading && !ticket" :rows="5" animated />

      <template v-else-if="ticket">
        <h3 class="ticket-title">{{ ticket.title }}</h3>

        <div class="ticket-tags">
          <el-tag size="small" type="info" round>{{ ticket.ticket_type || 'other' }}</el-tag>
          <el-tag size="small" type="info" round>来源：{{ sourceText }}</el-tag>
          <el-tag v-if="ticket.assignee_id" size="small" type="primary" effect="plain" round>
            处理人 #{{ ticket.assignee_id }}
          </el-tag>
          <el-tag v-else size="small" type="warning" effect="plain" round>未分配</el-tag>
        </div>

        <div class="ticket-desc">{{ ticket.description || '无详细描述' }}</div>

        <div class="detail-grid mt-16">
          <div class="detail-item">
            <div class="detail-item__label">客户</div>
            <div class="detail-item__value">
              <router-link v-if="ticket.customer_id" :to="`/customers/${ticket.customer_id}`">
                {{ ticket.customer_name || `#${ticket.customer_id}` }}
              </router-link>
              <span v-else>—</span>
            </div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">关联订单</div>
            <div class="detail-item__value">
              <router-link v-if="ticket.order_id" :to="`/orders/${ticket.order_id}`">
                #{{ ticket.order_id }}
              </router-link>
              <span v-else>—</span>
            </div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">处理人</div>
            <div class="detail-item__value">{{ ticket.assignee_id ? `#${ticket.assignee_id}` : '未分配' }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">创建人</div>
            <div class="detail-item__value">{{ ticket.created_by ? `#${ticket.created_by}` : '—' }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">来源</div>
            <div class="detail-item__value">{{ sourceText }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">创建时间</div>
            <div class="detail-item__value">{{ formatDateTime(ticket.created_at) }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">解决时间</div>
            <div class="detail-item__value">{{ formatDateTime(ticket.resolved_at) }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">关闭时间</div>
            <div class="detail-item__value">{{ formatDateTime(ticket.closed_at) }}</div>
          </div>
        </div>
      </template>

      <el-empty v-else description="工单不存在或已被删除" :image-size="80" />
    </div>
  </div>
</template>

<script setup>
/** 工单详情卡片：标题、描述、SLA、处理人等信息。 */
import { computed } from 'vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { formatDateTime } from '@/utils/format'

const props = defineProps({
  ticket: { type: Object, default: null },
  loading: { type: Boolean, default: false }
})

const SOURCE_LABEL = {
  manual: '手工创建',
  chat: '智能客服',
  agent: 'Agent 自动',
  complaint: '投诉转入',
  refund: '退款转入',
  phone: '电话',
  email: '邮件'
}

const sourceText = computed(() => SOURCE_LABEL[props.ticket?.source] || props.ticket?.source || '—')
</script>

<style scoped>
.ticket-title {
  margin: 0 0 10px;
  font-size: 18px;
  font-weight: 600;
  color: var(--cs-text);
}

.ticket-tags {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.ticket-desc {
  padding: 14px 16px;
  border-radius: var(--cs-radius-sm);
  background: #fafbff;
  border-left: 3px solid var(--cs-primary);
  font-size: 14px;
  line-height: 1.8;
  color: var(--cs-text-secondary);
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
