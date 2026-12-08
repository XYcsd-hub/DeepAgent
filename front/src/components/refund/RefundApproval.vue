<template>
  <div class="refund-approval card">
    <div class="card__head">
      <span class="card__title">人工审批</span>
      <StatusTag v-if="refund" category="refund" :status="refund.refund_status" />
    </div>

    <div class="card__body">
      <el-alert
        v-if="!canAudit"
        type="info"
        :closable="false"
        show-icon
        title="当前退款单不处于待审核状态，无法再次审批"
        class="mb-12"
      />

      <div class="approval-summary">
        <div>
          <div class="detail-item__label">退款单号</div>
          <div class="mono">{{ refund?.refund_no || '—' }}</div>
        </div>
        <div>
          <div class="detail-item__label">退款金额</div>
          <div class="approval-summary__amount">{{ formatMoney(refund?.refund_amount) }}</div>
        </div>
        <div>
          <div class="detail-item__label">退款原因</div>
          <div>{{ refund?.refund_reason || '—' }}</div>
        </div>
      </div>

      <el-form label-position="top" class="mt-16">
        <el-form-item label="审核备注">
          <el-input
            v-model="remark"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="请填写审批意见（驳回时建议说明原因）"
            :disabled="!canAudit"
          />
        </el-form-item>
      </el-form>

      <div class="approval-actions">
        <el-button
          type="success"
          :disabled="!canAudit"
          :loading="submitting === 'approve'"
          @click="submit(true)"
        >
          <el-icon><CircleCheck /></el-icon>通过审批
        </el-button>
        <el-button
          type="danger"
          plain
          :disabled="!canAudit"
          :loading="submitting === 'reject'"
          @click="submit(false)"
        >
          <el-icon><CircleClose /></el-icon>驳回申请
        </el-button>
        <span v-if="!canAudit" class="text-muted text-small">
          仅「待审核」状态可操作
        </span>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 退款审批组件：通过 / 驳回（带备注），失败时提示并回滚 loading。 */
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import StatusTag from '@/components/common/StatusTag.vue'
import * as refundApi from '@/api/refund'
import { errorText, formatMoney } from '@/utils/format'

const props = defineProps({
  refund: { type: Object, default: null }
})

const emit = defineEmits(['done'])

const remark = ref('')
const submitting = ref('')

const canAudit = computed(() => String(props.refund?.refund_status || 'pending') === 'pending')

watch(
  () => props.refund?.id,
  () => {
    remark.value = ''
  }
)

async function submit(approved) {
  if (!props.refund?.id) return
  if (!approved && !remark.value.trim()) {
    ElMessage.warning('驳回时请填写审核备注，便于客服跟进')
    return
  }
  try {
    await ElMessageBox.confirm(
      approved ? '确认通过该退款申请？' : '确认驳回该退款申请？',
      approved ? '通过审批' : '驳回申请',
      { type: 'warning', confirmButtonText: '确认', cancelButtonText: '取消' }
    )
  } catch {
    return
  }

  submitting.value = approved ? 'approve' : 'reject'
  try {
    const payload = { remark: remark.value.trim() }
    const data = approved
      ? await refundApi.approveRefund(props.refund.id, payload)
      : await refundApi.rejectRefund(props.refund.id, payload)
    ElMessage.success(approved ? '已通过退款申请' : '已驳回退款申请')
    emit('done', { approved, data })
  } catch (error) {
    ElMessage.error(errorText(error, '审批提交失败'))
  } finally {
    submitting.value = ''
  }
}
</script>

<style scoped>
.approval-summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 14px;
  padding: 14px;
  border-radius: var(--cs-radius-sm);
  background: #f7f9ff;
  font-size: 13px;
}

.approval-summary__amount {
  font-size: 20px;
  font-weight: 700;
  color: #d97706;
}

.approval-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
</style>
