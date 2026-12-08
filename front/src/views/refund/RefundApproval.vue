<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">退款审批</h2>
        <p class="page__desc">核对退款金额与订单信息后，通过或驳回申请（高风险操作需填写备注）。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/refunds')">
          <el-icon><Back /></el-icon>返回列表
        </el-button>
        <el-button @click="router.push('/permission/approvals')">
          <el-icon><Stamp /></el-icon>审批中心
        </el-button>
      </div>
    </div>

    <el-skeleton v-if="loading && !refund" :rows="5" animated class="card card--pad" />

    <template v-else>
      <el-empty v-if="!refund" description="退款单不存在">
        <el-button type="primary" @click="router.push('/refunds')">返回退款列表</el-button>
      </el-empty>

      <div v-else class="approval-page">
        <RefundInfo :refund="refund" :loading="loading" />

        <RefundApproval :refund="refund" @done="handleDone" />

        <div class="card">
          <div class="card__head">
            <span class="card__title">审批说明</span>
          </div>
          <div class="card__body">
            <el-alert type="info" :closable="false" show-icon title="审批规则提示">
              <ul class="rule-list">
                <li>金额超过 ¥5000 的退款需二次复核，建议同时创建工单留痕。</li>
                <li>驳回时必须填写审核备注，便于客服向客户解释。</li>
                <li>审批结果会同步写入事件流，可在「事件追踪」中按 correlation_id 查询。</li>
              </ul>
            </el-alert>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
/** 退款审批页：展示退款信息与审批表单。 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import RefundInfo from '@/components/refund/RefundInfo.vue'
import RefundApproval from '@/components/refund/RefundApproval.vue'
import * as refundApi from '@/api/refund'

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

function handleDone() {
  load()
}

watch(refundId, load, { immediate: true })
</script>

<style scoped>
.approval-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.rule-list {
  margin: 6px 0 0;
  padding-left: 18px;
  font-size: 12.5px;
  line-height: 1.9;
}
</style>
