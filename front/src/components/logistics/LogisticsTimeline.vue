<template>
  <div class="logistics-timeline card">
    <div class="card__head">
      <span class="card__title">物流轨迹</span>
      <div class="flex-center">
        <StatusTag v-if="status" category="logistics" :status="status" />
        <el-button text size="small" :loading="loading" @click="$emit('refresh')">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <el-timeline v-if="events.length">
        <el-timeline-item
          v-for="(event, index) in events"
          :key="event.id || index"
          :timestamp="formatDateTime(event.time || event.created_at || event.timestamp)"
          :type="index === 0 ? 'primary' : 'info'"
          :hollow="index !== 0"
          placement="top"
        >
          <div class="trace-row">
            <span class="trace-row__title">{{ event.description || event.status_text || event.status || '物流更新' }}</span>
            <el-tag v-if="event.location" size="small" type="info" round>
              <el-icon><Location /></el-icon>{{ event.location }}
            </el-tag>
          </div>
          <p v-if="event.operator || event.carrier" class="trace-row__meta">
            {{ event.operator || event.carrier }}
          </p>
        </el-timeline-item>
      </el-timeline>

      <el-empty v-else description="暂无物流轨迹，承运商可能尚未揽收" :image-size="76" />
    </div>
  </div>
</template>

<script setup>
/** 物流轨迹时间线。 */
import { computed } from 'vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { formatDateTime, pickItems } from '@/utils/format'

const props = defineProps({
  events: { type: Array, default: () => [] },
  status: { type: String, default: '' },
  loading: { type: Boolean, default: false }
})

defineEmits(['refresh'])

const events = computed(() => pickItems(props.events))
</script>

<style scoped>
.trace-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.trace-row__title {
  font-size: 14px;
  color: var(--cs-text);
  font-weight: 500;
}

.trace-row__meta {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--cs-text-muted);
}
</style>
