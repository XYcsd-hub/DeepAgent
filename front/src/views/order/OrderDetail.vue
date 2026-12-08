<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">订单详情</h2>
        <p class="page__desc">订单金额、收货信息、商品明细与状态流转记录。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/orders')">
          <el-icon><Back /></el-icon>返回列表
        </el-button>
        <el-button @click="loadAll">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <el-skeleton v-if="loading && !order" :rows="6" animated class="card card--pad" />

    <template v-else>
      <el-empty v-if="!order" description="订单不存在或已被删除">
        <el-button type="primary" @click="router.push('/orders')">返回订单列表</el-button>
      </el-empty>

      <template v-else>
        <OrderInfoCard :order="order" :loading="loading">
          <template #actions>
            <el-button
              v-if="canCancel"
              size="small"
              type="danger"
              plain
              @click="cancelOrder"
            >
              取消订单
            </el-button>
            <el-button size="small" type="warning" plain @click="openAfterSales">
              <el-icon><MagicStick /></el-icon>售后分析
            </el-button>
            <el-button size="small" @click="openRemark">
              <el-icon><Edit /></el-icon>修改备注
            </el-button>
            <el-button
              v-if="order.customer_id"
              size="small"
              @click="router.push(`/customers/${order.customer_id}`)"
            >
              查看客户
            </el-button>
          </template>
        </OrderInfoCard>

        <div v-if="afterSales" class="card">
          <div class="card__head">
            <span class="card__title">售后分析建议</span>
            <div class="flex-center">
              <el-tag :type="afterSales.eligibility?.eligible ? 'success' : 'warning'" size="small" round>
                {{ afterSales.eligibility?.eligible ? '可退款' : '不可直接退款' }}
              </el-tag>
              <el-tag size="small" type="info" round>
                建议动作：{{ afterSales.recommended_action || 'query' }}
              </el-tag>
            </div>
          </div>
          <div class="card__body">
            <ul v-if="afterSales.findings?.length" class="analysis-list">
              <li v-for="(item, index) in afterSales.findings" :key="`f-${index}`">{{ item }}</li>
            </ul>
            <ol v-if="afterSales.suggestions?.length" class="analysis-list analysis-list--ordered">
              <li v-for="(item, index) in afterSales.suggestions" :key="`s-${index}`">{{ item }}</li>
            </ol>
            <el-button
              v-if="afterSales.recommended_action === 'refund'"
              type="primary"
              size="small"
              class="mt-12"
              @click="router.push(`/refunds?order_id=${order.id}`)"
            >
              发起退款申请
            </el-button>
          </div>
        </div>

        <div class="order-detail__grid">
          <OrderStatusTimeline :items="timeline" :loading="timelineLoading" @refresh="loadTimeline" />

          <div class="card">
            <div class="card__head">
              <span class="card__title">关联信息</span>
            </div>
            <div class="card__body">
              <div class="related-list">
                <div class="related-item">
                  <span class="detail-item__label">物流</span>
                  <router-link :to="`/logistics?order_id=${order.id}`">按订单查询物流</router-link>
                </div>
                <div class="related-item">
                  <span class="detail-item__label">退款</span>
                  <router-link :to="`/refunds?order_id=${order.id}`">查看退款申请</router-link>
                </div>
                <div class="related-item">
                  <span class="detail-item__label">工单</span>
                  <router-link to="/tickets">查看工单列表</router-link>
                </div>
                <div class="related-item">
                  <span class="detail-item__label">创建时间</span>
                  <span>{{ formatDateTime(order.created_at) }}</span>
                </div>
                <div class="related-item">
                  <span class="detail-item__label">更新时间</span>
                  <span>{{ formatDateTime(order.updated_at) }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </template>
    </template>

    <el-dialog v-model="afterSalesVisible" title="售后问题分析" width="560px">
      <el-form :model="afterSalesForm" label-width="100px">
        <el-form-item label="客户描述">
          <el-input
            v-model="afterSalesForm.description"
            type="textarea"
            :rows="4"
            maxlength="1000"
            show-word-limit
            placeholder="客户反馈的问题，例如：商品破损、少件、未收到货"
          />
        </el-form-item>
        <el-form-item label="拟退款原因">
          <el-select
            v-model="afterSalesForm.refund_reason"
            filterable
            allow-create
            default-first-option
            clearable
            style="width: 100%"
          >
            <el-option label="商品质量问题" value="商品质量问题" />
            <el-option label="物流破损" value="物流破损" />
            <el-option label="七天无理由退货" value="七天无理由退货" />
            <el-option label="发错货" value="发错货" />
            <el-option label="未收到货" value="未收到货" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="afterSalesVisible = false">取消</el-button>
        <el-button type="primary" :loading="analyzingAfterSales" @click="submitAfterSales">
          开始分析
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="remarkVisible" title="修改订单备注" width="480px">
      <el-input v-model="remark" type="textarea" :rows="4" maxlength="200" show-word-limit />
      <template #footer>
        <el-button @click="remarkVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveRemark">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 订单详情：信息卡片 + 状态时间线 + 取消/备注操作。 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import OrderInfoCard from '@/components/order/OrderInfoCard.vue'
import OrderStatusTimeline from '@/components/order/OrderStatusTimeline.vue'
import * as orderApi from '@/api/order'
import { errorText, formatDateTime, pickItems } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const orderId = computed(() => route.params.id)
const order = ref(null)
const loading = ref(false)
const timeline = ref([])
const timelineLoading = ref(false)
const remarkVisible = ref(false)
const remark = ref('')
const saving = ref(false)
const afterSalesVisible = ref(false)
const analyzingAfterSales = ref(false)
const afterSales = ref(null)
const afterSalesForm = ref({ description: '', refund_reason: '' })

const canCancel = computed(() =>
  ['pending_payment', 'paid'].includes(String(order.value?.order_status))
)

async function loadOrder() {
  loading.value = true
  try {
    order.value = await orderApi.getOrder(orderId.value)
  } catch {
    order.value = null
  } finally {
    loading.value = false
  }
}

async function loadTimeline() {
  timelineLoading.value = true
  try {
    const data = await orderApi.getOrderTimeline(orderId.value)
    // 后端结构：{order_id, order_no, current_status, nodes: [{status,label,timestamp,description,completed}]}
    timeline.value = pickItems(data?.nodes || data)
  } catch {
    timeline.value = []
  } finally {
    timelineLoading.value = false
  }
}

function loadAll() {
  loadOrder()
  loadTimeline()
}

async function cancelOrder() {
  try {
    await ElMessageBox.confirm(`确认取消订单 ${order.value?.order_no}？`, '取消订单', {
      type: 'warning',
      confirmButtonText: '确认取消',
      cancelButtonText: '返回'
    })
  } catch {
    return
  }
  try {
    const result = await orderApi.cancelOrder(orderId.value, { reason: '客服后台取消' })
    ElMessage.success(
      result?.refund_no ? `订单已取消，已生成退款申请 ${result.refund_no}` : '订单已取消'
    )
    loadAll()
  } catch (error) {
    ElMessage.error(errorText(error, '取消失败'))
  }
}

function openAfterSales() {
  afterSalesForm.value = { description: '', refund_reason: '' }
  afterSalesVisible.value = true
}

async function submitAfterSales() {
  if (!afterSalesForm.value.description.trim() && !afterSalesForm.value.refund_reason) {
    ElMessage.warning('请填写客户描述或拟退款原因')
    return
  }
  analyzingAfterSales.value = true
  try {
    afterSales.value = await orderApi.afterSalesAnalysis(orderId.value, {
      description: afterSalesForm.value.description.trim() || undefined,
      refund_reason: afterSalesForm.value.refund_reason || undefined
    })
    afterSalesVisible.value = false
    ElMessage.success('售后分析完成')
  } catch (error) {
    ElMessage.error(errorText(error, '分析失败'))
  } finally {
    analyzingAfterSales.value = false
  }
}

function openRemark() {
  remark.value = order.value?.remark || ''
  remarkVisible.value = true
}

async function saveRemark() {
  saving.value = true
  try {
    await orderApi.updateOrder(orderId.value, { remark: remark.value })
    order.value = { ...order.value, remark: remark.value }
    remarkVisible.value = false
    ElMessage.success('备注已保存')
  } catch (error) {
    ElMessage.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}

watch(
  orderId,
  () => {
    loadOrder()
    loadTimeline()
  },
  { immediate: true }
)
</script>

<style scoped>
.order-detail__grid {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.related-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  font-size: 13px;
}

.analysis-list {
  margin: 0;
  padding-left: 20px;
  font-size: 13px;
  line-height: 1.9;
  color: var(--cs-text-secondary);
}

.analysis-list--ordered {
  margin-top: 10px;
}

.related-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 10px;
  border-bottom: 1px dashed var(--cs-border);
}

.related-item:last-child {
  border-bottom: none;
  padding-bottom: 0;
}

@media (max-width: 1024px) {
  .order-detail__grid {
    grid-template-columns: 1fr;
  }
}
</style>
