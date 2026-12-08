<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">工具管理</h2>
        <p class="page__desc">
          查看 Harness 注册的业务工具、权限要求与风险等级，并可直接试运行调试。
        </p>
      </div>
      <div class="page__actions">
        <router-link to="/harness" class="text-small">← 返回总览</router-link>
      </div>
    </div>

    <ToolManagerPanel />
  </div>
</template>

<script setup>
/** 工具管理页：包装 ToolManagerPanel。 */
import ToolManagerPanel from '@/components/harness/ToolManagerPanel.vue'
</script>
