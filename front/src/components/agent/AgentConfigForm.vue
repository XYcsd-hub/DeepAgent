<template>
  <div class="agent-config-form card">
    <div class="card__head">
      <span class="card__title">Agent 配置</span>
      <div class="flex-center">
        <el-tag v-if="agent?.agent_type" size="small" type="info" round>
          类型：{{ agent.agent_type }}
        </el-tag>
        <el-switch
          v-model="form.is_enabled"
          active-text="启用"
          inactive-text="停用"
          inline-prompt
        />
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <el-form :model="form" label-width="110px" label-position="right">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" maxlength="64" placeholder="Agent 名称，全局唯一" />
        </el-form-item>

        <el-form-item label="模型">
          <el-select
            v-model="form.model"
            filterable
            allow-create
            default-first-option
            placeholder="选择或输入模型名称"
            style="width: 100%"
          >
            <el-option v-for="model in MODEL_OPTIONS" :key="model" :label="model" :value="model" />
          </el-select>
          <div class="text-muted text-small mt-8">
            留空则使用后端 `settings.llm_model` 默认配置
          </div>
        </el-form-item>

        <el-form-item label="描述">
          <el-input v-model="form.description" type="textarea" :rows="2" maxlength="200" show-word-limit />
        </el-form-item>

        <el-form-item label="系统提示词">
          <el-input
            v-model="form.system_prompt"
            type="textarea"
            :rows="7"
            maxlength="4000"
            show-word-limit
            placeholder="例如：你是专业的中文电商客服，负责查询订单、退款与物流，需要先共情再给方案。"
          />
        </el-form-item>

        <el-form-item label="工具">
          <el-select
            v-model="form.tools"
            multiple
            filterable
            collapse-tags
            collapse-tags-tooltip
            placeholder="选择该 Agent 可调用的工具"
            style="width: 100%"
            :loading="toolLoading"
          >
            <el-option
              v-for="tool in toolOptions"
              :key="tool.name"
              :label="tool.name"
              :value="tool.name"
            >
              <div class="option-row">
                <span>{{ tool.name }}</span>
                <el-tag
                  v-if="tool.risk_level"
                  size="small"
                  :type="tool.risk_level === 'high' ? 'danger' : tool.risk_level === 'medium' ? 'warning' : 'success'"
                  round
                >
                  {{ tool.risk_level }}
                </el-tag>
              </div>
            </el-option>
          </el-select>
          <div class="text-muted text-small mt-8">
            已选 {{ form.tools.length }} 个工具（共 {{ toolOptions.length }} 个可用）
          </div>
        </el-form-item>

        <el-form-item label="技能">
          <el-select
            v-model="form.skills"
            multiple
            filterable
            collapse-tags
            collapse-tags-tooltip
            placeholder="选择该 Agent 可用的技能"
            style="width: 100%"
            :loading="skillLoading"
          >
            <el-option v-for="skill in skillOptions" :key="skill.name" :label="skill.name" :value="skill.name" />
          </el-select>
          <div class="text-muted text-small mt-8">
            已选 {{ form.skills.length }} 个技能（共 {{ skillOptions.length }} 个可用）
          </div>
        </el-form-item>

        <el-form-item>
          <el-button type="primary" :loading="saving" @click="submit">
            <el-icon><Select /></el-icon>保存配置
          </el-button>
          <el-button @click="reset">重置</el-button>
          <el-button text @click="$emit('cancel')">返回详情</el-button>
        </el-form-item>
      </el-form>
    </div>
  </div>
</template>

<script setup>
/** Agent 配置表单：名称 / 模型 / 系统提示词 / 工具多选 / 技能多选，提交 PUT /agents/{id}。 */
import { reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import * as agentApi from '@/api/agent'
import * as toolApi from '@/api/tool'
import * as skillApi from '@/api/skill'
import { errorText, pickItems } from '@/utils/format'

const props = defineProps({
  agent: { type: Object, default: null }
})

const emit = defineEmits(['saved', 'cancel'])

const MODEL_OPTIONS = ['gpt-4o-mini', 'gpt-4o', 'qwen2.5:7b', 'deepseek-chat', 'llama3.1:8b']

const form = reactive({
  name: '',
  model: '',
  description: '',
  system_prompt: '',
  tools: [],
  skills: [],
  is_enabled: true
})

const toolOptions = ref([])
const skillOptions = ref([])
const toolLoading = ref(false)
const skillLoading = ref(false)
const loading = ref(false)
const saving = ref(false)

function fillForm(agent) {
  form.name = agent?.name || ''
  form.model = agent?.model || ''
  form.description = agent?.description || ''
  form.system_prompt = agent?.system_prompt || ''
  form.tools = Array.isArray(agent?.tools) ? [...agent.tools] : []
  form.skills = Array.isArray(agent?.skills) ? [...agent.skills] : []
  form.is_enabled = agent?.is_enabled !== false
}

watch(() => props.agent, (agent) => fillForm(agent), { immediate: true, deep: false })

async function loadOptions() {
  toolLoading.value = true
  try {
    toolOptions.value = pickItems(await toolApi.listTools())
  } catch {
    toolOptions.value = []
  } finally {
    toolLoading.value = false
  }

  skillLoading.value = true
  try {
    skillOptions.value = pickItems(await skillApi.listSkills())
  } catch {
    skillOptions.value = []
  } finally {
    skillLoading.value = false
  }
}

loadOptions()

function reset() {
  fillForm(props.agent)
  ElMessage.info('已恢复为保存前的内容')
}

async function submit() {
  if (!form.name.trim()) {
    ElMessage.warning('请填写 Agent 名称')
    return
  }
  if (!props.agent?.id) {
    ElMessage.warning('缺少 Agent ID')
    return
  }
  saving.value = true
  try {
    const payload = {
      name: form.name.trim(),
      model: form.model || null,
      description: form.description || null,
      system_prompt: form.system_prompt || null,
      tools: form.tools,
      skills: form.skills,
      is_enabled: form.is_enabled
    }
    const data = await agentApi.updateAgent(props.agent.id, payload)
    ElMessage.success('Agent 配置已保存')
    emit('saved', data || payload)
  } catch (error) {
    ElMessage.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.option-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
</style>
