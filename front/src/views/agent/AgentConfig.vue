<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">Agent 配置</h2>
        <p class="page__desc">
          修改名称、模型、系统提示词与工具/技能绑定，保存后立即生效。
        </p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push(`/agents/${agentId}`)">
          <el-icon><Back /></el-icon>返回详情
        </el-button>
        <el-button @click="load">
          <el-icon><Refresh /></el-icon>重新加载
        </el-button>
      </div>
    </div>

    <el-skeleton v-if="loading && !agent" :rows="8" animated class="card card--pad" />

    <template v-else>
      <el-empty v-if="!agent" description="Agent 配置不存在">
        <el-button type="primary" @click="router.push('/agents')">返回 Agent 列表</el-button>
      </el-empty>

      <AgentConfigForm
        v-else
        :agent="agent"
        @saved="handleSaved"
        @cancel="router.push(`/agents/${agentId}`)"
      />
    </template>
  </div>
</template>

<script setup>
/** Agent 配置页：加载配置并交由 AgentConfigForm 提交 PUT。 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import AgentConfigForm from '@/components/agent/AgentConfigForm.vue'
import * as agentApi from '@/api/agent'
import { formatDateTime } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const agentId = computed(() => route.params.id)
const agent = ref(null)
const loading = ref(false)

async function load() {
  loading.value = true
  try {
    agent.value = await agentApi.getAgent(agentId.value)
  } catch {
    agent.value = null
  } finally {
    loading.value = false
  }
}

function handleSaved(payload) {
  if (agent.value && payload) {
    agent.value = { ...agent.value, ...payload, updated_at: formatDateTime(new Date()) }
  }
  ElMessage.success('配置已更新，正在返回详情')
  router.push(`/agents/${agentId.value}`)
}

watch(agentId, load, { immediate: true })
</script>
