<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">检索测试</h2>
        <p class="page__desc">
          输入客户问题验证 RAG 检索效果：BM25 + 向量召回 → RRF 融合 → 重排后的命中片段与分数。
        </p>
      </div>
      <div class="page__actions">
        <router-link to="/knowledge/documents" class="text-small">文档管理 →</router-link>
      </div>
    </div>

    <div class="card">
      <div class="card__body">
        <el-form label-position="top">
          <el-form-item label="检索问题">
            <el-input
              v-model="query"
              type="textarea"
              :rows="3"
              maxlength="500"
              show-word-limit
              placeholder="例如：七天无理由退货的条件是什么？"
              @keydown.ctrl.enter="search"
            />
          </el-form-item>
          <div class="search-row">
            <el-form-item label="召回数量 top_k" class="search-row__item">
              <el-input-number v-model="topK" :min="1" :max="20" :controls="false" style="width: 120px" />
            </el-form-item>
            <el-form-item label="文档过滤（可选）" class="search-row__item">
              <el-input v-model="filterSource" placeholder="按来源/标题过滤" style="width: 220px" />
            </el-form-item>
            <el-button type="primary" :loading="loading" @click="search">
              <el-icon><Search /></el-icon>开始检索
            </el-button>
          </div>
        </el-form>

        <div class="example-row">
          <span class="text-muted text-small">示例问题：</span>
          <el-tag
            v-for="item in EXAMPLES"
            :key="item"
            size="small"
            type="info"
            effect="plain"
            round
            class="example-tag"
            @click="useExample(item)"
          >
            {{ item }}
          </el-tag>
        </div>
      </div>
    </div>

    <el-alert
      v-if="degraded"
      type="warning"
      show-icon
      :closable="false"
      class="degraded-alert"
      title="知识检索服务降级"
      :description="degradedError || 'RAG 服务不可用，当前无法返回知识片段'"
    />

    <RetrievalResult
      :results="results"
      :query="lastQuery"
      :loading="loading"
      :elapsed="elapsed"
    />

    <div class="card">
      <div class="card__head">
        <span class="card__title">检索参数说明</span>
      </div>
      <div class="card__body">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="接口">POST /api/v1/knowledge/search</el-descriptions-item>
          <el-descriptions-item label="召回">BM25 + 向量（Milvus 不可用时内存降级）</el-descriptions-item>
          <el-descriptions-item label="融合">RRF（reciprocal rank fusion）</el-descriptions-item>
          <el-descriptions-item label="重排">reranker（无模型时按融合分数）</el-descriptions-item>
        </el-descriptions>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 知识检索测试：输入问题、设置 top_k、展示命中片段与分数。 */
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import RetrievalResult from '@/components/knowledge/RetrievalResult.vue'
import * as knowledgeApi from '@/api/knowledge'
import { errorText, pickItems } from '@/utils/format'

const EXAMPLES = [
  '七天无理由退货的条件是什么？',
  '退款多久到账？',
  '物流超过 7 天未更新怎么办？',
  '会员等级有哪些权益？'
]

const query = ref('')
const lastQuery = ref('')
const topK = ref(5)
const filterSource = ref('')
const loading = ref(false)
const results = ref([])
const elapsed = ref(0)
const degraded = ref(false)
const degradedError = ref('')

function useExample(item) {
  query.value = item
  search()
}

async function search() {
  if (!query.value.trim()) {
    ElMessage.warning('请输入检索问题')
    return
  }
  loading.value = true
  lastQuery.value = query.value.trim()
  const startedAt = performance.now()
  try {
    const data = await knowledgeApi.searchKnowledge({
      query: lastQuery.value,
      top_k: topK.value,
      filters: filterSource.value.trim() ? { source: filterSource.value.trim() } : undefined
    })
    results.value = pickItems(data)
    degraded.value = Boolean(data?.degraded)
    degradedError.value = data?.error || ''
    elapsed.value = Math.round(performance.now() - startedAt)
    if (!results.value.length && !degraded.value) {
      ElMessage.info('未命中任何知识片段，可尝试更换问法或先导入文档')
    }
  } catch (error) {
    results.value = []
    degraded.value = false
    degradedError.value = ''
    elapsed.value = Math.round(performance.now() - startedAt)
    ElMessage.error(errorText(error, '检索失败，请确认知识库服务可用'))
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.search-row {
  display: flex;
  align-items: flex-end;
  gap: 16px;
  flex-wrap: wrap;
}

.search-row__item {
  margin-bottom: 0 !important;
}

.example-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 12px;
}

.example-tag {
  cursor: pointer;
}

.example-tag:hover {
  color: var(--cs-primary);
  border-color: var(--cs-primary);
}

.degraded-alert {
  margin-bottom: 16px;
}
</style>
