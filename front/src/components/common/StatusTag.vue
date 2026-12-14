<template>
  <el-tag
    :type="info.type"
    :size="size"
    :effect="effect"
    :round="round"
    class="status-tag"
    disable-transitions
  >
    <span v-if="dot" class="status-tag__dot" :class="`status-tag__dot--${info.type}`"></span>
    {{ text || info.label }}
  </el-tag>
</template>

<script setup>
/** 通用状态标签：按状态字典映射颜色与中文文案。 */
import { computed } from 'vue'
import { resolveStatus } from '@/utils/constants'

const props = defineProps({
  /** 状态值 */
  status: { type: [String, Number], default: '' },
  /** 分类：order/ticket/priority/refund/task/approval/logistics/complaint/conversation/severity/member/role/agent/risk */
  category: { type: String, default: 'ticket' },
  size: { type: String, default: 'small' },
  effect: { type: String, default: 'light' },
  round: { type: Boolean, default: true },
  dot: { type: Boolean, default: false },
  /** 覆盖展示文案 */
  text: { type: String, default: '' }
})

const info = computed(() => resolveStatus(props.category, String(props.status ?? '')))
</script>

<style scoped>
.status-tag {
  font-weight: 500;
  letter-spacing: 0.2px;
}

.status-tag__dot {
  display: inline-block;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  margin-right: 4px;
  vertical-align: middle;
  background: currentColor;
}
</style>
