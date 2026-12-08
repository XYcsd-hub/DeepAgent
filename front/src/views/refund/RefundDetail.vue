<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">退款详情</h2>
        <p class="page__desc">退款金额、资格校验结果与审批操作。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/refunds')">
          <el-icon><Back /></el-icon>返回列表
        </el-button>
        <el-button @click="load">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
        <el-button
          v-if="refund?.refund_status === 'pending'"
          type="primary"
          @click="router.push(`/refunds/${refund.id}/approval`)"
        >
          <el-icon><Stamp /></el-icon>进入审批
        </el-button>
      </div>
    </div>

    <el-skeleton v-if="loading && !refund" :rows="5" animated class="card card--pad" />

    <template v-else>
      <el-empty v-if="!refund" description="退款单不存在">
        <el-button type="primary" @click="router.push('/refunds')">返回退款列表</el-button>
      </el-empty>

      <template v-else>
        <RefundInfo :refund="refund" :loading="loading">
          <template #actions>
            <el-button
              v-if="refund.order_id"
              size="small"
              @click="router.push(`/orders/${refund.order_id}`)"
            >
              查看订单
            </el-button>
          </template>
        </RefundInfo>

        <div class="refund-detail__grid">
          <RefundApproval v-if="refund.refund_status === 'pending'" :refund="refund" @done="load" />

          <div v-else class="card">
            <div class="card__head">
              <span class="card__title">审批结果</span>
              <StatusTag category="refund" :status="refund.refund_status" />
            </div>
            <div class="card__body">
              <el-result
                :icon="refund.refund_status === 'rejected' ? 'error' : 'success'"
                :title="refund.refund_status === 'rejected' ? '申请已驳回' : '申请已通过'"
                :sub-title="refund.refund_reason || '无审核备注'"
              />
            </div>
          </div>

          <div class="card">
            <div class="card__head">
              <span class="card__title">处理进度</span>
            </div>
            <div class="card__body">
              <el-timeline>
                <el-timeline-item
                  :timestamp="formatDateTime(refund.created_at)"
                  type="primary"
                  placement="top"
                >
                  客户提交退款申请
                </el-timeline-item>
                <el-timeline-item
                  v-if="refund.processed_by || refund.processed_at"
                  :timestamp="formatDateTime(refund.processed_at || refund.updated_at)"
                  type="success"
                  placement="top"
                >
                  人工审批完成（处理人 #{{ refund.processed_by || '—' }}）
                </el-timeline-item>
                <el-timeline-item
                  v-if="refund.refund_status === 'refunded'"
                  :timestamp="formatDateTime(refund.processed_at || refund.updated_at)"
                  type="success"
                  placement="top"
                >
                  退款到账
                </el-timeline-item>
              </el-timeline>
            </div>
          </div>
        </div>
      </template>
    </template>
  </div>
</template>

<script setup>
/** 退款详情：信息卡片 + 审批组件 + 处理进度。 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import RefundInfo from '@/components/refund/RefundInfo.vue'
import RefundApproval from '@/components/refund/RefundApproval.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as refundApi from '@/api/refund'
import { formatDateTime } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const refundId = computed(() => route.params.id)
const refund = ref(null)
const loading = ref(false)

async function load() {
  loading.value = true
  try {
    refund.value = await refundApi.getRefund(refundId.value)
  } catch {
    refund.value = null
  } finally {
    loading.value = false
  }
}

watch(refundId, load, { immediate: true })
</script>

<style scoped>
.refund-detail__grid {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

@media (max-width: 1024px) {
  .refund-detail__grid {
    grid-template-columns: 1fr;
  }
}
</style>
