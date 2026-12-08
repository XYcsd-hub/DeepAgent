<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">权限策略</h2>
        <p class="page__desc">
          Harness 层面的角色权限快照（<code class="mono">permission_manager.snapshot()</code>）。
        </p>
      </div>
      <div class="page__actions">
        <router-link to="/harness" class="text-small">← 返回总览</router-link>
        <router-link to="/permission/manage" class="text-small">前往权限配置 →</router-link>
      </div>
    </div>

    <PermissionPanel />
  </div>
</template>

<script setup>
/** 权限策略页：包装 PermissionPanel。 */
import PermissionPanel from '@/components/harness/PermissionPanel.vue'
</script>
