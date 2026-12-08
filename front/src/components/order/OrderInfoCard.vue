<template>
  <div class="order-card card">
    <div class="card__head">
      <div class="flex-center">
        <span class="card__title">订单信息</span>
        <span class="mono text-muted">{{ order?.order_no || '—' }}</span>
      </div>
      <div class="flex-center">
        <StatusTag v-if="order" category="order" :status="order.order_status" />
        <slot name="actions" />
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <el-skeleton v-if="loading && !order" :rows="5" animated />

      <template v-else-if="order">
        <div class="order-amount">
          <div>
            <div class="detail-item__label">应付金额</div>
            <div class="order-amount__value">{{ formatMoney(order.payable_amount ?? order.total_amount) }}</div>
          </div>
          <div class="order-amount__meta">
            <span>商品总额 {{ formatMoney(order.total_amount) }}</span>
            <span>优惠 {{ formatMoney(order.discount_amount) }}</span>
            <span>实付 {{ formatMoney(order.paid_amount) }}</span>
          </div>
        </div>

        <div class="detail-grid mt-16">
          <div class="detail-item">
            <div class="detail-item__label">客户名称</div>
            <div class="detail-item__value">{{ order.customer_name || `#${order.customer_id ?? '—'}` }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">支付方式</div>
            <div class="detail-item__value">{{ order.payments?.[0]?.payment_method || '—' }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">支付状态</div>
            <div class="detail-item__value">{{ order.payment_status || '—' }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">实付金额</div>
            <div class="detail-item__value">{{ formatMoney(order.paid_amount) }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">下单时间</div>
            <div class="detail-item__value">{{ formatDateTime(order.created_at) }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">更新时间</div>
            <div class="detail-item__value">{{ formatDateTime(order.updated_at) }}</div>
          </div>
          <div class="detail-item detail-item--wide">
            <div class="detail-item__label">收货地址</div>
            <div class="detail-item__value">{{ addressText }}</div>
          </div>
          <div v-if="order.remark" class="detail-item detail-item--wide">
            <div class="detail-item__label">订单备注</div>
            <div class="detail-item__value">{{ order.remark }}</div>
          </div>
        </div>

        <el-table v-if="items.length" :data="items" size="small" border class="mt-16">
          <el-table-column prop="name" label="商品" min-width="180">
            <template #default="{ row }">{{ row.name || row.title || row.product_name || '—' }}</template>
          </el-table-column>
          <el-table-column prop="sku" label="规格" min-width="120">
            <template #default="{ row }">{{ row.sku || row.spec || '—' }}</template>
          </el-table-column>
          <el-table-column prop="quantity" label="数量" width="80" align="center">
            <template #default="{ row }">{{ row.quantity ?? row.qty ?? 1 }}</template>
          </el-table-column>
          <el-table-column prop="price" label="单价" width="110" align="right">
            <template #default="{ row }">{{ formatMoney(row.price ?? row.unit_price) }}</template>
          </el-table-column>
        </el-table>
      </template>

      <el-empty v-else description="订单不存在或已被删除" :image-size="80" />
    </div>
  </div>
</template>

<script setup>
/** 订单详情卡片：金额概览、收货信息、商品明细。 */
import { computed } from 'vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { formatDateTime, formatMoney, pickItems } from '@/utils/format'

const props = defineProps({
  order: { type: Object, default: null },
  loading: { type: Boolean, default: false }
})

const items = computed(() => pickItems(props.order?.items))

const addressText = computed(() => {
  const address = props.order?.shipping_address
  if (!address) return '—'
  if (typeof address === 'string') return address
  const parts = [
    address.province,
    address.city,
    address.district,
    address.detail || address.address || address.street
  ].filter(Boolean)
  return parts.length ? parts.join(' ') : JSON.stringify(address)
})
</script>

<style scoped>
.order-card__head {
  display: flex;
}

.order-amount {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  padding: 16px;
  border-radius: var(--cs-radius-sm);
  background: linear-gradient(135deg, #f4f7ff, #eef2ff);
}

.order-amount__value {
  margin-top: 4px;
  font-size: 26px;
  font-weight: 700;
  color: var(--cs-primary);
  font-variant-numeric: tabular-nums;
}

.order-amount__meta {
  display: flex;
  gap: 18px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--cs-text-muted);
}

.detail-item--wide {
  grid-column: 1 / -1;
}
</style>
