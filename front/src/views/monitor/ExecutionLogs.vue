<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">执行日志</h2>
        <p class="page__desc">
          Agent 与 Harness 的运行日志（来自 <code class="mono">/monitor/logs</code>），支持级别过滤。
        </p>
      </div>
      <div class="page__actions">
        <el-switch v-model="autoRefresh" active-text="自动刷新" inline-prompt />
        <el-button :loading="loading" @click="loadLogs">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div class="card">
      <div class="card__body log-toolbar">
        <el-radio-group v-model="level" @change="loadLogs">
          <el-radio-button value="">全部</el-radio-button>
          <el-radio-button value="DEBUG">DEBUG</el-radio-button>
          <el-radio-button value="INFO">INFO</el-radio-button>
          <el-radio-button value="WARNING">WARNING</el-radio-button>
          <el-radio-button value="ERROR">ERROR</el-radio-button>
        </el-radio-group>

        <div class="flex-center">
          <span class="text-muted text-small">条数</span>
          <el-select v-model="limit" style="width: 100px" @change="loadLogs">
            <el-option :value="100" label="100" />
            <el-option :value="200" label="200" />
            <el-option :value="500" label="500" />
          </el-select>
          <el-checkbox v-model="wrap" label="自动换行" />
        </div>
      </div>
    </div>

    <div class="card log-card">
      <div class="card__head">
        <span class="card__title">日志输出</span>
        <span class="text-muted text-small">共 {{ logs.length }} 行 · 最近刷新 {{ lastRefreshText }}</span>
      </div>
      <div v-loading="loading" class="log-body">
        <div v-if="logs.length" class="log-list mono" :class="{ 'log-list--wrap': wrap }">
          <div v-for="(log, index) in logs" :key="index" class="log-line">
            <span class="log-line__time">{{ logTime(log) }}</span>
            <el-tag size="small" :type="levelType(log)" effect="dark" class="log-line__level">
              {{ levelText(log) }}
            </el-tag>
            <span class="log-line__logger">{{ log.logger || log.name || 'app' }}</span>
            <span class="log-line__message">{{ logMessage(log) }}</span>
          </div>
          <div ref="endRef" class="log-end">— 日志结束 —</div>
        </div>

        <el-empty
          v-else
          :description="error || '暂无日志数据（后端未启动或日志接口未实现）'"
          :image-size="86"
        >
          <el-button type="primary" @click="loadLogs">重新加载</el-button>
        </el-empty>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 执行日志：级别过滤、自动刷新、等宽字体展示。 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as monitorApi from '@/api/monitor'
import { formatTime, pickItems, prettyJson } from '@/utils/format'

const level = ref('')
const limit = ref(200)
const wrap = ref(true)
const logs = ref([])
const loading = ref(false)
const error = ref('')
const autoRefresh = ref(false)
const lastRefresh = ref('')
const endRef = ref(null)

let timer = null

const lastRefreshText = computed(() =>
  lastRefresh.value ? formatTime(lastRefresh.value) : '—'
)

function levelText(log) {
  if (typeof log === 'string') return 'INFO'
  return String(log.level || log.levelname || 'INFO').toUpperCase()
}

function levelType(log) {
  const value = levelText(log)
  if (value === 'ERROR' || value === 'CRITICAL') return 'danger'
  if (value === 'WARNING' || value === 'WARN') return 'warning'
  if (value === 'DEBUG') return 'info'
  return 'primary'
}

function logTime(log) {
  if (typeof log === 'string') return ''
  return formatTime(log.timestamp || log.time || log.created_at || log.asctime)
}

function logMessage(log) {
  if (typeof log === 'string') return log
  const message = log.message || log.msg || ''
  const extra = log.exception || log.exc_info
  if (extra) return `${message}\n${typeof extra === 'string' ? extra : prettyJson(extra)}`
  return message || prettyJson(log)
}

async function loadLogs() {
  loading.value = true
  error.value = ''
  try {
    const data = await monitorApi.getLogs({
      level: level.value || undefined,
      limit: limit.value
    })
    // 后端返回 {path, level, total, lines: ["2026-12-03 12:00:00,000 - INFO - logger - msg"]}
    const rawItems = pickItems(data)
    const lines = rawItems.length ? rawItems : Array.isArray(data?.lines) ? data.lines : []
    logs.value = lines.map(normalizeLine)
    lastRefresh.value = new Date().toISOString()
    await nextTick()
    endRef.value?.scrollIntoView?.({ block: 'nearest' })
  } catch {
    logs.value = []
    error.value = '日志接口不可用，请确认后端 /monitor/logs 已启动'
  } finally {
    loading.value = false
  }
}

/** 把纯文本日志行解析为 {timestamp, level, logger, message} */
function normalizeLine(line) {
  if (line && typeof line === 'object') return line
  const text = String(line ?? '')
  const match = text.match(
    /^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[,.]\d+)?)\s*[-|]\s*([A-Z]+)\s*[-|]\s*([\w.]+)\s*[-|]\s*(.*)$/
  )
  if (match) {
    return { timestamp: match[1], level: match[2], logger: match[3], message: match[4] }
  }
  return { level: 'INFO', logger: 'app', message: text, raw: text }
}

function startTimer() {
  stopTimer()
  timer = setInterval(() => {
    if (autoRefresh.value && !document.hidden) loadLogs()
  }, 5000)
}

function stopTimer() {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
}

watch(autoRefresh, (value) => {
  if (value) loadLogs()
})

onMounted(() => {
  loadLogs()
  startTimer()
})

onBeforeUnmount(stopTimer)
</script>

<style scoped>
.log-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.log-card {
  overflow: hidden;
}

.log-body {
  min-height: 260px;
  background: #0f172a;
  padding: 12px 0;
}

.log-list {
  max-height: 560px;
  overflow-y: auto;
  padding: 0 14px;
  color: #cbd5e1;
  font-size: 12px;
  line-height: 1.9;
}

.log-list--wrap .log-line__message {
  white-space: pre-wrap;
  word-break: break-all;
}

.log-line {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 1px 0;
  border-bottom: 1px solid rgba(148, 163, 184, 0.06);
}

.log-line:hover {
  background: rgba(148, 163, 184, 0.08);
}

.log-line__time {
  color: #64748b;
  flex-shrink: 0;
}

.log-line__level {
  flex-shrink: 0;
  transform: scale(0.92);
  transform-origin: left center;
}

.log-line__logger {
  color: #7dd3fc;
  flex-shrink: 0;
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.log-line__message {
  color: #e2e8f0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  flex: 1;
  min-width: 0;
}

.log-end {
  text-align: center;
  color: #475569;
  padding: 10px 0 4px;
  font-size: 11px;
}
</style>
