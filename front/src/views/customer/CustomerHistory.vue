<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">客户历史记录</h2>
        <p class="page__desc">
          按时间线汇总该客户的会话、订单、工单、退款与投诉记录，便于快速了解服务全貌。
        </p>
      </div>
      <div class="page__actions">
        <el-button @click="router.back()">
          <el-icon><Back /></el-icon>返回
        </el-button>
        <el-button v-if="customerId" @click="router.push(`/customers/${customerId}`)">
          客户详情
        </el-button>
      </div>
    </div>

    <div v-if="!customerId" class="card card--pad">
      <el-empty description="请从客户详情页进入，或先选择一位客户">
        <div class="customer-picker">
          <el-select
            v-model="pickedId"
            filterable
            remote
            :remote-method="searchCustomers"
            :loading="searching"
            placeholder="搜索客户姓名 / 编号"
            style="width: 280px"
          >
            <el-option
              v-for="item in customerOptions"
              :key="item.id"
              :label="`${item.customer_name}（${item.customer_no || item.id}）`"
              :value="item.id"
            />
          </el-select>
          <el-button type="primary" :disabled="!pickedId" @click="goCustomer">
            查看记录
          </el-button>
        </div>
      </el-empty>
    </div>

    <template v-else>
      <div class="card card--pad history-head">
        <div class="flex-center">
          <div class="history-head__avatar">{{ (customerName || '客').slice(0, 1) }}</div>
          <div>
            <div class="text-strong">{{ customerName || `客户 #${customerId}` }}</div>
            <div class="text-muted text-small mono">客户 ID：{{ customerId }}</div>
          </div>
        </div>
        <el-tag size="small" type="info" round>历史记录聚合</el-tag>
      </div>

      <CustomerHistory :customer-id="customerId" />
    </template>
  </div>
</template>

<script setup>
/** 客户历史记录页：从客户详情进入，也支持先搜索客户再查看。 */
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import CustomerHistory from '@/components/customer/CustomerHistory.vue'
import * as customerApi from '@/api/customer'
import { pickItems } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const customerId = ref(route.params.id || route.query.customer_id || '')
const customerName = ref('')
const pickedId = ref('')
const customerOptions = ref([])
const searching = ref(false)

async function searchCustomers(keyword) {
  searching.value = true
  try {
    const data = await customerApi.listCustomers({ keyword: keyword || undefined, page: 1, page_size: 20 })
    customerOptions.value = pickItems(data)
  } catch {
    customerOptions.value = []
  } finally {
    searching.value = false
  }
}

function goCustomer() {
  if (!pickedId.value) return
  router.push(`/customers/${pickedId.value}/history`)
}

async function loadCustomerName() {
  if (!customerId.value) return
  try {
    const data = await customerApi.getCustomer(customerId.value)
    customerName.value = data?.customer_name || ''
  } catch {
    customerName.value = ''
  }
}

watch(
  () => route.params.id,
  (value) => {
    customerId.value = value || ''
    loadCustomerName()
  },
  { immediate: true }
)

if (!customerId.value) searchCustomers('')
</script>

<style scoped>
.history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.history-head__avatar {
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: linear-gradient(135deg, #6d8bff, #4f6ef7);
  color: #ffffff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  font-weight: 600;
}

.customer-picker {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
  flex-wrap: wrap;
  justify-content: center;
}
</style>
