<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">Agent 管理</h2>
        <p class="page__desc">配置客服 Agent 的模型、提示词、工具与技能，并查看运行状态。</p>
      </div>
      <div class="page__actions">
        <el-button :loading="loading" @click="loadAgents">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
        <el-button type="primary" @click="openCreate">
          <el-icon><Plus /></el-icon>新建 Agent
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="agent-grid">
      <div v-for="agent in agents" :key="agent.id" class="agent-card card">
        <div class="agent-card__head">
          <div class="agent-card__avatar">
            <el-icon><Cpu /></el-icon>
          </div>
          <div class="agent-card__title">
            <router-link :to="`/agents/${agent.id}`" class="agent-card__name">
              {{ agent.name }}
            </router-link>
            <span class="text-muted text-small">{{ agent.agent_type || 'supervisor' }}</span>
          </div>
          <el-tag size="small" :type="agent.is_enabled === false ? 'info' : 'success'" round>
            {{ agent.is_enabled === false ? '已停用' : '已启用' }}
          </el-tag>
        </div>

        <p class="agent-card__desc">{{ agent.description || '暂无描述' }}</p>

        <div class="agent-card__meta">
          <span><el-icon><Cpu /></el-icon>{{ agent.model || '默认模型' }}</span>
          <span><el-icon><Tools /></el-icon>{{ (agent.tools || []).length }} 个工具</span>
          <span><el-icon><MagicStick /></el-icon>{{ (agent.skills || []).length }} 个技能</span>
        </div>

        <div class="agent-card__tags">
          <el-tag
            v-for="tool in (agent.tools || []).slice(0, 4)"
            :key="tool"
            size="small"
            type="info"
            effect="plain"
            round
          >
            {{ tool }}
          </el-tag>
          <span v-if="(agent.tools || []).length > 4" class="text-muted text-small">
            +{{ agent.tools.length - 4 }}
          </span>
        </div>

        <div class="agent-card__footer">
          <span class="text-muted text-small">更新于 {{ formatRelativeTime(agent.updated_at) }}</span>
          <div class="flex-center">
            <el-button text size="small" type="primary" @click="router.push(`/agents/${agent.id}`)">
              详情
            </el-button>
            <el-button text size="small" @click="router.push(`/agents/${agent.id}/config`)">
              配置
            </el-button>
            <el-button text size="small" @click="router.push(`/agents/${agent.id}/tasks`)">
              任务
            </el-button>
            <el-button text size="small" type="danger" @click="remove(agent)">删除</el-button>
          </div>
        </div>
      </div>

      <div v-if="!agents.length && !loading" class="card card--pad agent-empty">
        <el-empty description="暂无 Agent 配置，点击右上角新建">
          <el-button type="primary" @click="openCreate">新建 Agent</el-button>
        </el-empty>
      </div>
    </div>

    <el-dialog v-model="dialogVisible" title="新建 Agent" width="560px" :close-on-click-modal="false">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="名称" prop="name">
          <el-input v-model="form.name" maxlength="64" placeholder="例如 supervisor / refund-agent" />
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="form.agent_type" style="width: 100%">
            <el-option label="supervisor（主控）" value="supervisor" />
            <el-option label="order（订单）" value="order" />
            <el-option label="refund（退款）" value="refund" />
            <el-option label="logistics（物流）" value="logistics" />
            <el-option label="complaint（投诉）" value="complaint" />
            <el-option label="knowledge（知识）" value="knowledge" />
          </el-select>
        </el-form-item>
        <el-form-item label="模型">
          <el-select v-model="form.model" filterable allow-create default-first-option style="width: 100%">
            <el-option v-for="model in MODEL_OPTIONS" :key="model" :label="model" :value="model" />
          </el-select>
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="form.description" type="textarea" :rows="2" maxlength="200" show-word-limit />
        </el-form-item>
        <el-form-item label="系统提示词">
          <el-input v-model="form.system_prompt" type="textarea" :rows="4" maxlength="2000" show-word-limit />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** Agent 列表：卡片化展示配置，支持新建与删除。 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAgentStore } from '@/stores/agent'
import { errorText, formatRelativeTime } from '@/utils/format'

const router = useRouter()
const store = useAgentStore()

const MODEL_OPTIONS = ['gpt-4o-mini', 'gpt-4o', 'qwen2.5:7b', 'deepseek-chat', 'llama3.1:8b']

const loading = computed(() => store.loading)
const agents = computed(() => store.agents)

const dialogVisible = ref(false)
const submitting = ref(false)
const formRef = ref(null)
const form = reactive({
  name: '',
  agent_type: 'supervisor',
  model: '',
  description: '',
  system_prompt: ''
})

const rules = {
  name: [{ required: true, message: '请输入 Agent 名称', trigger: 'blur' }]
}

function loadAgents() {
  store.loadAgents().catch(() => {})
}

function openCreate() {
  Object.assign(form, { name: '', agent_type: 'supervisor', model: '', description: '', system_prompt: '' })
  dialogVisible.value = true
}

async function submit() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  submitting.value = true
  try {
    await store.createAgent({ ...form, tools: [], skills: [], is_enabled: true })
    ElMessage.success('Agent 已创建')
    dialogVisible.value = false
  } catch (error) {
    ElMessage.error(errorText(error, '创建失败'))
  } finally {
    submitting.value = false
  }
}

async function remove(agent) {
  try {
    await ElMessageBox.confirm(`确认删除 Agent「${agent.name}」？`, '删除 Agent', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await store.removeAgent(agent.id)
    ElMessage.success('Agent 已删除')
  } catch (error) {
    ElMessage.error(errorText(error, '删除失败'))
  }
}

onMounted(loadAgents)
</script>

<style scoped>
.agent-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(330px, 1fr));
  gap: 16px;
  align-items: start;
}

.agent-card {
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition: transform 0.18s ease, box-shadow 0.18s ease;
}

.agent-card:hover {
  transform: translateY(-2px);
  box-shadow: var(--cs-shadow-hover);
}

.agent-card__head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.agent-card__avatar {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: linear-gradient(135deg, #6d8bff, #4f6ef7);
  color: #ffffff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  flex-shrink: 0;
}

.agent-card__title {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.agent-card__name {
  font-size: 15px;
  font-weight: 600;
  color: var(--cs-text);
}

.agent-card__desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--cs-text-muted);
  min-height: 36px;
}

.agent-card__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 12px;
  color: var(--cs-text-secondary);
}

.agent-card__meta span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.agent-card__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-height: 24px;
  align-items: center;
}

.agent-card__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  border-top: 1px dashed var(--cs-border);
  padding-top: 10px;
  flex-wrap: wrap;
}

.agent-empty {
  grid-column: 1 / -1;
}
</style>
