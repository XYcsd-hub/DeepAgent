<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">记忆管理</h2>
        <p class="page__desc">
          短期会话记忆、对话摘要、长期记忆与客户画像；Redis/Milvus 不可用时后端自动降级。
        </p>
      </div>
      <div class="page__actions">
        <router-link to="/harness" class="text-small">← 返回总览</router-link>
      </div>
    </div>

    <MemoryPanel />
  </div>
</template>

<script setup>
/** 记忆管理页：包装 MemoryPanel。 */
import MemoryPanel from '@/components/harness/MemoryPanel.vue'
</script>
