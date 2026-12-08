<template>
  <div class="approval-card" :class="`approval-card--${riskKey}`">
    <div class="approval-card__head">
      <div class="flex-center">
        <el-icon class="approval-card__icon"><Stamp /></el-icon>
        <span class="approval-card__title">需要人工审批</span>
        <el-tag size="small" :type="riskType" round>{{ riskLabel }}</el-tag>
      </div>
      <StatusTag v-if="approval?.status" category="approval" :status="approval.status" />
    </div>

    <div class="approval-card__body">
      <div class="approval-card__row">
        <span class="detail-item__label">审批单号</span>
        <span class="mono">{{ approval?.approval_no || '—' }}</span>
      </div>
      <div class="approval-card__row">
        <span class="detail-item__label">工具</span>
        <span class="mono">{{ approval?.tool_name || '—' }}</span>
      </div>
      <div class="approval-card__row">
        <span class="detail-item__label">发起人</span>
        <span>{{ approval?.requested_by || approval?.agent_name || 'Agent' }}</span>
      </div>
      <div v-if="approval?.reason" class="approval-card__row approval-card__row--column">
        <span class="detail-item__label">审批原因</span>
        <span>{{ approval.reason }}</span>
      </div>
      <div v-if="hasArguments" class="approval-card__row approval-card__row--column">
        <span class="detail-item__label">调用参数</span>
        <pre class="pre-box mono">{{ prettyJson(approval.arguments) }}</pre>
      </div>
    </div>

    <div v-if="approval?.status === 'pending'" class="approval-card__actions">
      <el-button
        type="success"
        size="small"
        :loading="loading === 'approve'"
        @click="$emit('approve', approval)"
      >
        <el-icon><CircleCheck /></el-icon>同意
      </el-button>
      <el-button
        type="danger"
        size="small"
        plain
        :loading="loading === 'reject'"
        @click="$emit('reject', approval)"
      >
        <el-icon><CircleClose /></el-icon>拒绝
      </el-button>
      <el-button
        text
        size="small"
        @click="$emit('detail', approval)"
      >
        查看详情
      </el-button>
    </div>
  </div>
</template>

<script setup>
/** 人工审批卡片：高风险工具调用/退款等需要人工确认的场景。 */
import { computed } from 'vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { prettyJson } from '@/utils/format'
import { resolveStatus } from '@/utils/constants'

const props = defineProps({
  approval: { type: Object, default: () => ({}) },
  /** '' | 'approve' | 'reject' */
  loading: { type: String, default: '' }
})

defineEmits(['approve', 'reject', 'detail'])

const riskKey = computed(() => props.approval?.risk_level || 'medium')

const riskType = computed(() => {
  if (riskKey.value === 'high') return 'danger'
  if (riskKey.value === 'low') return 'success'
  return 'warning'
})

const riskLabel = computed(() => resolveStatus('risk', riskKey.value).label)

const hasArguments = computed(() => {
  const args = props.approval?.arguments
  if (!args) return false
  return typeof args === 'object' ? Object.keys(args).length > 0 : Boolean(String(args))
})
</script>

<style scoped>
.approval-card {
  border: 1px solid #f3e2c8;
  border-radius: var(--cs-radius);
  background: #fffdf7;
  overflow: hidden;
}

.approval-card--high {
  border-color: #f6d7d4;
  background: #fffafa;
}

.approval-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 14px;
  border-bottom: 1px solid rgba(0, 0, 0, 0.04);
}

.approval-card__icon {
  color: var(--cs-warning);
}

.approval-card__title {
  font-size: 13px;
  font-weight: 600;
  color: var(--cs-text);
}

.approval-card__body {
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 12.5px;
}

.approval-card__row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.approval-card__row--column {
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}

.approval-card__row--column .pre-box {
  width: 100%;
}

.approval-card__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 10px 14px;
  border-top: 1px solid rgba(0, 0, 0, 0.04);
}
</style>
