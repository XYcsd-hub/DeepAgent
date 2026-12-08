<template>
  <div class="panel card">
    <div class="card__head">
      <div class="card__title">
        记忆管理
        <el-tag size="small" type="info" round>短期 {{ shortTerm.length }} 条</el-tag>
        <el-tag size="small" type="info" round>长期 {{ longTerm.length }} 条</el-tag>
      </div>
      <div class="flex-center">
        <el-button text size="small" :loading="loading" @click="refresh">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <template v-if="data">
        <div class="memory-stats">
          <div class="memory-stat">
            <span class="memory-stat__value">{{ shortTerm.length }}</span>
            <span class="memory-stat__label">短期记忆</span>
          </div>
          <div class="memory-stat">
            <span class="memory-stat__value">{{ longTerm.length }}</span>
            <span class="memory-stat__label">长期记忆</span>
          </div>
          <div class="memory-stat">
            <span class="memory-stat__value">{{ summary ? '已生成' : '未生成' }}</span>
            <span class="memory-stat__label">对话摘要</span>
          </div>
          <div class="memory-stat">
            <span class="memory-stat__value">{{ hasProfile ? '有' : '无' }}</span>
            <span class="memory-stat__label">客户画像</span>
          </div>
        </div>

        <el-tabs v-model="activeTab" class="mt-16">
          <el-tab-pane label="短期记忆" name="short">
            <el-table v-if="shortTerm.length" :data="shortTerm" size="small" border max-height="320">
              <el-table-column prop="role" label="角色" width="100">
                <template #default="{ row }">
                  <el-tag size="small" :type="row.role === 'user' ? 'success' : 'primary'" round>
                    {{ row.role === 'user' ? '客户' : row.role === 'assistant' ? '客服' : row.role || '系统' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="content" label="内容" min-width="260">
                <template #default="{ row }">{{ row.content || '—' }}</template>
              </el-table-column>
              <el-table-column prop="created_at" label="时间" width="160">
                <template #default="{ row }">{{ formatDateTime(row.created_at || row.time) }}</template>
              </el-table-column>
            </el-table>
            <el-empty v-else description="暂无短期记忆（会话窗口为空）" :image-size="70" />
          </el-tab-pane>

          <el-tab-pane label="对话摘要" name="summary">
            <div v-if="summary" class="memory-summary">{{ summary }}</div>
            <el-empty v-else description="暂无对话摘要" :image-size="70" />
          </el-tab-pane>

          <el-tab-pane label="长期记忆" name="long">
            <el-table v-if="longTerm.length" :data="longTerm" size="small" border max-height="320">
              <el-table-column prop="content" label="记忆内容" min-width="260">
                <template #default="{ row }">{{ row.content || row.summary || '—' }}</template>
              </el-table-column>
              <el-table-column prop="scope" label="范围" width="110">
                <template #default="{ row }">{{ row.scope || 'long_term' }}</template>
              </el-table-column>
              <el-table-column prop="importance" label="重要性" width="100">
                <template #default="{ row }">{{ Number(row.importance || 0).toFixed(2) }}</template>
              </el-table-column>
              <el-table-column prop="created_at" label="写入时间" width="160">
                <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
              </el-table-column>
            </el-table>
            <el-empty v-else description="暂无长期记忆" :image-size="70" />
          </el-tab-pane>

          <el-tab-pane label="客户画像" name="profile">
            <pre v-if="hasProfile" class="pre-box mono">{{ prettyJson(profile) }}</pre>
            <el-empty v-else description="暂无客户画像" :image-size="70" />
          </el-tab-pane>
        </el-tabs>
      </template>

      <el-empty v-else :description="error || '暂无记忆数据'" :image-size="80" />
    </div>
  </div>
</template>

<script setup>
/** Harness 记忆面板：短期/长期记忆、对话摘要与客户画像。 */
import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useHarnessStore } from '@/stores/harness'
import { formatDateTime, pickItems, prettyJson } from '@/utils/format'

const store = useHarnessStore()
const { memory: data } = storeToRefs(store)

const loading = computed(() => Boolean(store.loading.memory))
const error = computed(() => store.errors.memory)
const activeTab = ref('short')

/** 兼容多种快照结构 */
const snapshot = computed(() => {
  const value = data.value || {}
  return value.memory || value.snapshot || value
})

const shortTerm = computed(() => {
  const value = snapshot.value.short_term || snapshot.value.shortTerm
  if (Array.isArray(value)) return value
  return pickItems(value)
})

const longTerm = computed(() => {
  const value = snapshot.value.long_term || snapshot.value.longTerm
  if (Array.isArray(value)) return value
  return pickItems(value)
})

const summary = computed(() => snapshot.value.summary || '')

const profile = computed(() => snapshot.value.profile || null)

const hasProfile = computed(() => Boolean(profile.value && Object.keys(profile.value).length))

async function refresh() {
  await store.load('memory')
}

onMounted(refresh)
</script>

<style scoped>
.memory-stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 12px;
}

.memory-stat {
  padding: 12px 16px;
  border-radius: var(--cs-radius-sm);
  background: #f7f9ff;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.memory-stat__value {
  font-size: 20px;
  font-weight: 700;
  color: var(--cs-text);
}

.memory-stat__label {
  font-size: 12px;
  color: var(--cs-text-muted);
}

.memory-summary {
  padding: 14px 16px;
  border-radius: var(--cs-radius-sm);
  background: #fafbff;
  border-left: 3px solid var(--cs-primary);
  font-size: 13px;
  line-height: 1.9;
  color: var(--cs-text-secondary);
  white-space: pre-wrap;
}
</style>
