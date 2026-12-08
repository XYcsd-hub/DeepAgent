<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">用户管理</h2>
        <p class="page__desc">管理后台操作员账号、角色与启用状态。</p>
      </div>
      <div class="page__actions">
        <el-button type="primary" @click="openCreate">
          <el-icon><Plus /></el-icon>新建用户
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
      <template #col-roles="{ row }">
        <span class="role-tags">
          <StatusTag
            v-for="role in row.roles?.length ? row.roles : [row.role].filter(Boolean)"
            :key="role"
            category="role"
            :status="role"
          />
        </span>
      </template>
      <template #col-is_active="{ row }">
        <el-tag size="small" :type="row.is_active ? 'success' : 'info'" round>
          {{ row.is_active ? '启用' : '停用' }}
        </el-tag>
      </template>
      <template #col-last_login_at="{ row }">
        {{ formatDateTime(row.last_login_at) }}
      </template>
      <template #actions="{ row }">
        <el-button text size="small" type="primary" @click="openEdit(row)">编辑</el-button>
        <el-button text size="small" @click="resetPassword(row)">重置密码</el-button>
        <el-button text size="small" type="danger" @click="remove(row)">删除</el-button>
      </template>
    </DataTable>

    <el-dialog
      v-model="dialogVisible"
      :title="mode === 'create' ? '新建用户' : '编辑用户'"
      width="520px"
      :close-on-click-modal="false"
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="form.username" :disabled="mode === 'edit'" placeholder="登录账号" />
        </el-form-item>
        <el-form-item label="邮箱" prop="email">
          <el-input v-model="form.email" placeholder="name@example.com" />
        </el-form-item>
        <el-form-item label="手机号" prop="phone">
          <el-input v-model="form.phone" placeholder="可选" />
        </el-form-item>
        <el-form-item v-if="mode === 'create'" label="初始密码" prop="password">
          <el-input v-model="form.password" type="password" show-password placeholder="至少 6 位" />
        </el-form-item>
        <el-form-item label="角色" prop="role_codes">
          <el-select
            v-model="form.role_codes"
            multiple
            collapse-tags
            collapse-tags-tooltip
            style="width: 100%"
            placeholder="可分配多个角色"
          >
            <el-option v-for="item in ROLE_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="form.is_active" active-text="启用" inactive-text="停用" />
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
/** 用户列表：搜索、分页、新增/编辑、重置密码、删除。 */
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import SearchForm from '@/components/common/SearchForm.vue'
import DataTable from '@/components/common/DataTable.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as userApi from '@/api/user'
import { ROLE_OPTIONS } from '@/utils/constants'
import { errorText, formatDateTime, pickItems, pickTotal } from '@/utils/format'

const query = reactive({ page: 1, page_size: 10, keyword: '', role: '', status: '' })
const rows = ref([])
const total = ref(0)
const loading = ref(false)

const searchFields = [
  { prop: 'keyword', label: '关键字', placeholder: '用户名 / 邮箱 / 手机号', width: '210px' },
  { prop: 'role', label: '角色', type: 'select', options: ROLE_OPTIONS },
  {
    prop: 'status',
    label: '状态',
    type: 'select',
    width: '120px',
    options: [
      { value: 1, label: '启用' },
      { value: 0, label: '停用' }
    ]
  }
]

const columns = [
  { prop: 'username', label: '用户名', minWidth: 130 },
  { prop: 'email', label: '邮箱', minWidth: 190 },
  { prop: 'phone', label: '手机号', width: 130 },
  { prop: 'roles', label: '角色', minWidth: 130, align: 'center' },
  { prop: 'is_active', label: '状态', width: 90, align: 'center' },
  { prop: 'last_login_at', label: '最近登录', width: 165 },
  { prop: 'created_at', label: '创建时间', width: 165 }
]

const dialogVisible = ref(false)
const mode = ref('create')
const submitting = ref(false)
const formRef = ref(null)
const editingId = ref(null)

const form = reactive({
  username: '',
  email: '',
  phone: '',
  password: '',
  role_codes: ['agent'],
  is_active: true
})

const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  email: [
    { required: true, message: '请输入邮箱', trigger: 'blur' },
    { type: 'email', message: '邮箱格式不正确', trigger: 'blur' }
  ],
  role_codes: [
    {
      type: 'array',
      required: true,
      min: 1,
      message: '请至少选择一个角色',
      trigger: 'change'
    }
  ],
  password: [{ min: 6, message: '密码至少 6 位', trigger: 'blur' }]
}

async function fetchList() {
  loading.value = true
  try {
    const data = await userApi.listUsers({
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword || undefined,
      role: query.role || undefined,
      status:
        query.status === '' || query.status === null || query.status === undefined
          ? undefined
          : query.status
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

function resetForm() {
  Object.assign(form, {
    username: '',
    email: '',
    phone: '',
    password: '',
    role_codes: ['agent'],
    is_active: true
  })
  editingId.value = null
}

function openCreate() {
  mode.value = 'create'
  resetForm()
  dialogVisible.value = true
}

function openEdit(row) {
  mode.value = 'edit'
  editingId.value = row.id
  Object.assign(form, {
    username: row.username || '',
    email: row.email || '',
    phone: row.phone || '',
    password: '',
    role_codes: row.roles?.length ? [...row.roles] : [row.role || 'agent'],
    is_active: row.is_active !== false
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
    const payload = {
      email: form.email,
      phone: form.phone || null,
      role_codes: form.role_codes,
      status: form.is_active ? 1 : 0
    }
    if (mode.value === 'create') {
      await userApi.createUser({ ...payload, username: form.username, password: form.password })
      ElMessage.success('用户已创建')
    } else {
      await userApi.updateUser(editingId.value, payload)
      ElMessage.success('用户已更新')
    }
    dialogVisible.value = false
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '保存失败'))
  } finally {
    submitting.value = false
  }
}

async function resetPassword(row) {
  try {
    const { value } = await ElMessageBox.prompt(
      `为用户「${row.username}」设置新密码（留空则自动生成）`,
      '重置密码',
      {
        confirmButtonText: '重置',
        cancelButtonText: '取消',
        inputType: 'password',
        inputPattern: /^$|^.{6,64}$/,
        inputErrorMessage: '密码长度为 6-64 位'
      }
    )
    const data = await userApi.resetPassword(row.id, value ? { new_password: value } : {})
    if (data?.new_password) {
      await ElMessageBox.alert(
        `新密码：${data.new_password}`,
        '密码已重置',
        { confirmButtonText: '我已记录' }
      )
    } else {
      ElMessage.success('密码已重置')
    }
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') {
      if (error?.response || error?.message) ElMessage.error(errorText(error, '重置失败'))
    }
  }
}

async function remove(row) {
  try {
    await ElMessageBox.confirm(`确认删除用户「${row.username}」？`, '删除用户', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await userApi.deleteUser(row.id)
    ElMessage.success('用户已删除')
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '删除失败'))
  }
}

onMounted(fetchList)
</script>

<style scoped>
.role-tags {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  justify-content: center;
}
</style>
