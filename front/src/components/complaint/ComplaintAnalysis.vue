<template>
  <div class="complaint-analysis card">
    <div class="card__head">
      <span class="card__title">智能分析结果</span>
      <el-button
        text
        size="small"
        :loading="loading"
        @click="$emit('analyze')"
      >
        <el-icon><MagicStick /></el-icon>{{ hasData ? '重新分析' : '开始分析' }}
      </el-button>
    </div>

    <div v-loading="loading" class="card__body">
      <template v-if="hasData">
        <div class="analysis-tags">
          <el-tag v-if="sentiment" :type="sentimentType" effect="light" round>
            情绪：{{ sentimentText }}
          </el-tag>
          <el-tag v-if="severity" type="warning" effect="light" round>
            严重度：{{ severityText }}
          </el-tag>
          <el-tag v-if="confidence !== null" type="info" effect="plain" round>
            置信度：{{ formatPercent(confidence) }}
          </el-tag>
          <el-tag v-for="tag in keywords" :key="tag" type="primary" effect="plain" round>
            {{ tag }}
          </el-tag>
        </div>

        <div v-if="rootCause" class="analysis-block">
          <div class="detail-item__label">根因研判</div>
          <p class="analysis-text">{{ rootCause }}</p>
        </div>

        <div v-if="suggestions.length" class="analysis-block">
          <div class="detail-item__label">建议处理方案</div>
          <ol class="suggestion-list">
            <li v-for="(item, index) in suggestions" :key="index">{{ item }}</li>
          </ol>
        </div>

        <div v-if="summary" class="analysis-block">
          <div class="detail-item__label">分析摘要</div>
          <p class="analysis-text">{{ summary }}</p>
        </div>
      </template>

      <el-empty
        v-else
        :description="loading ? '正在分析…' : '暂无分析结果，点击右上角开始分析'"
        :image-size="76"
      />
    </div>
  </div>
</template>

<script setup>
/** 投诉智能分析结果：情绪、严重度、关键词与建议方案。 */
import { computed } from 'vue'
import { formatPercent, pickItems } from '@/utils/format'
import { resolveStatus } from '@/utils/constants'

const props = defineProps({
  analysis: { type: [Object, Array], default: null },
  sentiment: { type: String, default: '' },
  severity: { type: String, default: '' },
  loading: { type: Boolean, default: false }
})

defineEmits(['analyze'])

const SENTIMENT = { positive: '正面', neutral: '中性', negative: '负面', angry: '愤怒' }

const data = computed(() => {
  const value = props.analysis
  if (!value) return {}
  if (Array.isArray(value)) return { suggestions: value }
  return value
})

const hasData = computed(() =>
  Boolean(
    props.sentiment ||
      props.severity ||
      Object.keys(data.value || {}).length
  )
)

const sentiment = computed(() => props.sentiment || data.value.sentiment || '')
const severity = computed(() => props.severity || data.value.severity || '')
const sentimentText = computed(() => SENTIMENT[sentiment.value] || sentiment.value || '—')
const severityText = computed(() => resolveStatus('severity', severity.value).label)

const sentimentType = computed(() => {
  if (sentiment.value === 'positive') return 'success'
  if (['negative', 'angry'].includes(sentiment.value)) return 'danger'
  return 'info'
})

const confidence = computed(() => {
  const value = data.value.confidence ?? data.value.score
  return value === undefined || value === null ? null : Number(value)
})

const keywords = computed(() => pickItems(data.value.keywords || data.value.tags || []))

const rootCause = computed(() => data.value.root_cause || data.value.rootCause || '')

const summary = computed(() => data.value.summary || data.value.analysis || '')

const suggestions = computed(() => {
  const raw = data.value.suggestions || data.value.recommendations || data.value.solutions || []
  if (Array.isArray(raw)) {
    return raw.map((item) => (typeof item === 'string' ? item : item.content || item.title || JSON.stringify(item)))
  }
  return raw ? [String(raw)] : []
})
</script>

<style scoped>
.analysis-tags {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.analysis-block {
  margin-top: 14px;
}

.analysis-text {
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.8;
  color: var(--cs-text-secondary);
  white-space: pre-wrap;
}

.suggestion-list {
  margin: 8px 0 0;
  padding-left: 20px;
  font-size: 13px;
  line-height: 1.9;
  color: var(--cs-text-secondary);
}
</style>
