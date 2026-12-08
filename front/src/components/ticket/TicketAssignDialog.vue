<template>
  <el-dialog
    :model-value="modelValue"
    title="分配工单"
    width="480px"
    :close-on-click-modal="false"
    @update:model-value="$emit('update:modelValue', $event)"
    @open="handleOpen"
  >
    <div v-if="ticket" class="assign-ticket">
      <span class="mono text-muted">{{ ticket.ticket_no }}</span>
      <span class="assign-ticket__title">{{ ticket.title }}</span>
    </div>

    <el-form label-width="80px" class="mt-12">
      <el-form-item label="客服">
        <el-select
          v-model="form.assignee_id"
          placeholder="请选择处理人"
          filterable
          style="width: 100%"
          :loading="loading"
        >
          <el-option
            v-for="agent in agents"
            :key="agent.id"
            :label="agent.full_name || agent.username"
            :value="agent.id"
          >
            <span>{{ agent.full_name || agent.username }}</span>
            <span class="text-muted text-small" style="float: right">{{ agent.role }}</span>
          </el-option>
        </el-select>
        <div v-if="!agents.length && !loading" class="text-muted text-small mt-8">
          未获取到客服列表，请确认后端用户接口可用
        </div>
      </el-form-item>
      <el-form-item label="备注">
        <el-input
          v-model="form.remark"
          type="textarea"
          :rows="3"
          maxlength="200"
          show-word-limit
          placeholder="可填写分配说明"
        />
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="$emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">确认分配</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
/** 工单分配弹窗：拉取客服列表并提交分配。 */
import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import * as ticketApi from '@/api/ticket'
import * as userApi from '@/api/user'
import { errorText, pickItems } from '@/utils/format'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  ticket: { type: Object, default: null }
})

const emit = defineEmits(['update:modelValue', 'assigned'])

const agents = ref([])
const loading = ref(false)
const submitting = ref(false)

const form = reactive({
  assignee_id: null,
  remark: ''
})

async function loadAgents() {
  loading.value = true
  try {
    const data = await userApi.listUsers({ role: 'agent', page: 1, page_size: 100 })
    agents.value = pickItems(data).filter((item) => item.role !== 'customer')
  } catch {
    agents.value = []
  } finally {
    loading.value = false
  }
}

function handleOpen() {
  form.assignee_id = props.ticket?.assignee_id || null
  form.remark = ''
  if (!agents.value.length) loadAgents()
}

async function submit() {
  if (!form.assignee_id) {
    ElMessage.warning('请选择处理人')
    return
  }
  if (!props.ticket?.id) return
  submitting.value = true
  try {
    const data = await ticketApi.assignTicket(props.ticket.id, {
      assignee_id: form.assignee_id,
      remark: form.remark
    })
    ElMessage.success('工单已分配')
    emit('assigned', { ticket: props.ticket, data, assigneeId: form.assignee_id })
    emit('update:modelValue', false)
  } catch (error) {
    ElMessage.error(errorText(error, '分配失败'))
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.assign-ticket {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-radius: var(--cs-radius-sm);
  background: #f7f9ff;
}

.assign-ticket__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--cs-text);
}
</style>
