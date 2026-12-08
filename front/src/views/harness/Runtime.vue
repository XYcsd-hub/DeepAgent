<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">Runtime 管理</h2>
        <p class="page__desc">查看任务调度器状态、并发上限与正在执行的任务。</p>
      </div>
      <div class="page__actions">
        <router-link to="/harness" class="text-small">← 返回总览</router-link>
      </div>
    </div>

    <RuntimePanel />

    <div class="card">
      <div class="card__head">
        <span class="card__title">说明</span>
      </div>
      <div class="card__body">
        <el-alert type="info" :closable="false" show-icon title="Runtime 数据来源">
          <p class="tip-text">
            该面板读取 <code class="mono">GET /api/v1/harness/runtime</code>，
            对应后端 <code class="mono">task_scheduler.snapshot()</code> /
            <code class="mono">agent_runtime.status()</code>。
            若返回 404 或后端未启动，面板会展示空态而不影响其他页面。
          </p>
        </el-alert>
      </div>
    </div>
  </div>
</template>

<script setup>
/** Runtime 页：包装 RuntimePanel 并补充接口说明。 */
import RuntimePanel from '@/components/harness/RuntimePanel.vue'
</script>

<style scoped>
.tip-text {
  margin: 4px 0 0;
  font-size: 12.5px;
  line-height: 1.8;
}
</style>
