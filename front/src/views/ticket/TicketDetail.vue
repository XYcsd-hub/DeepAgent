<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">工单详情</h2>
        <p class="page__desc">工单信息、处理时间线与状态流转。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/tickets')">
          <el-icon><Back /></el-icon>返回列表
        </el-button>
        <el-button @click="load">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <el-skeleton v-if="loading && !ticket" :rows="6" animated class="card card--pad" />

    <template v-else>
      <el-empty v-if="!ticket" description="工单不存在">
        <el-button type="primary" @click="router.push('/tickets')">返回工单列表</el-button>
      </el-empty>

      <template v-else>
        <TicketDetail :ticket="ticket" :loading="loading">
          <template #actions>
            <el-button size="small" @click="assignVisible = true">
              <el-icon><User /></el-icon>分配
            </el-button>
            <el-button size="small" type="danger" plain @click="openEscalate">
              <el-icon><Warning /></el-icon>升级
            </el-button>
            <el-button size="small" :loading="classifying" @click="classify">
              重新分类
            </el-button>
            <el-dropdown trigger="click" @command="changeStatus">
              <el-button size="small" type="primary">
                变更状态<el-icon><ArrowDown /></el-icon>
              </el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item
                    v-for="item in statusOptionsWithoutCurrent"
                    :key="item.value"
                    :command="item.value"
                  >
                    {{ item.label }}
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button
              size="small"
              type="danger"
              plain
              :disabled="ticket.status === 'closed'"
              @click="closeTicket"
            >
              关闭工单
            </el-button>
          </template>
        </TicketDetail>

        <div class="ticket-detail__grid">
          <TicketTimeline :records="timeline" :loading="loading" @add="openAddLog" />

          <div class="card">
            <div class="card__head">
              <span class="card__title">快捷操作</span>
            </div>
            <div class="card__body">
              <div class="quick-actions">
                <el-button
                  v-for="item in flowActions"
                  :key="item.value"
                  :type="item.type"
                  plain
                  class="quick-actions__item"
                  @click="changeStatus(item.value)"
                >
                  {{ item.label }}
                </el-button>
              </div>

              <el-divider />

              <div class="related-links">
                <router-link v-if="ticket.customer_id" :to="`/customers/${ticket.customer_id}`">
                  <el-icon><User /></el-icon>查看客户画像
                </router-link>
                <router-link v-if="ticket.order_id" :to="`/orders/${ticket.order_id}`">
                  <el-icon><Goods /></el-icon>查看关联订单
                </router-link>
                <router-link to="/monitor/events">
                  <el-icon><Connection /></el-icon>在事件追踪中查看
                </router-link>
              </div>
            </div>
          </div>
        </div>
      </template>
    </template>

    <TicketAssignDialog v-model="assignVisible" :ticket="ticket" @assigned="onAssigned" />

    <!-- 升级工单 -->
    <el-dialog v-model="escalateVisible" title="升级工单" width="500px">
      <el-form :model="escalateForm" label-width="90px">
        <el-form-item label="升级原因" required>
          <el-input
            v-model="escalateForm.reason"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            placeholder="说明升级原因与客户诉求"
          />
        </el-form-item>
        <el-form-item label="转交处理人">
          <el-input-number
            v-model="escalateForm.assignee_id"
            :min="1"
            :controls="false"
            placeholder="可留空"
            style="width: 160px"
          />
        </el-form-item>
        <el-form-item label="升级优先级">
          <el-select v-model="escalateForm.priority" style="width: 160px">
            <el-option label="高" value="high" />
            <el-option label="紧急" value="urgent" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="escalateVisible = false">取消</el-button>
        <el-button type="danger" :loading="escalating" @click="submitEscalate">确认升级</el-button>
      </template>
    </el-dialog>

    <!-- 添加处理记录 -->
    <el-dialog v-model="logVisible" title="添加处理记录" width="500px">
      <el-form :model="logForm" label-width="90px">
        <el-form-item label="记录类型">
          <el-select v-model="logForm.operation_type" style="width: 100%">
            <el-option label="处理备注" value="note" />
            <el-option label="联系客户" value="contact_customer" />
            <el-option label="联系承运商" value="contact_carrier" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="记录内容" required>
          <el-input
            v-model="logForm.operation_content"
            type="textarea"
            :rows="4"
            maxlength="2000"
            show-word-limit
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="logVisible = false">取消</el-button>
        <el-button type="primary" :loading="addingLog" @click="submitLog">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 工单详情：信息 + 时间线 + 分配/状态流转/关闭。 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import TicketDetail from '@/components/ticket/TicketDetail.vue'
import TicketTimeline from '@/components/ticket/TicketTimeline.vue'
import TicketAssignDialog from '@/components/ticket/TicketAssignDialog.vue'
import * as ticketApi from '@/api/ticket'
import { TICKET_STATUS_OPTIONS } from '@/utils/constants'
import { errorText, pickItems } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const ticketId = computed(() => route.params.id)
const ticket = ref(null)
const loading = ref(false)
const assignVisible = ref(false)
const logs = ref([])
const classifying = ref(false)
const escalateVisible = ref(false)
const escalating = ref(false)
const escalateForm = ref({ reason: '', assignee_id: null, priority: 'high' })
const logVisible = ref(false)
const addingLog = ref(false)
const logForm = ref({ operation_type: 'note', operation_content: '' })

/** 与后端 ticket_service._ALLOWED_TRANSITIONS 保持一致 */
const ALLOWED_TRANSITIONS = {
  open: ['assigned', 'in_progress', 'pending_customer', 'escalated', 'resolved', 'closed'],
  assigned: ['open', 'in_progress', 'pending_customer', 'escalated', 'resolved', 'closed'],
  in_progress: ['pending_customer', 'escalated', 'resolved', 'closed'],
  pending_customer: ['in_progress', 'escalated', 'resolved', 'closed'],
  escalated: ['assigned', 'in_progress', 'resolved', 'closed'],
  resolved: ['closed', 'in_progress'],
  closed: []
}

const statusOptionsWithoutCurrent = computed(() => {
  const allowed = ALLOWED_TRANSITIONS[ticket.value?.status] || []
  return TICKET_STATUS_OPTIONS.filter(
    (item) => item.value !== ticket.value?.status && allowed.includes(item.value)
  )
})

const flowActions = computed(() => {
  const allowed = ALLOWED_TRANSITIONS[ticket.value?.status] || []
  return [
    { label: '标记已分配', value: 'assigned', type: 'warning' },
    { label: '开始处理', value: 'in_progress', type: 'primary' },
    { label: '等待客户反馈', value: 'pending_customer', type: 'warning' },
    { label: '升级工单', value: 'escalated', type: 'danger' },
    { label: '标记已解决', value: 'resolved', type: 'success' },
    { label: '关闭工单', value: 'closed', type: 'info' }
  ].filter((item) => allowed.includes(item.value))
})

const OPERATION_LABEL = {
  create: '创建工单',
  status: '状态流转',
  assign: '分配工单',
  escalate: '升级工单',
  classify: '重新分类',
  close: '关闭工单',
  note: '处理备注',
  contact_customer: '联系客户',
  contact_carrier: '联系承运商',
  other: '处理记录'
}

/** 处理记录来自后端 /tickets/{id}/logs；无日志时按工单时间字段兜底 */
const timeline = computed(() => {
  if (logs.value.length) {
    return logs.value.map((item) => ({
      id: item.id,
      title: OPERATION_LABEL[item.operation_type] || item.operation_type,
      status: item.new_status,
      content: item.operation_content,
      operator_id: item.operator_id,
      created_at: item.created_at
    }))
  }
  const value = ticket.value
  if (!value) return []
  const list = []
  if (value.created_at) {
    list.push({ title: '工单创建', status: 'open', created_at: value.created_at, operator_id: value.created_by })
  }
  if (value.assignee_id) {
    list.push({
      title: `分配给 #${value.assignee_id}`,
      status: 'assigned',
      created_at: value.updated_at || value.created_at
    })
  }
  if (value.resolved_at) {
    list.push({ title: '问题已解决', status: 'resolved', created_at: value.resolved_at })
  }
  if (value.closed_at) {
    list.push({ title: '工单关闭', status: 'closed', created_at: value.closed_at })
  }
  return list
})

async function load() {
  loading.value = true
  try {
    const [detail, ticketLogs] = await Promise.all([
      ticketApi.getTicket(ticketId.value),
      ticketApi.getTicketLogs(ticketId.value).catch(() => [])
    ])
    ticket.value = detail || null
    logs.value = pickItems(ticketLogs)
  } catch {
    ticket.value = null
    logs.value = []
  } finally {
    loading.value = false
  }
}

function openEscalate() {
  escalateForm.value = { reason: '', assignee_id: ticket.value?.assignee_id || null, priority: 'high' }
  escalateVisible.value = true
}

async function submitEscalate() {
  if (!escalateForm.value.reason.trim()) {
    ElMessage.warning('请填写升级原因')
    return
  }
  escalating.value = true
  try {
    await ticketApi.escalateTicket(ticketId.value, {
      reason: escalateForm.value.reason.trim(),
      assignee_id: escalateForm.value.assignee_id || undefined,
      priority: escalateForm.value.priority
    })
    ElMessage.success('工单已升级')
    escalateVisible.value = false
    load()
  } catch (error) {
    ElMessage.error(errorText(error, '升级失败'))
  } finally {
    escalating.value = false
  }
}

async function classify() {
  classifying.value = true
  try {
    const data = await ticketApi.classifyTicket(ticketId.value)
    ElMessage.success(
      `重新分类完成：${data?.ticket_type || '—'} / ${data?.priority || '—'}`
    )
    load()
  } catch (error) {
    ElMessage.error(errorText(error, '分类失败'))
  } finally {
    classifying.value = false
  }
}

function openAddLog() {
  logForm.value = { operation_type: 'note', operation_content: '' }
  logVisible.value = true
}

async function submitLog() {
  if (!logForm.value.operation_content.trim()) {
    ElMessage.warning('请填写处理记录内容')
    return
  }
  addingLog.value = true
  try {
    await ticketApi.addTicketLog(ticketId.value, {
      operation_type: logForm.value.operation_type,
      operation_content: logForm.value.operation_content.trim()
    })
    ElMessage.success('处理记录已添加')
    logVisible.value = false
    load()
  } catch (error) {
    ElMessage.error(errorText(error, '添加失败'))
  } finally {
    addingLog.value = false
  }
}

async function changeStatus(status) {
  if (!ticket.value?.id || status === ticket.value.status) return
  try {
    await ticketApi.updateTicketStatus(ticket.value.id, {
      status,
      remark: `客服后台将状态变更为 ${status}`
    })
    ElMessage.success('状态已更新')
    load()
  } catch (error) {
    ElMessage.error(errorText(error, '状态更新失败'))
  }
}

async function closeTicket() {
  try {
    await ElMessageBox.confirm('确认关闭该工单？关闭后不可继续流转。', '关闭工单', {
      type: 'warning',
      confirmButtonText: '关闭',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await ticketApi.closeTicket(ticket.value.id)
    ElMessage.success('工单已关闭')
    load()
  } catch (error) {
    ElMessage.error(errorText(error, '关闭失败'))
  }
}

function onAssigned() {
  load()
}

watch(ticketId, load, { immediate: true })
</script>

<style scoped>
.ticket-detail__grid {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.quick-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.quick-actions__item {
  margin-left: 0 !important;
}

.related-links {
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: 13px;
}

.related-links a {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

@media (max-width: 1024px) {
  .ticket-detail__grid {
    grid-template-columns: 1fr;
  }
}
</style>
