<template>
  <div class="page ticket-board-page">
    <div class="page__head">
      <div>
        <h2 class="page__title">工单看板</h2>
        <p class="page__desc">
          按状态分列展示工单，支持拖拽卡片流转状态，也可点击卡片右侧按钮逐级推进。
        </p>
      </div>
      <div class="page__actions">
        <el-input
          v-model="keyword"
          size="small"
          clearable
          placeholder="搜索工单号 / 标题"
          style="width: 180px"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-select v-model="priorityFilter" size="small" clearable placeholder="优先级" style="width: 110px">
          <el-option v-for="item in PRIORITY_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
        <el-button size="small" :loading="boardLoading" @click="loadBoard">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="boardLoading" class="board">
      <div
        v-for="status in TICKET_BOARD_COLUMNS"
        :key="status"
        class="board-column"
        :class="{ 'board-column--over': dragOverStatus === status }"
        @dragover.prevent="dragOverStatus = status"
        @dragleave="dragOverStatus = ''"
        @drop="handleDrop(status)"
      >
        <div class="board-column__head">
          <div class="flex-center">
            <span class="board-column__dot" :style="{ background: statusColor(status) }"></span>
            <span class="board-column__title">{{ statusLabel(status) }}</span>
          </div>
          <el-tag size="small" type="info" round>{{ grouped[status].length }}</el-tag>
        </div>

        <div class="board-column__body">
          <div
            v-for="ticket in grouped[status]"
            :key="ticket.id"
            class="board-card"
            draggable="true"
            @dragstart="handleDragStart(ticket, $event)"
            @dragend="dragOverStatus = ''"
            @click="router.push(`/tickets/${ticket.id}`)"
          >
            <div class="board-card__head">
              <span class="mono text-muted">{{ ticket.ticket_no || `#${ticket.id}` }}</span>
              <StatusTag category="priority" :status="ticket.priority" />
            </div>
            <div class="board-card__title">{{ ticket.title }}</div>
            <div class="board-card__meta">
              <span>{{ ticket.ticket_type || 'other' }}</span>
              <span v-if="ticket.assignee_id">· 处理人 #{{ ticket.assignee_id }}</span>
              <span v-else class="text-danger">· 未分配</span>
            </div>
            <div class="board-card__footer">
              <span class="text-muted text-small">{{ formatRelativeTime(ticket.created_at) }}</span>
              <el-button
                v-if="nextStatus(status)"
                text
                size="small"
                type="primary"
                @click.stop="move(ticket, nextStatus(status))"
              >
                流转至{{ statusLabel(nextStatus(status)) }}
              </el-button>
            </div>
          </div>

          <div v-if="!grouped[status].length" class="board-column__empty">
            {{ keyword || priorityFilter ? '无匹配工单' : '暂无工单' }}
          </div>
        </div>
      </div>
    </div>

    <div class="board-tip card card--pad">
      <el-icon><InfoFilled /></el-icon>
      <span>
        拖拽卡片到目标列即可变更状态；若浏览器不支持拖拽，可使用卡片上的「流转」按钮。
        状态变更会调用 <code class="mono">POST /tickets/{id}/status</code>。
      </span>
    </div>
  </div>
</template>

<script setup>
/** 工单看板：状态分列 + 拖拽流转（可选）+ 按钮流转（兜底）。 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import StatusTag from '@/components/common/StatusTag.vue'
import { useTicketStore } from '@/stores/ticket'
import { PRIORITY_OPTIONS, TICKET_BOARD_COLUMNS, TICKET_STATUS } from '@/utils/constants'
import { errorText, formatRelativeTime } from '@/utils/format'

const router = useRouter()
const store = useTicketStore()

const keyword = ref('')
const priorityFilter = ref('')
const dragOverStatus = ref('')
const draggingId = ref(null)

const boardLoading = computed(() => store.boardLoading)

const STATUS_FLOW = {
  open: 'assigned',
  assigned: 'in_progress',
  in_progress: 'pending_customer',
  pending_customer: 'resolved',
  escalated: 'resolved',
  resolved: 'closed',
  closed: ''
}

const STATUS_COLOR = {
  open: '#f04438',
  assigned: '#f5a623',
  in_progress: '#4f6ef7',
  pending_customer: '#f5a623',
  escalated: '#d946ef',
  resolved: '#2fb344',
  closed: '#8a93a8'
}

/** 前端筛选后的分组（保留列顺序） */
const grouped = computed(() => {
  const result = {}
  const key = keyword.value.trim().toLowerCase()
  TICKET_BOARD_COLUMNS.forEach((status) => {
    result[status] = (store.board[status] || []).filter((ticket) => {
      if (priorityFilter.value && ticket.priority !== priorityFilter.value) return false
      if (!key) return true
      return (
        String(ticket.ticket_no || '').toLowerCase().includes(key) ||
        String(ticket.title || '').toLowerCase().includes(key)
      )
    })
  })
  return result
})

function statusLabel(status) {
  return TICKET_STATUS[status]?.label || status
}

function statusColor(status) {
  return STATUS_COLOR[status] || '#8a93a8'
}

function nextStatus(status) {
  return STATUS_FLOW[status] || ''
}

function loadBoard() {
  store.loadBoard()
}

function handleDragStart(ticket, event) {
  draggingId.value = ticket.id
  if (event?.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', String(ticket.id))
  }
}

async function handleDrop(status) {
  dragOverStatus.value = ''
  if (!draggingId.value) return
  const id = draggingId.value
  draggingId.value = null
  await move({ id }, status)
}

async function move(ticket, status) {
  if (!ticket?.id || !status) return
  try {
    await store.changeStatus(ticket.id, status)
    ElMessage.success(`工单已流转至「${statusLabel(status)}」`)
  } catch (error) {
    ElMessage.error(errorText(error, '状态流转失败'))
    loadBoard()
  }
}

onMounted(loadBoard)
</script>

<style scoped>
.ticket-board-page {
  min-height: calc(100vh - 140px);
}

.board {
  display: grid;
  grid-template-columns: repeat(7, minmax(200px, 1fr));
  gap: 12px;
  overflow-x: auto;
  padding-bottom: 6px;
  align-items: start;
}

.board-column {
  background: #f0f3fa;
  border-radius: var(--cs-radius);
  border: 1px solid transparent;
  display: flex;
  flex-direction: column;
  min-height: 420px;
  transition: border-color 0.16s ease, background 0.16s ease;
}

.board-column--over {
  border-color: var(--cs-primary);
  background: #e9eeff;
}

.board-column__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  border-bottom: 1px solid #e2e7f2;
}

.board-column__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.board-column__title {
  font-size: 13px;
  font-weight: 600;
  color: var(--cs-text);
}

.board-column__body {
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: calc(100vh - 260px);
  overflow-y: auto;
}

.board-card {
  background: #ffffff;
  border-radius: 10px;
  padding: 12px;
  box-shadow: 0 2px 8px rgba(17, 26, 46, 0.06);
  cursor: grab;
  display: flex;
  flex-direction: column;
  gap: 6px;
  border: 1px solid transparent;
  transition: border-color 0.16s ease, transform 0.16s ease;
}

.board-card:hover {
  border-color: #cfd9f7;
  transform: translateY(-1px);
}

.board-card:active {
  cursor: grabbing;
}

.board-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 11px;
}

.board-card__title {
  font-size: 13px;
  font-weight: 500;
  color: var(--cs-text);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.board-card__meta {
  font-size: 11.5px;
  color: var(--cs-text-muted);
}

.board-card__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  border-top: dashed 1px var(--cs-border);
  padding-top: 6px;
}

.board-column__empty {
  padding: 30px 8px;
  text-align: center;
  font-size: 12px;
  color: #a7b0c4;
}

.board-tip {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  color: var(--cs-text-secondary);
}

.board-tip code {
  background: #eef1f8;
  padding: 1px 6px;
  border-radius: 4px;
}

@media (max-width: 1600px) {
  .board {
    grid-template-columns: repeat(7, 210px);
  }
}
</style>
