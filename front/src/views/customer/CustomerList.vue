<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">客户管理</h2>
        <p class="page__desc">维护客户资料、会员等级与消费信息，支持快速进入客户画像。</p>
      </div>
      <div class="page__actions">
        <el-button type="primary" @click="openCreate">
          <el-icon><Plus /></el-icon>新建客户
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
      <template #col-customer_no="{ row }">
        <router-link :to="`/customers/${row.id}`" class="mono">{{ row.customer_no || `#${row.id}` }}</router-link>
      </template>
      <template #col-membership_level="{ row }">
        <StatusTag category="member" :status="row.membership?.membership_level || 'normal'" />
      </template>
      <template #col-points="{ row }">
        <span class="text-strong">{{ formatNumber(row.membership?.points) }}</span>
      </template>
      <template #col-growth_value="{ row }">
        {{ formatNumber(row.membership?.growth_value) }}
      </template>
      <template #actions="{ row }">
        <el-button text size="small" type="primary" @click="router.push(`/customers/${row.id}`)">
          详情
        </el-button>
        <el-button text size="small" @click="openEdit(row)">编辑</el-button>
        <el-button text size="small" type="danger" @click="remove(row)">删除</el-button>
      </template>
    </DataTable>

    <el-dialog
      v-model="dialogVisible"
      :title="mode === 'create' ? '新建客户' : '编辑客户'"
      width="540px"
      :close-on-click-modal="false"
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="姓名" prop="customer_name">
          <el-input v-model="form.customer_name" placeholder="客户姓名" />
        </el-form-item>
        <el-form-item label="手机号" prop="phone">
          <el-input v-model="form.phone" placeholder="用于客服联系" />
        </el-form-item>
        <el-form-item label="邮箱" prop="email">
          <el-input v-model="form.email" placeholder="可选" />
        </el-form-item>
        <el-form-item label="会员等级">
          <el-select v-model="form.membership_level" style="width: 100%">
            <el-option v-for="item in MEMBER_LEVEL_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="3" maxlength="200" show-word-limit />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 客户列表：搜索、分页、新建/编辑/删除与详情跳转。 */
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import SearchForm from '@/components/common/SearchForm.vue'
import DataTable from '@/components/common/DataTable.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as customerApi from '@/api/customer'
import { MEMBER_LEVEL_OPTIONS } from '@/utils/constants'
import {
  errorText,
  formatNumber,
  pickItems,
  pickTotal
} from '@/utils/format'

const router = useRouter()

const query = reactive({ page: 1, page_size: 10, keyword: '', membership_level: '' })
const rows = ref([])
const total = ref(0)
const loading = ref(false)

const searchFields = [
  { prop: 'keyword', label: '关键字', placeholder: '姓名 / 手机号 / 客户编号', width: '210px' },
  { prop: 'membership_level', label: '会员等级', type: 'select', options: MEMBER_LEVEL_OPTIONS }
]

const columns = [
  { prop: 'customer_no', label: '客户编号', minWidth: 140 },
  { prop: 'customer_name', label: '姓名', minWidth: 110 },
  { prop: 'membership_level', label: '等级', width: 110, align: 'center' },
  { prop: 'phone', label: '手机号', minWidth: 130 },
  { prop: 'points', label: '积分', width: 100, align: 'right' },
  { prop: 'growth_value', label: '成长值', width: 100, align: 'right' },
  { prop: 'remark', label: '备注', minWidth: 160 }
]

const dialogVisible = ref(false)
const mode = ref('create')
const submitting = ref(false)
const formRef = ref(null)
const editingId = ref(null)

const form = reactive({
  customer_name: '',
  phone: '',
  email: '',
  membership_level: 'normal',
  remark: ''
})

const rules = {
  customer_name: [{ required: true, message: '请输入客户姓名', trigger: 'blur' }],
  phone: [{ pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确', trigger: 'blur' }],
  email: [{ type: 'email', message: '邮箱格式不正确', trigger: 'blur' }]
}

async function fetchList() {
  loading.value = true
  try {
    const data = await customerApi.listCustomers({
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword || undefined,
      membership_level: query.membership_level || undefined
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
  mode.value = 'create'
  editingId.value = null
  Object.assign(form, { customer_name: '', phone: '', email: '', membership_level: 'normal', remark: '' })
  dialogVisible.value = true
}

function openEdit(row) {
  mode.value = 'edit'
  editingId.value = row.id
  Object.assign(form, {
    customer_name: row.customer_name || '',
    phone: row.phone || '',
    email: row.email || '',
    membership_level: row.membership?.membership_level || 'normal',
    remark: row.remark || ''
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
    const payload = { ...form }
    if (mode.value === 'create') {
      await customerApi.createCustomer(payload)
      ElMessage.success('客户已创建')
    } else {
      await customerApi.updateCustomer(editingId.value, payload)
      ElMessage.success('客户资料已更新')
    }
    dialogVisible.value = false
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '保存失败'))
  } finally {
    submitting.value = false
  }
}

async function remove(row) {
  try {
    await ElMessageBox.confirm(`确认删除客户「${row.customer_name || row.customer_no}」？`, '删除客户', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await customerApi.deleteCustomer(row.id)
    ElMessage.success('客户已删除')
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '删除失败'))
  }
}

onMounted(fetchList)
</script>
