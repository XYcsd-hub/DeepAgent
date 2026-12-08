<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">状态管理</h2>
        <p class="page__desc">
          Agent 运行状态快照与检查点，用于失败恢复与执行现场还原。
        </p>
      </div>
      <div class="page__actions">
        <router-link to="/harness" class="text-small">← 返回总览</router-link>
      </div>
    </div>

    <StatePanel />
  </div>
</template>

<script setup>
/** 状态管理页：包装 StatePanel。 */
import StatePanel from '@/components/harness/StatePanel.vue'
</script>
