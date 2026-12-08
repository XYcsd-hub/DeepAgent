<template>
  <div class="order-timeline card">
    <div class="card__head">
      <span class="card__title">订单状态时间线</span>
      <el-button text size="small" :loading="loading" @click="$emit('refresh')">
        <el-icon><Refresh /></el-icon>刷新
      </el-button>
    </div>

    <div v-loading="loading" class="card__body">
      <el-timeline v-if="timeline.length">
        <el-timeline-item
          v-for="(item, index) in timeline"
          :key="item.id || index"
          :timestamp="formatDateTime(item.created_at || item.time || item.timestamp)"
          :type="nodeType(item, index)"
          :hollow="item.completed === false"
          placement="top"
        >
          <div class="timeline-row">
            <StatusTag
              v-if="item.status"
              category="order"
              :status="item.status"
            />
            <span class="timeline-row__title">{{ item.label || item.title || item.description || '状态更新' }}</span>
            <el-tag v-if="item.completed === false" size="small" type="info" round>未完成</el-tag>
          </div>
          <p v-if="item.description && item.label" class="timeline-row__desc">
            {{ item.description }}
          </p>
        </el-timeline-item>
      </el-timeline>

      <el-empty v-else description="暂无状态记录" :image-size="76" />
    </div>
  </div>
</template>

<script setup>
/** 订单状态时间线：渲染状态流转记录。 */
import { computed } from 'vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { formatDateTime, pickItems } from '@/utils/format'

const props = defineProps({
  items: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false }
})

defineEmits(['refresh'])

const timeline = computed(() => pickItems(props.items))

/** 节点颜色：已完成节点按状态着色，未完成节点置灰 */
function nodeType(item, index) {
  if (item.completed === false) return 'info'
  const status = String(item.status || '')
  if (['completed', 'delivered', 'paid', 'shipped'].includes(status)) return 'success'
  if (['cancelled', 'refunded'].includes(status)) return 'danger'
  return index === 0 ? 'primary' : 'primary'
}
</script>

<style scoped>
.timeline-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.timeline-row__title {
  font-size: 14px;
  color: var(--cs-text);
  font-weight: 500;
}

.timeline-row__desc {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--cs-text-muted);
  line-height: 1.6;
}
</style>
