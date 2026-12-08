<template>
  <div class="refund-info card">
    <div class="card__head">
      <div class="flex-center">
        <span class="card__title">退款信息</span>
        <span class="mono text-muted">{{ refund?.refund_no || '—' }}</span>
      </div>
      <div class="flex-center">
        <StatusTag v-if="refund" category="refund" :status="refund.refund_status" />
        <slot name="actions" />
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <el-skeleton v-if="loading && !refund" :rows="4" animated />

      <template v-else-if="refund">
        <div class="refund-amount">
          <div>
            <div class="detail-item__label">退款金额</div>
            <div class="refund-amount__value">{{ formatMoney(refund.refund_amount) }}</div>
          </div>
          <div class="refund-amount__reason">
            <div class="detail-item__label">退款原因</div>
            <div>{{ refund.refund_reason || '—' }}</div>
          </div>
        </div>

        <div class="detail-grid mt-16">
          <div class="detail-item">
            <div class="detail-item__label">关联订单</div>
            <div class="detail-item__value">
              <router-link v-if="refund.order_id" :to="`/orders/${refund.order_id}`">
                #{{ refund.order_id }}
              </router-link>
              <span v-else>—</span>
            </div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">客户</div>
            <div class="detail-item__value">
              <router-link v-if="refund.customer_id" :to="`/customers/${refund.customer_id}`">
                {{ refund.customer_name || `#${refund.customer_id}` }}
              </router-link>
              <span v-else>—</span>
            </div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">申请时间</div>
            <div class="detail-item__value">{{ formatDateTime(refund.created_at) }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">处理人</div>
            <div class="detail-item__value">{{ refund.processed_by || '—' }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">处理时间</div>
            <div class="detail-item__value">{{ formatDateTime(refund.processed_at) }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">支付流水</div>
            <div class="detail-item__value">{{ refund.payment_id || '—' }}</div>
          </div>
          <div v-if="refund.refund_reason" class="detail-item detail-item--wide">
            <div class="detail-item__label">退款说明</div>
            <div class="detail-item__value">{{ refund.refund_reason }}</div>
          </div>
        </div>

        <div v-if="eligibilityItems.length" class="refund-eligibility">
          <div class="detail-item__label">退款资格校验</div>
          <ul class="eligibility-list">
            <li v-for="(item, index) in eligibilityItems" :key="index">
              <el-icon :class="item.passed ? 'text-success' : 'text-danger'">
                <component :is="item.passed ? 'CircleCheckFilled' : 'CircleCloseFilled'" />
              </el-icon>
              <span class="eligibility-list__label">{{ item.label }}</span>
              <span class="text-muted text-small">{{ item.message }}</span>
            </li>
          </ul>
        </div>
      </template>

      <el-empty v-else description="退款单不存在" :image-size="80" />
    </div>
  </div>
</template>

<script setup>
/** 退款详情卡片：金额、原因、资格校验结果。 */
import { computed } from 'vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { formatDateTime, formatMoney, pickItems } from '@/utils/format'

const props = defineProps({
  refund: { type: Object, default: null },
  loading: { type: Boolean, default: false }
})

/** 兼容 dict / 数组两种 eligibility 结构 */
const eligibilityItems = computed(() => {
  const eligibility = props.refund?.eligibility
  if (!eligibility) return []
  if (Array.isArray(eligibility)) {
    return eligibility.map((item, index) => ({
      label: item.label || item.name || item.rule || `校验 ${index + 1}`,
      passed: item.passed ?? item.success ?? item.eligible ?? false,
      message: item.message || item.reason || item.detail || ''
    }))
  }
  const checks = pickItems(eligibility)
  if (checks.length) {
    return checks.map((item) => ({
      label: item.label || item.name || '校验项',
      passed: item.passed ?? item.success ?? false,
      message: item.message || ''
    }))
  }
  return Object.entries(eligibility)
    .filter(([, value]) => typeof value !== 'object')
    .map(([key, value]) => ({
      label: key,
      passed: Boolean(value),
      message: typeof value === 'string' ? value : ''
    }))
})
</script>

<style scoped>
.refund-amount {
  display: flex;
  align-items: flex-end;
  gap: 32px;
  flex-wrap: wrap;
  padding: 16px;
  border-radius: var(--cs-radius-sm);
  background: linear-gradient(135deg, #fff8f0, #fff3e6);
}

.refund-amount__value {
  margin-top: 4px;
  font-size: 26px;
  font-weight: 700;
  color: #d97706;
  font-variant-numeric: tabular-nums;
}

.refund-amount__reason {
  min-width: 200px;
}

.detail-item--wide {
  grid-column: 1 / -1;
}

.refund-eligibility {
  margin-top: 18px;
  padding-top: 14px;
  border-top: dashed 1px var(--cs-border);
}

.eligibility-list {
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 13px;
}

.eligibility-list li {
  display: flex;
  align-items: center;
  gap: 8px;
}

.eligibility-list__label {
  min-width: 120px;
  color: var(--cs-text-secondary);
}
</style>
