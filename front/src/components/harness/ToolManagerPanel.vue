<template>
  <div class="panel card">
    <div class="card__head">
      <div class="card__title">
        工具注册表
        <el-tag size="small" type="info" round>{{ tools.length }} 个工具</el-tag>
        <el-tag v-if="highRiskCount" size="small" type="danger" round>
          {{ highRiskCount }} 个高风险
        </el-tag>
      </div>
      <div class="flex-center">
        <el-input
          v-model="keyword"
          size="small"
          clearable
          placeholder="搜索工具名"
          style="width: 170px"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button text size="small" :loading="loading" @click="refresh">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="card__body card__body--flush">
      <el-table v-if="filtered.length" :data="filtered" size="small" border>
        <el-table-column prop="name" label="工具名" min-width="180">
          <template #default="{ row }">
            <span class="mono tool-name">{{ row.name }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="描述" min-width="240">
          <template #default="{ row }">{{ row.description || '—' }}</template>
        </el-table-column>
        <el-table-column prop="permission" label="所需权限" width="150">
          <template #default="{ row }">
            <span class="mono text-muted">{{ row.permission || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="risk_level" label="风险" width="100">
          <template #default="{ row }">
            <StatusTag category="risk" :status="row.risk_level || 'low'" />
          </template>
        </el-table-column>
        <el-table-column prop="requires_approval" label="需审批" width="90" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.requires_approval ? 'warning' : 'info'" round>
              {{ row.requires_approval ? '是' : '否' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="110" align="center" fixed="right">
          <template #default="{ row }">
            <el-button text size="small" type="primary" @click="openExecute(row)">
              <el-icon><VideoPlay /></el-icon>试运行
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="没有匹配的工具" :image-size="72" />
        </template>
      </el-table>

      <el-empty v-else :description="error || '暂无工具注册信息'" :image-size="80" />
    </div>

    <!-- 工具试运行 -->
    <el-dialog v-model="dialogVisible" title="工具试运行" width="560px">
      <div v-if="activeTool" class="tool-execute">
        <div class="flex-between">
          <span class="mono text-strong">{{ activeTool.name }}</span>
          <StatusTag category="risk" :status="activeTool.risk_level || 'low'" />
        </div>
        <p class="text-muted text-small">{{ activeTool.description }}</p>

        <el-alert
          v-if="activeTool.requires_approval"
          type="warning"
          :closable="false"
          show-icon
          title="该工具为高风险操作，执行后会生成人工审批单"
          class="mb-12"
        />

        <div class="detail-item__label mt-12">调用参数（JSON）</div>
        <el-input v-model="argsText" type="textarea" :rows="6" class="mono mt-8" />
      </div>

      <div v-if="execResult !== null">
        <div class="detail-item__label mt-12">执行结果</div>
        <pre class="pre-box mono mt-8">{{ prettyJson(execResult) }}</pre>
      </div>

      <template #footer>
        <el-button @click="dialogVisible = false">关闭</el-button>
        <el-button type="primary" :loading="executing" @click="execute">执行</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** Harness 工具管理面板：工具清单、风险等级与在线试运行。 */
import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { ElMessage } from 'element-plus'
import StatusTag from '@/components/common/StatusTag.vue'
import { useHarnessStore } from '@/stores/harness'
import * as toolApi from '@/api/tool'
import { errorText, pickItems, prettyJson } from '@/utils/format'

const store = useHarnessStore()
const { tools: data } = storeToRefs(store)

const loading = computed(() => Boolean(store.loading.tools))
const error = computed(() => store.errors.tools)

const keyword = ref('')
const dialogVisible = ref(false)
const activeTool = ref(null)
const argsText = ref('{}')
const execResult = ref(null)
const executing = ref(false)

const tools = computed(() => {
  const value = data.value
  if (!value) return []
  const list = pickItems(value)
  if (list.length) return list
  if (Array.isArray(value.tools)) return value.tools
  if (value.tools && typeof value.tools === 'object') return Object.values(value.tools)
  return []
})

const highRiskCount = computed(
  () => tools.value.filter((item) => item.risk_level === 'high').length
)

const filtered = computed(() => {
  const key = keyword.value.trim().toLowerCase()
  if (!key) return tools.value
  return tools.value.filter(
    (item) =>
      String(item.name || '').toLowerCase().includes(key) ||
      String(item.description || '').toLowerCase().includes(key)
  )
})

async function refresh() {
  await store.load('tools')
}

function openExecute(tool) {
  activeTool.value = tool
  argsText.value = '{}'
  execResult.value = null
  dialogVisible.value = true
}

async function execute() {
  if (!activeTool.value?.name) return
  let args
  try {
    args = argsText.value.trim() ? JSON.parse(argsText.value) : {}
  } catch {
    ElMessage.error('参数不是合法 JSON')
    return
  }
  executing.value = true
  execResult.value = null
  try {
    execResult.value = await toolApi.executeTool(activeTool.value.name, { arguments: args })
    ElMessage.success('工具执行完成')
  } catch (err) {
    execResult.value = { success: false, error: errorText(err, '执行失败') }
    ElMessage.error(errorText(err, '执行失败'))
  } finally {
    executing.value = false
  }
}

onMounted(refresh)
</script>

<style scoped>
.tool-name {
  font-weight: 600;
  color: var(--cs-text);
}

.tool-execute .detail-item__label {
  display: block;
}

.tool-execute p {
  margin: 4px 0 0;
}
</style>
