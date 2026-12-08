<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">退款管理</h2>
        <p class="page__desc">退款申请、资格校验与人工审批全流程。</p>
      </div>
      <div class="page__actions">
        <el-button type="primary" @click="openCreate">
          <el-icon><Plus /></el-icon>新建退款申请
        </el-button>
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
      <template #col-refund_no="{ row }">
        <router-link :to="`/refunds/${row.id}`" class="mono">{{ row.refund_no || `#${row.id}` }}</router-link>
      </template>
      <template #col-refund_amount="{ row }">
        <span class="text-strong">{{ formatMoney(row.refund_amount) }}</span>
      </template>
      <template #col-refund_status="{ row }">
        <StatusTag category="refund" :status="row.refund_status" />
      </template>
      <template #col-refund_reason="{ row }">
        {{ truncate(row.refund_reason, 24) }}
      </template>
      <template #col-order_id="{ row }">
        <router-link v-if="row.order_id" :to="`/orders/${row.order_id}`">#{{ row.order_id }}</router-link>
        <span v-else>—</span>
      </template>
      <template #col-created_at="{ row }">
        {{ formatDateTime(row.created_at) }}
      </template>
      <template #actions="{ row }">
        <el-button text size="small" type="primary" @click="router.push(`/refunds/${row.id}`)">
          详情
        </el-button>
        <el-button
          v-if="row.refund_status === 'pending'"
          text
          size="small"
          @click="router.push(`/refunds/${row.id}/approval`)"
        >
          审批
        </el-button>
      </template>
    </DataTable>

    <!-- 新建退款申请 -->
    <el-dialog v-model="dialogVisible" title="新建退款申请" width="560px" :close-on-click-modal="false">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="订单 ID" prop="order_id">
          <el-input-number v-model="form.order_id" :min="1" :controls="false" style="width: 160px" />
          <el-button
            class="ml-8"
            size="small"
            :loading="checking"
            :disabled="!form.order_id"
            @click="checkEligibility"
          >
            校验退款资格
          </el-button>
        </el-form-item>
        <el-form-item label="退款金额" prop="amount">
          <el-input-number v-model="form.amount" :min="0" :precision="2" :controls="false" style="width: 160px" />
          <span class="text-muted text-small ml-8">留空则由后端按订单计算</span>
        </el-form-item>
        <el-form-item label="退款原因" prop="reason">
          <el-select v-model="form.reason" filterable allow-create default-first-option style="width: 100%">
            <el-option v-for="reason in REASONS" :key="reason" :label="reason" :value="reason" />
          </el-select>
        </el-form-item>
        <el-form-item label="问题描述">
          <el-input v-model="form.description" type="textarea" :rows="3" maxlength="300" show-word-limit />
        </el-form-item>
      </el-form>

      <el-alert
        v-if="eligibility"
        :type="eligibility.ok ? 'success' : 'warning'"
        :closable="false"
        show-icon
        :title="eligibility.message"
        class="mt-8"
      >
        <ul v-if="eligibility.checks.length" class="check-list">
          <li v-for="(item, index) in eligibility.checks" :key="index">
            {{ item.label }}：{{ item.message || (item.passed ? '通过' : '不通过') }}
          </li>
        </ul>
      </el-alert>

      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">提交申请</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 退款申请列表：查询、新建（含资格校验）与审批入口。 */
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import SearchForm from '@/components/common/SearchForm.vue'
import DataTable from '@/components/common/DataTable.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as refundApi from '@/api/refund'
import { REFUND_STATUS_OPTIONS } from '@/utils/constants'
import { errorText, formatDateTime, formatMoney, pickItems, pickTotal, truncate } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const REASONS = ['商品质量问题', '七天无理由退货', '物流破损', '发错货', '未收到货', '重复下单']

const query = reactive({
  page: 1,
  page_size: 10,
  keyword: '',
  status: '',
  order_id: route.query.order_id ? Number(route.query.order_id) : ''
})
const rows = ref([])
const total = ref(0)
const loading = ref(false)

const searchFields = [
  { prop: 'keyword', label: '关键字', placeholder: '退款单号 / 订单号', width: '210px' },
  { prop: 'status', label: '状态', type: 'select', options: REFUND_STATUS_OPTIONS },
  { prop: 'order_id', label: '订单 ID', type: 'number', width: '120px' }
]

const columns = [
  { prop: 'refund_no', label: '退款单号', minWidth: 175 },
  { prop: 'order_id', label: '订单', width: 100, align: 'center' },
  { prop: 'customer_id', label: '客户', width: 100, align: 'center' },
  { prop: 'refund_amount', label: '金额', width: 120, align: 'right' },
  { prop: 'refund_reason', label: '原因', minWidth: 160 },
  { prop: 'refund_status', label: '状态', width: 110, align: 'center' },
  { prop: 'created_at', label: '申请时间', width: 165 }
]

const dialogVisible = ref(false)
const submitting = ref(false)
const checking = ref(false)
const eligibility = ref(null)
const formRef = ref(null)

const form = reactive({
  order_id: null,
  amount: 0,
  reason: '',
  description: ''
})

const rules = {
  order_id: [{ required: true, message: '请输入订单 ID', trigger: 'blur' }],
  amount: [{ type: 'number', message: '退款金额必须为数字', trigger: 'blur' }],
  reason: [{ required: true, message: '请选择或输入退款原因', trigger: 'change' }]
}

async function fetchList() {
  loading.value = true
  try {
    const data = await refundApi.listRefunds({
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword || undefined,
      status: query.status || undefined,
      order_id: query.order_id || undefined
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

function openCreate() {
  Object.assign(form, { order_id: null, amount: 0, reason: '', description: '' })
  eligibility.value = null
  dialogVisible.value = true
}

async function checkEligibility() {
  if (!form.order_id) return
  checking.value = true
  try {
    const data = await refundApi.checkEligibility({
      order_id: form.order_id,
      reason: form.reason || undefined
    })
    // 后端结构：{eligible, reasons: [], suggested_amount, max_refundable_amount, days_since_delivery, policy}
    const reasons = Array.isArray(data?.reasons) ? data.reasons : []
    const checks = []
    if (data?.days_since_delivery !== undefined && data?.days_since_delivery !== null) {
      checks.push({
        label: '签收时长',
        passed: data.eligible !== false,
        message: `已签收 ${data.days_since_delivery} 天`
      })
    }
    if (data?.max_refundable_amount !== undefined) {
      checks.push({
        label: '最大可退金额',
        passed: true,
        message: `¥${Number(data.max_refundable_amount || 0).toFixed(2)}`
      })
    }
    if (data?.suggested_amount) {
      checks.push({
        label: '建议退款金额',
        passed: true,
        message: `¥${Number(data.suggested_amount).toFixed(2)}`
      })
    }
    if (data?.policy && typeof data.policy === 'object') {
      Object.entries(data.policy).forEach(([key, value]) => {
        if (typeof value === 'boolean') {
          checks.push({ label: key, passed: value, message: value ? '满足' : '不满足' })
        }
      })
    }
    eligibility.value = {
      ok: data?.eligible !== false,
      message: data?.eligible
        ? `该订单满足退款条件（订单状态：${data.order_status || '—'}）`
        : `该订单不满足退款条件${reasons.length ? `：${reasons.join('；')}` : ''}`,
      checks
    }
    if (data?.suggested_amount && !form.amount) {
      form.amount = Number(data.suggested_amount)
    }
  } catch (error) {
    eligibility.value = {
      ok: false,
      message: errorText(error, '资格校验失败，可直接提交申请'),
      checks: []
    }
  } finally {
    checking.value = false
  }
}

async function submit() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  submitting.value = true
  try {
    const payload = {
      order_id: form.order_id,
      reason: form.reason,
      description: form.description || null
    }
    // 金额留空时由后端按订单计算；0 不合法（后端要求 gt=0）
    if (Number(form.amount) > 0) payload.amount = Number(form.amount)
    await refundApi.createRefund(payload)
    ElMessage.success('退款申请已提交')
    dialogVisible.value = false
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '提交失败'))
  } finally {
    submitting.value = false
  }
}

onMounted(fetchList)
</script>

<style scoped>
.ml-8 {
  margin-left: 8px;
}

.check-list {
  margin: 6px 0 0;
  padding-left: 18px;
  font-size: 12px;
  line-height: 1.8;
}
</style>
