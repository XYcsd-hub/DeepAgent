<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">技能管理</h2>
        <p class="page__desc">
          从 <code class="mono">app/skills/builtin/*/SKILL.md</code> 加载的技能说明，可热重载。
        </p>
      </div>
      <div class="page__actions">
        <router-link to="/harness" class="text-small">← 返回总览</router-link>
      </div>
    </div>

    <SkillPanel />
  </div>
</template>

<script setup>
/** 技能管理页：包装 SkillPanel。 */
import SkillPanel from '@/components/harness/SkillPanel.vue'
</script>
