<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">物流管理</h2>
        <p class="page__desc">查询运单轨迹、异常件与预计送达时间。</p>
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
    >
      <template #extra>
        <el-button @click="trackDialog = true">
          <el-icon><Position /></el-icon>按运单号查询
        </el-button>
      </template>
    </SearchForm>

    <DataTable
      v-model:page="query.page"
      v-model:page-size="query.page_size"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :total="total"
      @change="fetchList"
    >
      <template #col-logistics_no="{ row }">
        <router-link :to="`/logistics/${row.id}`" class="mono">{{ row.logistics_no || `#${row.id}` }}</router-link>
      </template>
      <template #col-shipping_status="{ row }">
        <StatusTag category="logistics" :status="row.shipping_status" />
      </template>
      <template #col-is_abnormal="{ row }">
        <el-tag v-if="row.tracking_info?.is_abnormal || row.shipping_status === 'exception'" size="small" type="danger" round>
          异常
        </el-tag>
        <span v-else class="text-muted">正常</span>
      </template>
      <template #col-order_id="{ row }">
        <router-link v-if="row.order_id" :to="`/orders/${row.order_id}`">#{{ row.order_id }}</router-link>
        <span v-else>—</span>
      </template>
      <template #col-expected_at="{ row }">
        {{ formatDateTime(row.tracking_info?.estimated_delivery_at) }}
      </template>
      <template #actions="{ row }">
        <el-button text size="small" type="primary" @click="router.push(`/logistics/${row.id}`)">
          轨迹
        </el-button>
        <el-button
          text
          size="small"
          type="danger"
          :disabled="Boolean(row.tracking_info?.is_abnormal)"
          @click="openReport(row)"
        >
          上报异常
        </el-button>
      </template>
    </DataTable>

    <!-- 按运单号追踪 -->
    <el-dialog v-model="trackDialog" title="按运单号查询物流" width="460px">
      <el-input
        v-model="trackingNo"
        placeholder="请输入运单号"
        clearable
        @keyup.enter="track"
      >
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <div v-if="trackResult" class="track-result">
        <div class="flex-between">
          <span class="mono">{{ trackResult.logistics_no }}</span>
          <StatusTag category="logistics" :status="trackResult.shipping_status" />
        </div>
        <p class="text-muted text-small mt-8">
          {{ trackResult.carrier || '未知承运商' }} · {{ trackResult.current_location || '位置待更新' }}
        </p>
        <el-timeline v-if="trackEvents.length" class="mt-12">
          <el-timeline-item
            v-for="(event, index) in trackEvents"
            :key="index"
            :timestamp="formatDateTime(event.time || event.created_at)"
          >
            {{ event.description || event.status }}
          </el-timeline-item>
        </el-timeline>
        <el-empty v-else description="暂无轨迹" :image-size="60" />
      </div>
      <template #footer>
        <el-button @click="trackDialog = false">关闭</el-button>
        <el-button type="primary" :loading="tracking" @click="track">查询</el-button>
      </template>
    </el-dialog>

    <!-- 上报异常 -->
    <el-dialog v-model="reportVisible" title="上报物流异常" width="460px">
      <el-form label-width="80px">
        <el-form-item label="运单号">
          <span class="mono">{{ activeRow?.logistics_no || '—' }}</span>
        </el-form-item>
        <el-form-item label="异常类型">
          <el-select v-model="reportForm.issue_type" style="width: 100%">
            <el-option label="长时间未更新" value="stale" />
            <el-option label="包裹破损" value="damaged" />
            <el-option label="配送超时" value="delay" />
            <el-option label="丢件" value="lost" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="reportForm.description" type="textarea" :rows="3" maxlength="200" show-word-limit />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reportVisible = false">取消</el-button>
        <el-button type="danger" :loading="reporting" @click="submitReport">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 物流列表：运单查询、轨迹追踪与异常上报。 */
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import SearchForm from '@/components/common/SearchForm.vue'
import DataTable from '@/components/common/DataTable.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as logisticsApi from '@/api/logistics'
import { LOGISTICS_STATUS_OPTIONS } from '@/utils/constants'
import { errorText, formatDateTime, pickItems, pickTotal } from '@/utils/format'

const router = useRouter()

const query = reactive({ page: 1, page_size: 10, keyword: '', status: '', is_abnormal: '' })
const rows = ref([])
const total = ref(0)
const loading = ref(false)

const searchFields = [
  { prop: 'keyword', label: '关键字', placeholder: '运单号 / 承运商 / 订单号', width: '220px' },
  { prop: 'status', label: '物流状态', type: 'select', options: LOGISTICS_STATUS_OPTIONS },
  {
    prop: 'is_abnormal',
    label: '是否异常',
    type: 'select',
    options: [
      { value: true, label: '仅异常' },
      { value: false, label: '仅正常' }
    ]
  }
]

const columns = [
  { prop: 'logistics_no', label: '运单号', minWidth: 175 },
  { prop: 'order_id', label: '订单', width: 100, align: 'center' },
  { prop: 'carrier', label: '承运商', width: 120 },
  { prop: 'shipping_status', label: '状态', width: 110, align: 'center' },
  { prop: 'is_abnormal', label: '异常', width: 90, align: 'center' },
  { prop: 'shipped_at', label: '发货时间', width: 165 },
  { prop: 'expected_at', label: '预计送达', width: 165 }
]

const trackDialog = ref(false)
const trackingNo = ref('')
const tracking = ref(false)
const trackResult = ref(null)
const trackEvents = ref([])

const reportVisible = ref(false)
const activeRow = ref(null)
const reporting = ref(false)
const reportForm = reactive({ issue_type: 'stale', description: '' })

async function fetchList() {
  loading.value = true
  try {
    const data = await logisticsApi.listLogistics({
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword || undefined,
      status: query.status || undefined,
      is_abnormal: typeof query.is_abnormal === 'boolean' ? query.is_abnormal : undefined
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

async function track() {
  if (!trackingNo.value.trim()) {
    ElMessage.warning('请输入运单号')
    return
  }
  tracking.value = true
  try {
    const data = await logisticsApi.trackLogistics(trackingNo.value.trim())
    trackResult.value = data || null
    trackEvents.value = pickItems(data?.events || data)
  } catch (error) {
    trackResult.value = null
    trackEvents.value = []
    ElMessage.error(errorText(error, '未查询到该运单'))
  } finally {
    tracking.value = false
  }
}

function openReport(row) {
  activeRow.value = row
  reportForm.issue_type = 'stale'
  reportForm.description = ''
  reportVisible.value = true
}

async function submitReport() {
  if (!activeRow.value?.id) return
  if (!reportForm.description.trim()) {
    ElMessage.warning('请填写异常描述（后端要求必填）')
    return
  }
  reporting.value = true
  try {
    await logisticsApi.reportIssue(activeRow.value.id, { ...reportForm })
    ElMessage.success('异常已上报，物流状态将标记为异常')
    reportVisible.value = false
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '上报失败'))
  } finally {
    reporting.value = false
  }
}

onMounted(fetchList)
</script>

<style scoped>
.track-result {
  margin-top: 16px;
  padding: 12px;
  border-radius: var(--cs-radius-sm);
  background: #fafbff;
  border: 1px solid var(--cs-border);
}
</style>
