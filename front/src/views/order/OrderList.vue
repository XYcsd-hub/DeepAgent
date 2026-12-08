<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">订单管理</h2>
        <p class="page__desc">查询订单状态、金额与收货信息，支持取消未发货订单。</p>
      </div>
      <div class="page__actions">
        <el-button @click="fetchList">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <SearchForm
      v-model="query"
      :fields="searchFields"
      :loading="loading"
      @search="handleSearch"
    />

    <DataTable
      v-model:page="query.page"
      v-model:page-size="query.page_size"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :total="total"
      @change="fetchList"
    >
      <template #col-order_no="{ row }">
        <router-link :to="`/orders/${row.id}`" class="mono">{{ row.order_no || `#${row.id}` }}</router-link>
      </template>
      <template #col-order_status="{ row }">
        <StatusTag category="order" :status="row.order_status" />
      </template>
      <template #col-customer_id="{ row }">
        <router-link v-if="row.customer_id" :to="`/customers/${row.customer_id}`">
          {{ row.customer_name || `#${row.customer_id}` }}
        </router-link>
        <span v-else>—</span>
      </template>
      <template #col-payable_amount="{ row }">
        <span class="text-strong">{{ formatMoney(row.payable_amount ?? row.total_amount) }}</span>
      </template>
      <template #col-payment_method="{ row }">
        {{ row.payments?.[0]?.payment_method || '—' }}
      </template>
      <template #col-shipping_address="{ row }">
        <span class="text-muted">{{ truncate(row.shipping_address, 24) }}</span>
      </template>
      <template #col-created_at="{ row }">
        {{ formatDateTime(row.created_at) }}
      </template>
      <template #actions="{ row }">
        <el-button text size="small" type="primary" @click="router.push(`/orders/${row.id}`)">
          详情
        </el-button>
        <el-button
          text
          size="small"
          :disabled="!canCancel(row)"
          @click="cancel(row)"
        >
          取消订单
        </el-button>
      </template>
    </DataTable>
  </div>
</template>

<script setup>
/** 订单列表：多条件查询 + 分页 + 取消订单。 */
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import SearchForm from '@/components/common/SearchForm.vue'
import DataTable from '@/components/common/DataTable.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as orderApi from '@/api/order'
import { ORDER_STATUS_OPTIONS } from '@/utils/constants'
import { errorText, formatDateTime, formatMoney, pickItems, pickTotal, truncate } from '@/utils/format'

const router = useRouter()

const query = reactive({ page: 1, page_size: 10, keyword: '', status: '', customer_id: '' })
const rows = ref([])
const total = ref(0)
const loading = ref(false)

const searchFields = [
  { prop: 'keyword', label: '关键字', placeholder: '订单号 / 客户姓名 / 手机号', width: '230px' },
  { prop: 'status', label: '订单状态', type: 'select', options: ORDER_STATUS_OPTIONS, width: '140px' },
  { prop: 'customer_id', label: '客户 ID', type: 'number', width: '120px' }
]

const columns = [
  { prop: 'order_no', label: '订单号', minWidth: 175 },
  { prop: 'customer_id', label: '客户', minWidth: 120 },
  { prop: 'order_status', label: '状态', width: 110, align: 'center' },
  { prop: 'payable_amount', label: '应付金额', width: 130, align: 'right' },
  { prop: 'payment_method', label: '支付方式', width: 110, align: 'center' },
  { prop: 'shipping_address', label: '收货地址', minWidth: 200 },
  { prop: 'created_at', label: '创建时间', width: 165 }
]

async function fetchList() {
  loading.value = true
  try {
    const data = await orderApi.listOrders({
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword || undefined,
      status: query.status || undefined,
      customer_id: query.customer_id || undefined
    })
    rows.value = pickItems(data)
    total.value = pickTotal(data, rows.value.length)
  } catch {
    rows.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function handleSearch() {
  query.page = 1
  fetchList()
}

function canCancel(row) {
  return ['pending_payment', 'paid'].includes(String(row.order_status))
}

async function cancel(row) {
  try {
    await ElMessageBox.confirm(`确认取消订单 ${row.order_no}？`, '取消订单', {
      type: 'warning',
      confirmButtonText: '确认取消',
      cancelButtonText: '返回'
    })
  } catch {
    return
  }
  try {
    const result = await orderApi.cancelOrder(row.id, { reason: '客服后台取消' })
    ElMessage.success(
      result?.refund_no ? `订单已取消，已生成退款申请 ${result.refund_no}` : '订单已取消'
    )
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '取消失败'))
  }
}

onMounted(fetchList)
</script>
