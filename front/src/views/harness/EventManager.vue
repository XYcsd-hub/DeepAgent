<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">事件管理</h2>
        <p class="page__desc">
          Agent 运行事件流（task / tool / approval / agent / system），支持按类型过滤与 payload 展开。
        </p>
      </div>
      <div class="page__actions">
        <router-link to="/harness" class="text-small">← 返回总览</router-link>
        <router-link to="/monitor/events" class="text-small">事件追踪 →</router-link>
      </div>
    </div>

    <EventPanel />
  </div>
</template>

<script setup>
/** 事件管理页：包装 EventPanel。 */
import EventPanel from '@/components/harness/EventPanel.vue'
</script>
