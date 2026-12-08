<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">知识库总览</h2>
        <p class="page__desc">
          RAG 知识库状态：文档数量、向量规模与检索链路（BM25 + 向量 + RRF 融合 + 重排）。
        </p>
      </div>
      <div class="page__actions">
        <el-button :loading="loading" @click="loadAll">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
        <el-button type="primary" @click="router.push('/knowledge/documents')">
          <el-icon><Upload /></el-icon>上传文档
        </el-button>
        <el-button @click="router.push('/knowledge/retrieval')">
          <el-icon><Search /></el-icon>检索测试
        </el-button>
      </div>
    </div>

    <div class="stat-grid">
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">文档数量</span>
          <span class="stat-card__icon"><el-icon><Document /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(stats.document_count ?? stats.documents ?? documents.length) }}</div>
        <div class="stat-card__hint">已入库的知识文件</div>
      </div>
      <div class="stat-card stat-card--success">
        <div class="stat-card__top">
          <span class="stat-card__label">切片数量</span>
          <span class="stat-card__icon"><el-icon><Files /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(stats.chunk_count ?? stats.chunks ?? 0) }}</div>
        <div class="stat-card__hint">文本分块总数</div>
      </div>
      <div class="stat-card stat-card--warning">
        <div class="stat-card__top">
          <span class="stat-card__label">向量集合</span>
          <span class="stat-card__icon"><el-icon><Collection /></el-icon></span>
        </div>
        <div class="stat-card__value knowledge-collection">{{ stats.collection || '未创建' }}</div>
        <div class="stat-card__hint">Milvus 不可用时自动降级内存检索</div>
      </div>
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">检索链路</span>
          <span class="stat-card__icon"><el-icon><Connection /></el-icon></span>
        </div>
        <div class="stat-card__value knowledge-flow">BM25 + 向量</div>
        <div class="stat-card__hint">RRF 融合 → 重排 → 上下文</div>
      </div>
    </div>

    <div class="knowledge-grid">
      <div class="card">
        <div class="card__head">
          <span class="card__title">最近文档</span>
          <router-link to="/knowledge/documents" class="text-small">全部文档 →</router-link>
        </div>
        <div class="card__body card__body--flush">
          <el-table v-if="documents.length" :data="documents.slice(0, 6)" size="small">
            <el-table-column prop="name" label="文档" min-width="220">
              <template #default="{ row }">{{ row.name || row.title || row.filename || '未命名' }}</template>
            </el-table-column>
            <el-table-column prop="chunks" label="切片" width="90" align="center">
              <template #default="{ row }">{{ row.chunks ?? row.chunk_count ?? '—' }}</template>
            </el-table-column>
            <el-table-column prop="created_at" label="上传时间" width="170">
              <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="暂无知识文档" :image-size="76" />
        </div>
      </div>

      <div class="card">
        <div class="card__head">
          <span class="card__title">快速开始</span>
        </div>
        <div class="card__body">
          <div class="steps">
            <div class="step-row" v-for="(item, index) in STEPS" :key="item.title">
              <span class="step-row__index">{{ index + 1 }}</span>
              <div>
                <div class="step-row__title">{{ item.title }}</div>
                <div class="step-row__desc">{{ item.desc }}</div>
              </div>
            </div>
          </div>
          <el-button class="mt-12" type="primary" plain style="width: 100%" @click="router.push('/knowledge/documents')">
            前往文档管理
          </el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 知识库总览：统计、最近文档与快速开始引导。 */
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as knowledgeApi from '@/api/knowledge'
import { formatDateTime, formatNumber, pickItems } from '@/utils/format'

const router = useRouter()

const STEPS = [
  { title: '上传或导入知识', desc: '支持 .md/.txt/.pdf/.docx，也可直接粘贴文本' },
  { title: '等待切分入库', desc: '后端自动切分、生成 embedding 并写入向量库' },
  { title: '检索测试验证', desc: '输入客户问题，检查命中片段与相关度分数' },
  { title: 'Agent 自动使用', desc: '客服 Agent 在对话中通过 knowledge 工具检索' }
]

const loading = ref(false)
const stats = ref({})
const documents = ref([])

async function loadAll() {
  loading.value = true
  try {
    const [statsResult, docsResult] = await Promise.allSettled([
      knowledgeApi.getStats(),
      knowledgeApi.listDocuments()
    ])
    stats.value = statsResult.status === 'fulfilled' ? statsResult.value || {} : {}
    documents.value = docsResult.status === 'fulfilled' ? pickItems(docsResult.value) : []
  } finally {
    loading.value = false
  }
}

onMounted(loadAll)
</script>

<style scoped>
.knowledge-flow {
  font-size: 16px !important;
  color: var(--cs-primary) !important;
}

.knowledge-collection {
  font-size: 16px !important;
  word-break: break-all;
}

.knowledge-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.steps {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.step-row {
  display: flex;
  gap: 10px;
}

.step-row__index {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: var(--cs-primary-soft);
  color: var(--cs-primary);
  font-size: 12px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 2px;
}

.step-row__title {
  font-size: 13px;
  font-weight: 500;
  color: var(--cs-text);
}

.step-row__desc {
  font-size: 12px;
  color: var(--cs-text-muted);
  line-height: 1.6;
}

@media (max-width: 1024px) {
  .knowledge-grid {
    grid-template-columns: 1fr;
  }
}
</style>
