<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">历史会话</h2>
        <p class="page__desc">查看全部客服会话记录，支持按标题/状态筛选并回到对话继续处理。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/chat')">
          <el-icon><ChatDotRound /></el-icon>去对话
        </el-button>
        <el-button :loading="loading" @click="fetchList">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div class="stat-grid history-stats">
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">会话总数</span>
          <span class="stat-card__icon"><el-icon><ChatLineSquare /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(total) }}</div>
        <div class="stat-card__hint">当前筛选条件下的记录数</div>
      </div>
      <div class="stat-card stat-card--success">
        <div class="stat-card__top">
          <span class="stat-card__label">进行中</span>
          <span class="stat-card__icon"><el-icon><VideoPlay /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(activeCount) }}</div>
        <div class="stat-card__hint">status = active</div>
      </div>
      <div class="stat-card stat-card--warning">
        <div class="stat-card__top">
          <span class="stat-card__label">已结束</span>
          <span class="stat-card__icon"><el-icon><CircleCheck /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(closedCount) }}</div>
        <div class="stat-card__hint">status = closed / ended</div>
      </div>
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">最近活跃</span>
          <span class="stat-card__icon"><el-icon><Clock /></el-icon></span>
        </div>
        <div class="stat-card__value history-stats__time">{{ latestActiveText }}</div>
        <div class="stat-card__hint">最后一条消息时间</div>
      </div>
    </div>

    <SearchForm v-model="query" :fields="searchFields" :loading="loading" @search="handleSearch" />

    <DataTable
      v-model:page="query.page"
      v-model:page-size="query.page_size"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :total="total"
      @change="fetchList"
    >
      <template #col-title="{ row }">
        <div class="chat-title">
          <span class="chat-title__text">{{ row.title || '未命名会话' }}</span>
          <el-tag size="small" type="info" round>{{ row.channel || 'web' }}</el-tag>
        </div>
      </template>
      <template #col-conversation_no="{ row }">
        <span class="mono">{{ row.conversation_no || `#${row.id}` }}</span>
      </template>
      <template #col-status="{ row }">
        <el-tag size="small" :type="row.status === 'active' ? 'success' : 'info'" round>
          {{ row.status === 'active' ? '进行中' : '已结束' }}
        </el-tag>
      </template>
      <template #col-last_message_at="{ row }">
        {{ formatDateTime(row.last_message_at || row.updated_at) }}
      </template>
      <template #actions="{ row }">
        <el-button text size="small" type="primary" @click="openChat(row)">继续对话</el-button>
        <el-button text size="small" type="danger" @click="remove(row)">删除</el-button>
      </template>
    </DataTable>
  </div>
</template>

<script setup>
/** 历史会话列表：统计 + 筛选 + 分页 + 回到对话。 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import SearchForm from '@/components/common/SearchForm.vue'
import DataTable from '@/components/common/DataTable.vue'
import * as chatApi from '@/api/chat'
import { errorText, formatDateTime, formatNumber, pickItems, pickTotal } from '@/utils/format'

const router = useRouter()

const query = reactive({ page: 1, page_size: 10, keyword: '', status: '' })
const rows = ref([])
const total = ref(0)
const loading = ref(false)

const searchFields = [
  { prop: 'keyword', label: '标题', placeholder: '当前页标题关键字', width: '200px' },
  {
    prop: 'status',
    label: '状态',
    type: 'select',
    options: [
      { value: 'active', label: '进行中' },
      { value: 'closed', label: '已结束' }
    ]
  }
]

const columns = [
  { prop: 'conversation_no', label: '会话编号', minWidth: 160 },
  { prop: 'title', label: '标题', minWidth: 240 },
  { prop: 'customer_id', label: '客户', width: 90, align: 'center' },
  { prop: 'status', label: '状态', width: 100, align: 'center' },
  { prop: 'last_message_at', label: '最后消息', width: 170 }
]

const activeCount = computed(
  () => rows.value.filter((item) => String(item.status) === 'active').length
)
const closedCount = computed(
  () => rows.value.filter((item) => ['closed', 'ended'].includes(String(item.status))).length
)
const latestActiveText = computed(() => {
  const times = rows.value
    .map((item) => new Date(item.last_message_at || item.updated_at || 0).getTime())
    .filter((time) => !Number.isNaN(time) && time > 0)
  if (!times.length) return '—'
  const latest = new Date(Math.max(...times))
  return `${latest.getMonth() + 1}/${latest.getDate()} ${String(latest.getHours()).padStart(2, '0')}:${String(latest.getMinutes()).padStart(2, '0')}`
})

async function fetchList() {
  loading.value = true
  try {
    const data = await chatApi.listConversations({
      page: query.page,
      page_size: query.page_size,
      status: query.status || undefined
    })
    const items = pickItems(data)
    // 后端会话列表未提供 keyword 参数，标题搜索在前端过滤当前页
    const key = query.keyword.trim().toLowerCase()
    rows.value = key
      ? items.filter((item) =>
          String(item.title || item.conversation_no || '').toLowerCase().includes(key)
        )
      : items
    total.value = key ? rows.value.length : pickTotal(data, items.length)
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

function openChat(row) {
  router.push({ path: '/chat', query: { id: row.id } })
}

async function remove(row) {
  try {
    await ElMessageBox.confirm(`确认删除会话「${row.title || row.conversation_no}」？`, '删除会话', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await chatApi.deleteConversation(row.id)
    ElMessage.success('会话已删除')
    fetchList()
  } catch (error) {
    ElMessage.error(errorText(error, '删除失败'))
  }
}

onMounted(fetchList)
</script>

<style scoped>
.history-stats :deep(.stat-card__value) {
  font-size: 24px;
}

.history-stats__time {
  font-size: 19px !important;
}

.chat-title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.chat-title__text {
  color: var(--cs-text);
}
</style>
