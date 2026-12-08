<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">Agent 详情</h2>
        <p class="page__desc">配置概览、工具与技能绑定、系统提示词与运行状态。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/agents')">
          <el-icon><Back /></el-icon>返回列表
        </el-button>
        <el-button @click="loadAll">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
        <el-button @click="router.push(`/agents/${agentId}/tasks`)">
          <el-icon><List /></el-icon>运行任务
        </el-button>
        <el-button type="primary" @click="router.push(`/agents/${agentId}/config`)">
          <el-icon><Setting /></el-icon>编辑配置
        </el-button>
      </div>
    </div>

    <el-skeleton v-if="loading && !agent" :rows="6" animated class="card card--pad" />

    <template v-else>
      <el-empty v-if="!agent" description="Agent 配置不存在">
        <el-button type="primary" @click="router.push('/agents')">返回 Agent 列表</el-button>
      </el-empty>

      <template v-else>
        <div class="card card--pad agent-header">
          <div class="flex-center">
            <div class="agent-header__avatar"><el-icon :size="24"><Cpu /></el-icon></div>
            <div>
              <div class="agent-header__name">
                {{ agent.name }}
                <StatusTag category="role" :status="agent.agent_type === 'supervisor' ? 'admin' : 'agent'" />
              </div>
              <div class="text-muted text-small">
                {{ agent.description || '暂无描述' }}
              </div>
            </div>
          </div>
          <div class="flex-center">
            <AgentStatus :state="statusState" />
            <el-tag size="small" :type="agent.is_enabled === false ? 'info' : 'success'" round>
              {{ agent.is_enabled === false ? '已停用' : '已启用' }}
            </el-tag>
            <el-button size="small" @click="openRun">
              <el-icon><VideoPlay /></el-icon>运行测试
            </el-button>
          </div>
        </div>

        <div class="agent-detail__grid">
          <div class="card">
            <div class="card__head">
              <span class="card__title">基础配置</span>
            </div>
            <div class="card__body">
              <div class="detail-grid">
                <div class="detail-item">
                  <div class="detail-item__label">Agent ID</div>
                  <div class="detail-item__value mono">#{{ agent.id }}</div>
                </div>
                <div class="detail-item">
                  <div class="detail-item__label">类型</div>
                  <div class="detail-item__value">{{ agent.agent_type || 'supervisor' }}</div>
                </div>
                <div class="detail-item">
                  <div class="detail-item__label">模型</div>
                  <div class="detail-item__value">{{ agent.model || '默认模型' }}</div>
                </div>
                <div class="detail-item">
                  <div class="detail-item__label">创建时间</div>
                  <div class="detail-item__value">{{ formatDateTime(agent.created_at) }}</div>
                </div>
                <div class="detail-item">
                  <div class="detail-item__label">更新时间</div>
                  <div class="detail-item__value">{{ formatDateTime(agent.updated_at) }}</div>
                </div>
                <div class="detail-item">
                  <div class="detail-item__label">运行状态</div>
                  <div class="detail-item__value">{{ statusState || '—' }}</div>
                </div>
              </div>
            </div>
          </div>

          <div class="card">
            <div class="card__head">
              <span class="card__title">工具与技能</span>
              <span class="text-muted text-small">
                {{ toolList.length }} 工具 / {{ skillList.length }} 技能
              </span>
            </div>
            <div class="card__body">
              <div class="detail-item__label">可用工具</div>
              <div class="tag-group">
                <el-tag v-for="tool in toolList" :key="tool" size="small" type="primary" effect="plain" round>
                  {{ tool }}
                </el-tag>
                <span v-if="!toolList.length" class="text-muted text-small">未绑定工具</span>
              </div>

              <div class="detail-item__label mt-16">可用技能</div>
              <div class="tag-group">
                <el-tag v-for="skill in skillList" :key="skill" size="small" type="success" effect="plain" round>
                  {{ skill }}
                </el-tag>
                <span v-if="!skillList.length" class="text-muted text-small">未绑定技能</span>
              </div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card__head">
            <span class="card__title">系统提示词</span>
            <el-button text size="small" @click="copyPrompt">
              <el-icon><CopyDocument /></el-icon>复制
            </el-button>
          </div>
          <div class="card__body">
            <pre class="pre-box mono prompt-box">{{ agent.system_prompt || '（未配置系统提示词，将使用后端默认提示词）' }}</pre>
          </div>
        </div>
      </template>
    </template>

    <!-- 运行测试 -->
    <el-dialog v-model="runVisible" title="Agent 运行测试" width="620px">
      <el-form label-position="top">
        <el-form-item label="测试消息">
          <el-input
            v-model="runMessage"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            placeholder="例如：帮我查一下订单 ORD20261203001 的物流"
          />
        </el-form-item>
      </el-form>
      <div v-if="runResult" class="run-result">
        <div class="detail-item__label">运行结果</div>
        <pre class="pre-box mono">{{ prettyJson(runResult) }}</pre>
      </div>
      <template #footer>
        <el-button @click="runVisible = false">关闭</el-button>
        <el-button type="primary" :loading="running" @click="run">开始运行</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** Agent 详情：配置概览、工具技能、系统提示词与运行测试。 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import AgentStatus from '@/components/agent/AgentStatus.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as agentApi from '@/api/agent'
import { errorText, formatDateTime, prettyJson } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const agentId = computed(() => route.params.id)
const agent = ref(null)
const loading = ref(false)
const statusState = ref('')

const runVisible = ref(false)
const runMessage = ref('帮我查一下订单 ORD20261203001 的物流')
const runResult = ref(null)
const running = ref(false)

const toolList = computed(() => (Array.isArray(agent.value?.tools) ? agent.value.tools : []))
const skillList = computed(() => (Array.isArray(agent.value?.skills) ? agent.value.skills : []))

async function loadAgent() {
  loading.value = true
  try {
    agent.value = await agentApi.getAgent(agentId.value)
  } catch {
    agent.value = null
  } finally {
    loading.value = false
  }
}

async function loadStatus() {
  try {
    const data = await agentApi.getAgentStatus(agentId.value)
    // 后端结构：{agent_id, name, enabled, lifecycle: {...}, runtime: {...}, state: {...}}
    statusState.value =
      data?.lifecycle?.state ||
      data?.state?.state ||
      data?.state ||
      (data?.enabled === false ? 'stopped' : 'ready')
  } catch {
    statusState.value = agent.value?.is_enabled === false ? 'stopped' : 'ready'
  }
}

function loadAll() {
  loadAgent()
  loadStatus()
}

function openRun() {
  runResult.value = null
  runVisible.value = true
}

async function run() {
  if (!runMessage.value.trim()) {
    ElMessage.warning('请输入测试消息')
    return
  }
  running.value = true
  runResult.value = null
  try {
    runResult.value = await agentApi.runAgent(agentId.value, {
      message: runMessage.value.trim(),
      session_id: `agent-test-${Date.now()}`
    })
    ElMessage.success('运行完成')
  } catch (error) {
    runResult.value = { success: false, error: errorText(error, '运行失败') }
    ElMessage.error(errorText(error, '运行失败'))
  } finally {
    running.value = false
  }
}

async function copyPrompt() {
  try {
    await navigator.clipboard.writeText(agent.value?.system_prompt || '')
    ElMessage.success('已复制系统提示词')
  } catch {
    ElMessage.warning('复制失败，请手动选择文本')
  }
}

watch(agentId, loadAll, { immediate: true })
</script>

<style scoped>
.agent-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}

.agent-header__avatar {
  width: 50px;
  height: 50px;
  border-radius: 14px;
  background: linear-gradient(135deg, #6d8bff, #4f6ef7);
  color: #ffffff;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-right: 12px;
  box-shadow: 0 8px 18px rgba(79, 110, 247, 0.28);
}

.agent-header__name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 18px;
  font-weight: 600;
  color: var(--cs-text);
}

.agent-detail__grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.tag-group {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
  min-height: 24px;
}

.prompt-box {
  max-height: 300px;
}

.run-result {
  margin-top: 10px;
}

@media (max-width: 1024px) {
  .agent-detail__grid {
    grid-template-columns: 1fr;
  }
}
</style>
