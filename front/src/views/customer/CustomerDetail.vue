<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">客户详情</h2>
        <p class="page__desc">客户资料、历史订单与全部服务记录。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/customers')">
          <el-icon><Back /></el-icon>返回列表
        </el-button>
        <el-button @click="loadAll">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <el-skeleton v-if="loading && !customer" :rows="6" animated class="card card--pad" />

    <template v-else>
      <el-empty v-if="!customer" description="客户不存在或已被删除">
        <el-button type="primary" @click="router.push('/customers')">返回客户列表</el-button>
      </el-empty>

      <template v-else>
        <CustomerInfoCard :customer="customer" :loading="loading" @edit="openEdit" />

        <div class="card">
          <div class="card__head">
            <span class="card__title">服务记录</span>
            <div class="flex-center">
              <el-button text size="small" @click="router.push(`/customers/${customer.id}/history`)">
                查看完整历史<el-icon><ArrowRight /></el-icon>
              </el-button>
            </div>
          </div>
          <div class="card__body">
            <el-tabs v-model="activeTab">
              <el-tab-pane label="历史订单" name="orders">
                <el-table v-if="orders.length" :data="orders" size="small" border>
                  <el-table-column prop="order_no" label="订单号" min-width="170">
                    <template #default="{ row }">
                      <router-link :to="`/orders/${row.id}`" class="mono">{{ row.order_no }}</router-link>
                    </template>
                  </el-table-column>
                  <el-table-column prop="order_status" label="状态" width="110" align="center">
                    <template #default="{ row }">
                      <StatusTag category="order" :status="row.order_status" />
                    </template>
                  </el-table-column>
                  <el-table-column prop="payable_amount" label="金额" width="130" align="right">
                    <template #default="{ row }">{{ formatMoney(row.payable_amount ?? row.total_amount) }}</template>
                  </el-table-column>
                  <el-table-column prop="created_at" label="下单时间" width="170">
                    <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
                  </el-table-column>
                  <template #empty>
                    <el-empty description="该客户暂无订单" :image-size="70" />
                  </template>
                </el-table>
                <el-empty v-else description="该客户暂无订单" :image-size="70" />
              </el-tab-pane>

              <el-tab-pane label="最近记录" name="history">
                <CustomerHistory :customer-id="customer.id" />
              </el-tab-pane>
            </el-tabs>
          </div>
        </div>
      </template>
    </template>

    <!-- 编辑客户 -->
    <el-dialog v-model="dialogVisible" title="编辑客户资料" width="540px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="姓名" prop="customer_name">
          <el-input v-model="form.customer_name" />
        </el-form-item>
        <el-form-item label="手机号" prop="phone">
          <el-input v-model="form.phone" />
        </el-form-item>
        <el-form-item label="邮箱" prop="email">
          <el-input v-model="form.email" />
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
        <el-button type="primary" :loading="saving" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 客户详情：资料卡片 + 历史订单 + 最近服务记录。 */
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import CustomerInfoCard from '@/components/customer/CustomerInfoCard.vue'
import CustomerHistory from '@/components/customer/CustomerHistory.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as customerApi from '@/api/customer'
import { MEMBER_LEVEL_OPTIONS } from '@/utils/constants'
import { errorText, formatDateTime, formatMoney, pickItems } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const customerId = computed(() => route.params.id)
const loading = ref(false)
const customer = ref(null)
const orders = ref([])
const activeTab = ref('orders')

const dialogVisible = ref(false)
const saving = ref(false)
const formRef = ref(null)
const form = reactive({
  customer_name: '',
  phone: '',
  email: '',
  membership_level: 'normal',
  remark: ''
})

const rules = {
  customer_name: [{ required: true, message: '请输入客户姓名', trigger: 'blur' }],
  email: [{ type: 'email', message: '邮箱格式不正确', trigger: 'blur' }]
}

async function loadAll() {
  if (!customerId.value) return
  loading.value = true
  try {
    customer.value = await customerApi.getCustomer(customerId.value)
  } catch {
    customer.value = null
  } finally {
    loading.value = false
  }
  loadOrders()
}

async function loadOrders() {
  try {
    orders.value = pickItems(await customerApi.getCustomerOrders(customerId.value))
  } catch {
    orders.value = []
  }
}

function openEdit(value) {
  Object.assign(form, {
    customer_name: value.customer_name || '',
    phone: value.phone || '',
    email: value.email || '',
    membership_level: value.membership?.membership_level || 'normal',
    remark: value.remark || ''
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
  saving.value = true
  try {
    const data = await customerApi.updateCustomer(customerId.value, { ...form })
    customer.value = data || { ...customer.value, ...form }
    ElMessage.success('客户资料已更新')
    dialogVisible.value = false
  } catch (error) {
    ElMessage.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}

watch(customerId, loadAll, { immediate: true })
</script>
