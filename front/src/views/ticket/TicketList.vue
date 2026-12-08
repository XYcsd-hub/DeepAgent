<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">工单列表</h2>
        <p class="page__desc">客服工单的查询、创建、分配与状态流转。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/tickets/board')">
          <el-icon><Grid /></el-icon>工单看板
        </el-button>
        <el-button type="primary" @click="openCreate">
          <el-icon><Plus /></el-icon>新建工单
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
      <template #col-ticket_no="{ row }">
        <router-link :to="`/tickets/${row.id}`" class="mono">{{ row.ticket_no || `#${row.id}` }}</router-link>
      </template>
      <template #col-priority="{ row }">
        <StatusTag category="priority" :status="row.priority" />
      </template>
      <template #col-status="{ row }">
        <StatusTag category="ticket" :status="row.status" />
      </template>
      <template #col-ticket_type="{ row }">
        {{ typeLabel(row.ticket_type) }}
      </template>
      <template #col-assignee_id="{ row }">
        {{ row.assignee_id ? `#${row.assignee_id}` : '未分配' }}
      </template>
      <template #col-created_at="{ row }">
        {{ formatDateTime(row.created_at) }}
      </template>
      <template #actions="{ row }">
        <el-button text size="small" type="primary" @click="router.push(`/tickets/${row.id}`)">
          详情
        </el-button>
        <el-button text size="small" @click="openAssign(row)">分配</el-button>
        <el-button
          text
          size="small"
          type="danger"
          :disabled="row.status === 'closed'"
          @click="close(row)"
        >
          关闭
        </el-button>
      </template>
    </DataTable>

    <TicketAssignDialog
      v-model="assignVisible"
      :ticket="activeTicket"
      @assigned="onAssigned"
    />

    <!-- 新建工单 -->
    <el-dialog v-model="dialogVisible" title="新建工单" width="560px" :close-on-click-modal="false">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="标题" prop="title">
          <el-input v-model="form.title" maxlength="120" show-word-limit placeholder="简要描述问题" />
        </el-form-item>
        <el-form-item label="问题描述" prop="description">
          <el-input v-model="form.description" type="textarea" :rows="4" maxlength="1000" show-word-limit />
        </el-form-item>
        <el-form-item label="客户 ID">
          <el-input-number v-model="form.customer_id" :min="1" :controls="false" style="width: 160px" />
        </el-form-item>
        <el-form-item label="订单 ID">
          <el-input-number v-model="form.order_id" :min="1" :controls="false" style="width: 160px" />
        </el-form-item>
        <el-form-item label="分类">
          <el-select v-model="form.ticket_type" style="width: 100%">
            <el-option v-for="item in CATEGORIES" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级">
          <el-select v-model="form.priority" style="width: 160px">
            <el-option v-for="item in PRIORITY_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 工单列表：查询、创建、分配、关闭。 */
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import SearchForm from '@/components/common/SearchForm.vue'
import DataTable from '@/components/common/DataTable.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import TicketAssignDialog from '@/components/ticket/TicketAssignDialog.vue'
import * as ticketApi from '@/api/ticket'
import { PRIORITY_OPTIONS, TICKET_STATUS_OPTIONS } from '@/utils/constants'
import { errorText, formatDateTime, pickItems, pickTotal } from '@/utils/format'

const router = useRouter()

const CATEGORIES = [
  { label: '订单问题', value: 'order' },
  { label: '物流问题', value: 'logistics' },
  { label: '退款售后', value: 'refund' },
  { label: '商品质量', value: 'quality' },
  { label: '服务投诉', value: 'service' },
  { label: '其他', value: 'other' }
]

const query = reactive({
  page: 1,
  page_size: 10,
  keyword: '',
  status: '',
  priority: '',
  ticket_type: ''
})
const rows = ref([])
const total = ref(0)
const loading = ref(false)

function typeLabel(value) {
  return CATEGORIES.find((item) => item.value === value)?.label || value || '—'
}

const searchFields = [
  { prop: 'keyword', label: '关键字', placeholder: '工单号 / 标题', width: '190px' },
  { prop: 'status', label: '状态', type: 'select', options: TICKET_STATUS_OPTIONS },
  { prop: 'priority', label: '优先级', type: 'select', options: PRIORITY_OPTIONS },
  { prop: 'ticket_type', label: '分类', type: 'select', options: CATEGORIES }
]

const columns = [
  { prop: 'ticket_no', label: '工单号', minWidth: 165 },
  { prop: 'title', label: '标题', minWidth: 200 },
  { prop: 'ticket_type', label: '分类', width: 110, align: 'center' },
  { prop: 'priority', label: '优先级', width: 95, align: 'center' },
  { prop: 'status', label: '状态', width: 115, align: 'center' },
  { prop: 'assignee_id', label: '处理人', width: 110 },
  { prop: 'created_at', label: '创建时间', width: 165 }
]

const assignVisible = ref(false)
const activeTicket = ref(null)

const dialogVisible = ref(false)
const submitting = ref(false)
const formRef = ref(null)
const form = reactive({
  title: '',
  description: '',
  customer_id: null,
  order_id: null,
  ticket_type: 'other',
  priority: 'normal'
})

const rules = {
  title: [{ required: true, message: '请输入工单标题', trigger: 'blur' }],
  description: [{ required: true, message: '请填写问题描述', trigger: 'blur' }]
}

async function fetchList() {
  loading.value = true
  try {
    const data = await ticketApi.listTickets({
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword || undefined,
      status: query.status || undefined,
      priority: query.priority || undefined,
      ticket_type: query.ticket_type || undefined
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

function openAssign(row) {
  activeTicket.value = row
  assignVisible.value = true
}

function onAssigned({ assigneeId }) {
  const target = rows.value.find((item) => item.id === activeTicket.value?.id)
  if (target) {
    target.assignee_id = assigneeId
    target.status = target.status === 'open' ? 'assigned' : target.status
  }
  fetchList()
}

function openCreate() {
  Object.assign(form, {
    title: '',
    description: '',
    customer_id: null,
    order_id: null,
    ticket_type: 'other',
    priority: 'normal'
  })
  dialogVisible.value = true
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
    await ticketApi.createTicket({ ...form })
    ElMessage.success('工单已创建')
    dialogVisible.value = false
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '创建失败'))
  } finally {
    submitting.value = false
  }
}

async function close(row) {
  try {
    await ElMessageBox.confirm(`确认关闭工单 ${row.ticket_no}？`, '关闭工单', {
      type: 'warning',
      confirmButtonText: '关闭',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await ticketApi.closeTicket(row.id)
    ElMessage.success('工单已关闭')
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '关闭失败'))
  }
}

onMounted(fetchList)
</script>
