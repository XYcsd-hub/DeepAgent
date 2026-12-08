<template>
  <div v-if="abnormal" class="logistics-alert">
    <el-alert type="error" :closable="false" show-icon>
      <template #title>
        <span class="logistics-alert__title">物流异常提醒</span>
      </template>
      <div class="logistics-alert__body">
        <p>
          运单 <span class="mono">{{ logistics?.logistics_no || '—' }}</span>
          当前状态「{{ statusText }}」，建议尽快联系承运商核实。
        </p>
        <div class="logistics-alert__meta">
          <span>承运商：{{ logistics?.carrier || '—' }}</span>
          <span>当前位置：{{ logistics?.current_location || '—' }}</span>
          <span>预计送达：{{ formatDateTime(logistics?.estimated_delivery_at) }}</span>
          <span>是否异常：{{ logistics?.is_abnormal ? '是' : '否' }}</span>
        </div>
        <div class="logistics-alert__actions">
          <el-button size="small" type="danger" plain @click="$emit('report', logistics)">
            <el-icon><Warning /></el-icon>上报异常
          </el-button>
          <el-button v-if="logistics?.carrier_phone" size="small" @click="$emit('call', logistics)">
            <el-icon><Phone /></el-icon>联系承运商 {{ logistics.carrier_phone }}
          </el-button>
        </div>
      </div>
    </el-alert>
  </div>

  <div v-else-if="logistics" class="logistics-normal">
    <el-alert type="success" :closable="false" show-icon>
      <template #title>
        物流状态正常 · {{ statusText }}
        <span class="text-muted text-small">（{{ logistics.current_location || '位置待更新' }}）</span>
      </template>
    </el-alert>
  </div>
</template>

<script setup>
/** 物流异常提示：异常时高亮并可上报，正常时展示绿色状态条。 */
import { computed } from 'vue'
import { formatDateTime } from '@/utils/format'
import { resolveStatus } from '@/utils/constants'

const props = defineProps({
  logistics: { type: Object, default: null }
})

defineEmits(['report', 'call'])

const abnormal = computed(() => {
  const item = props.logistics
  if (!item) return false
  return Boolean(item.is_abnormal) || ['exception', 'returned'].includes(String(item.shipping_status))
})

const statusText = computed(() =>
  resolveStatus('logistics', props.logistics?.shipping_status || 'pending').label
)
</script>

<style scoped>
.logistics-alert__title {
  font-weight: 600;
}

.logistics-alert__body p {
  margin: 4px 0 8px;
  font-size: 13px;
  line-height: 1.7;
}

.logistics-alert__meta {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--cs-text-secondary);
  margin-bottom: 10px;
}

.logistics-alert__actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
