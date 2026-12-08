<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">投诉管理</h2>
        <p class="page__desc">记录客户投诉、智能分析情绪与严重度，并跟踪处理结果。</p>
      </div>
      <div class="page__actions">
        <el-button type="primary" @click="openCreate">
          <el-icon><Plus /></el-icon>登记投诉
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
      <template #col-complaint_no="{ row }">
        <router-link :to="`/complaints/${row.id}`" class="mono">{{ row.complaint_no || `#${row.id}` }}</router-link>
      </template>
      <template #col-severity="{ row }">
        <StatusTag category="severity" :status="row.severity || 'normal'" />
      </template>
      <template #col-status="{ row }">
        <StatusTag category="complaint" :status="row.status" />
      </template>
      <template #col-complaint_type="{ row }">
        {{ typeLabel(row.complaint_type) }}
      </template>
      <template #col-complaint_content="{ row }">
        {{ truncate(row.complaint_content, 40) }}
      </template>
      <template #col-created_at="{ row }">
        {{ formatDateTime(row.created_at) }}
      </template>
      <template #actions="{ row }">
        <el-button text size="small" type="primary" @click="router.push(`/complaints/${row.id}`)">
          详情
        </el-button>
        <el-button text size="small" @click="quickAnalyze(row)" :loading="analyzingId === row.id">
          分析
        </el-button>
      </template>
    </DataTable>

    <!-- 登记投诉 -->
    <el-dialog v-model="dialogVisible" title="登记投诉" width="560px" :close-on-click-modal="false">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item v-if="!isCustomer" label="客户 ID" prop="customer_id">
          <el-input-number v-model="form.customer_id" :min="1" :controls="false" style="width: 160px" />
        </el-form-item>
        <el-form-item label="订单 ID">
          <el-input-number v-model="form.order_id" :min="1" :controls="false" style="width: 160px" />
        </el-form-item>
        <el-form-item label="投诉分类" prop="complaint_type">
          <el-select v-model="form.complaint_type" style="width: 100%">
            <el-option v-for="item in CATEGORIES" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="投诉内容" prop="complaint_content">
          <el-input v-model="form.complaint_content" type="textarea" :rows="4" maxlength="1000" show-word-limit />
        </el-form-item>
        <el-form-item label="严重程度">
          <el-select v-model="form.severity" style="width: 160px">
            <el-option label="轻微" value="low" />
            <el-option label="一般" value="normal" />
            <el-option label="严重" value="high" />
            <el-option label="危急" value="critical" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 投诉列表：登记投诉、查看详情与一键智能分析。 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import SearchForm from '@/components/common/SearchForm.vue'
import DataTable from '@/components/common/DataTable.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as complaintApi from '@/api/complaint'
import { COMPLAINT_STATUS_OPTIONS } from '@/utils/constants'
import { errorText, formatDateTime, pickItems, pickTotal, truncate } from '@/utils/format'

const router = useRouter()
const userStore = useUserStore()
const isCustomer = computed(() => userStore.role === 'customer')

const CATEGORIES = [
  { label: '商品质量', value: 'quality' },
  { label: '物流配送', value: 'logistics' },
  { label: '服务态度', value: 'service' },
  { label: '退款售后', value: 'refund' },
  { label: '价格问题', value: 'price' },
  { label: '其他', value: 'other' }
]

const query = reactive({ page: 1, page_size: 10, keyword: '', status: '', complaint_type: '' })

function typeLabel(value) {
  return CATEGORIES.find((item) => item.value === value)?.label || value || '—'
}
const rows = ref([])
const total = ref(0)
const loading = ref(false)
const analyzingId = ref(null)

const searchFields = [
  { prop: 'keyword', label: '关键字', placeholder: '投诉编号 / 内容', width: '190px' },
  { prop: 'status', label: '状态', type: 'select', options: COMPLAINT_STATUS_OPTIONS },
  { prop: 'complaint_type', label: '分类', type: 'select', options: CATEGORIES }
]

const columns = [
  { prop: 'complaint_no', label: '投诉编号', minWidth: 160 },
  { prop: 'complaint_content', label: '投诉内容', minWidth: 220 },
  { prop: 'complaint_type', label: '分类', width: 110, align: 'center' },
  { prop: 'severity', label: '严重度', width: 100, align: 'center' },
  { prop: 'status', label: '状态', width: 110, align: 'center' },
  { prop: 'created_at', label: '提交时间', width: 165 }
]

const dialogVisible = ref(false)
const submitting = ref(false)
const formRef = ref(null)

const form = reactive({
  customer_id: null,
  order_id: null,
  complaint_type: 'service',
  complaint_content: '',
  severity: 'normal'
})

const rules = computed(() => ({
  ...(isCustomer.value
    ? {}
    : { customer_id: [{ required: true, message: '请输入客户 ID', trigger: 'blur' }] }),
  complaint_type: [{ required: true, message: '请选择分类', trigger: 'change' }],
  complaint_content: [{ required: true, message: '请填写投诉内容', trigger: 'blur' }]
}))

async function fetchList() {
  loading.value = true
  try {
    const data = await complaintApi.listComplaints({
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword || undefined,
      status: query.status || undefined,
      complaint_type: query.complaint_type || undefined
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
  Object.assign(form, {
    customer_id: null,
    order_id: null,
    complaint_type: 'service',
    complaint_content: '',
    severity: 'normal'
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
    await complaintApi.createComplaint({ ...form })
    ElMessage.success('投诉已登记')
    dialogVisible.value = false
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '提交失败'))
  } finally {
    submitting.value = false
  }
}

async function quickAnalyze(row) {
  analyzingId.value = row.id
  try {
    await complaintApi.analyzeComplaint(row.id)
    ElMessage.success('分析完成，正在跳转详情')
    router.push(`/complaints/${row.id}`)
  } catch (error) {
    ElMessage.error(errorText(error, '分析失败'))
  } finally {
    analyzingId.value = null
  }
}

onMounted(fetchList)
</script>
