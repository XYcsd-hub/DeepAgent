<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">生命周期管理</h2>
        <p class="page__desc">追踪 Agent 从 created 到 destroyed 的状态流转与历史。</p>
      </div>
      <div class="page__actions">
        <router-link to="/harness" class="text-small">← 返回总览</router-link>
      </div>
    </div>

    <LifecyclePanel />

    <div class="card">
      <div class="card__head">
        <span class="card__title">状态说明</span>
      </div>
      <div class="card__body">
        <div class="state-flow">
          <StatusTag
            v-for="state in STATES"
            :key="state"
            category="agent"
            :status="state"
          />
        </div>
        <p class="tip-text">
          生命周期由 <code class="mono">lifecycle_manager</code> 维护，
          状态变更会同步发布 <code class="mono">system.event</code> 事件，可在事件管理中查看。
        </p>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 生命周期页：包装 LifecyclePanel 并展示状态枚举。 */
import LifecyclePanel from '@/components/harness/LifecyclePanel.vue'
import StatusTag from '@/components/common/StatusTag.vue'

const STATES = ['created', 'initializing', 'ready', 'running', 'paused', 'stopped', 'failed', 'destroyed']
</script>

<style scoped>
.state-flow {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.tip-text {
  margin: 12px 0 0;
  font-size: 12.5px;
  line-height: 1.8;
  color: var(--cs-text-muted);
}
</style>
