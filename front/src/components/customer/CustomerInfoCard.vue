<template>
  <div class="customer-card card">
    <div class="customer-card__head">
      <div class="customer-card__avatar">{{ initial }}</div>
      <div class="customer-card__main">
        <div class="customer-card__name">
          {{ customer?.customer_name || '未命名客户' }}
          <StatusTag category="member" :status="customer?.membership?.membership_level || 'normal'" />
        </div>
        <div class="customer-card__meta mono">{{ customer?.customer_no || '—' }}</div>
      </div>
      <div class="customer-card__actions">
        <slot name="actions">
          <el-button v-if="customer" size="small" @click="$emit('edit', customer)">
            <el-icon><Edit /></el-icon>编辑资料
          </el-button>
        </slot>
      </div>
    </div>

    <el-skeleton v-if="loading" :rows="4" animated class="mt-16" />

    <template v-else-if="customer">
      <div class="customer-card__stats">
        <div class="customer-stat">
          <span class="customer-stat__value">{{ formatNumber(customer.membership?.points) }}</span>
          <span class="customer-stat__label">积分</span>
        </div>
        <div class="customer-stat">
          <span class="customer-stat__value">{{ formatNumber(customer.membership?.growth_value) }}</span>
          <span class="customer-stat__label">成长值</span>
        </div>
        <div class="customer-stat">
          <span class="customer-stat__value">{{ customer.membership?.membership_level || '—' }}</span>
          <span class="customer-stat__label">会员等级</span>
        </div>
      </div>

      <div class="detail-grid mt-16">
        <div class="detail-item">
          <div class="detail-item__label">手机号</div>
          <div class="detail-item__value">{{ customer.phone || '—' }}</div>
        </div>
        <div class="detail-item">
          <div class="detail-item__label">邮箱</div>
          <div class="detail-item__value">{{ customer.email || '—' }}</div>
        </div>
        <div class="detail-item">
          <div class="detail-item__label">性别</div>
          <div class="detail-item__value">{{ customer.gender || '—' }}</div>
        </div>
        <div class="detail-item">
          <div class="detail-item__label">会员有效期</div>
          <div class="detail-item__value">{{ formatDateTime(customer.membership?.expire_at) }}</div>
        </div>
        <div class="detail-item">
          <div class="detail-item__label">创建时间</div>
          <div class="detail-item__value">{{ formatDateTime(customer.created_at) }}</div>
        </div>
        <div class="detail-item">
          <div class="detail-item__label">客户来源</div>
          <div class="detail-item__value">{{ customer.customer_source || '—' }}</div>
        </div>
      </div>

      <div v-if="customer.remark" class="customer-card__remark">
        <el-icon><Memo /></el-icon>
        <span>{{ customer.remark }}</span>
      </div>
    </template>

    <el-empty v-else description="客户信息不存在或已被删除" :image-size="80" />
  </div>
</template>

<script setup>
/** 客户信息卡片：基础资料、会员等级、消费统计与标签。 */
import { computed } from 'vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { formatDateTime, formatNumber } from '@/utils/format'

const props = defineProps({
  customer: { type: Object, default: null },
  loading: { type: Boolean, default: false }
})

defineEmits(['edit'])

const initial = computed(() => (props.customer?.customer_name || '客').slice(0, 1))
</script>

<style scoped>
.customer-card {
  padding: 20px;
}

.customer-card__head {
  display: flex;
  align-items: center;
  gap: 14px;
}

.customer-card__avatar {
  width: 52px;
  height: 52px;
  border-radius: 14px;
  background: linear-gradient(135deg, #6d8bff, #4f6ef7);
  color: #ffffff;
  font-size: 22px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow: 0 6px 16px rgba(79, 110, 247, 0.28);
}

.customer-card__main {
  flex: 1;
  min-width: 0;
}

.customer-card__name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 17px;
  font-weight: 600;
  color: var(--cs-text);
}

.customer-card__meta {
  margin-top: 4px;
  color: var(--cs-text-muted);
}

.customer-card__actions {
  flex-shrink: 0;
}

.customer-card__stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-top: 18px;
  padding: 14px;
  background: #f7f9ff;
  border-radius: var(--cs-radius-sm);
}

.customer-stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.customer-stat__value {
  font-size: 18px;
  font-weight: 600;
  color: var(--cs-text);
  font-variant-numeric: tabular-nums;
}

.customer-stat__label {
  font-size: 12px;
  color: var(--cs-text-muted);
}

.tag-gap {
  margin: 0 6px 6px 0;
}

.customer-card__remark {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 16px;
  padding: 10px 12px;
  border-radius: var(--cs-radius-sm);
  background: #fff9ec;
  color: #8a6a1f;
  font-size: 13px;
  line-height: 1.6;
}
</style>
