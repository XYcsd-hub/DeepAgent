<template>
  <div class="retrieval-result card">
    <div class="card__head">
      <div class="card__title">
        检索结果
        <el-tag v-if="results.length" size="small" type="info" round>{{ results.length }} 条命中</el-tag>
        <el-tag v-if="elapsed" size="small" type="success" round>{{ elapsed }}ms</el-tag>
      </div>
      <span v-if="query" class="text-muted text-small">
        查询：<span class="text-strong">{{ query }}</span>
      </span>
    </div>

    <div v-loading="loading" class="card__body">
      <div v-if="results.length" class="hit-list">
        <div v-for="(hit, index) in results" :key="index" class="hit">
          <div class="hit__head">
            <span class="hit__rank">{{ index + 1 }}</span>
            <span class="hit__source">
              {{ hit.source || hit.metadata?.source || hit.metadata?.title || '知识片段' }}
            </span>
            <span class="hit__score">
              <span class="text-muted text-small">相关度</span>
              <el-progress
                :percentage="scorePercent(hit.score)"
                :stroke-width="6"
                :show-text="false"
                class="hit__bar"
              />
              <span class="mono text-small">{{ scoreText(hit.score) }}</span>
            </span>
          </div>
          <p class="hit__content">{{ hit.content || hit.text || '' }}</p>
          <div v-if="metaText(hit)" class="hit__meta">{{ metaText(hit) }}</div>
        </div>
      </div>

      <el-empty
        v-else
        :description="loading ? '正在检索…' : '暂无检索结果，请调整问题或先导入知识文档'"
        :image-size="80"
      />
    </div>
  </div>
</template>

<script setup>
/** 检索结果展示：命中片段、相关度分数与元数据。 */
import { computed } from 'vue'
import { pickItems, prettyJson } from '@/utils/format'

const props = defineProps({
  results: { type: [Array, Object], default: null },
  query: { type: String, default: '' },
  loading: { type: Boolean, default: false },
  elapsed: { type: [Number, String], default: 0 }
})

const results = computed(() => pickItems(props.results))

function scorePercent(score) {
  const value = Number(score)
  if (!Number.isFinite(value)) return 0
  const normalized = value > 1 ? value : value * 100
  return Math.max(0, Math.min(100, Math.round(normalized)))
}

function scoreText(score) {
  const value = Number(score)
  return Number.isFinite(value) ? value.toFixed(3) : '—'
}

function metaText(hit) {
  const meta = hit.metadata || hit.meta
  if (!meta) return ''
  if (typeof meta === 'string') return meta
  const keys = Object.keys(meta)
  if (!keys.length) return ''
  return prettyJson(meta).replace(/\s+/g, ' ').slice(0, 160)
}
</script>

<style scoped>
.hit-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.hit {
  border: 1px solid var(--cs-border);
  border-radius: var(--cs-radius-sm);
  padding: 12px 14px;
  background: #fcfdff;
}

.hit__head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.hit__rank {
  width: 20px;
  height: 20px;
  border-radius: 6px;
  background: var(--cs-primary-soft);
  color: var(--cs-primary);
  font-size: 11px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 600;
}

.hit__source {
  font-size: 13px;
  font-weight: 600;
  color: var(--cs-text);
}

.hit__score {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 6px;
}

.hit__bar {
  width: 90px;
}

.hit__content {
  margin: 8px 0 0;
  font-size: 13px;
  line-height: 1.8;
  color: var(--cs-text-secondary);
  white-space: pre-wrap;
  word-break: break-word;
}

.hit__meta {
  margin-top: 6px;
  font-size: 11px;
  color: var(--cs-text-muted);
  font-family: 'JetBrains Mono', Consolas, monospace;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
