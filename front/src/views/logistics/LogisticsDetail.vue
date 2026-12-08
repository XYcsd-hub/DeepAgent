<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">物流详情</h2>
        <p class="page__desc">运单基础信息、实时轨迹与异常处理。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/logistics')">
          <el-icon><Back /></el-icon>返回列表
        </el-button>
        <el-button @click="load">
          <el-icon><Refresh /></el-icon>刷新轨迹
        </el-button>
        <el-button type="warning" plain :loading="analyzing" @click="analyze">
          <el-icon><Warning /></el-icon>异常分析
        </el-button>
      </div>
    </div>

    <el-skeleton v-if="loading && !logistics" :rows="5" animated class="card card--pad" />

    <template v-else>
      <el-empty v-if="!logistics" description="物流单不存在">
        <el-button type="primary" @click="router.push('/logistics')">返回物流列表</el-button>
      </el-empty>

      <template v-else>
        <LogisticsAlert :logistics="logistics" @report="openReport" @call="callCarrier" />

        <div class="card">
          <div class="card__head">
            <div class="flex-center">
              <span class="card__title">运单信息</span>
              <span class="mono text-muted">{{ logistics.logistics_no }}</span>
            </div>
            <StatusTag category="logistics" :status="logistics.shipping_status" />
          </div>
          <div class="card__body">
            <div class="detail-grid">
              <div class="detail-item">
                <div class="detail-item__label">承运商</div>
                <div class="detail-item__value">{{ logistics.carrier || '—' }}</div>
              </div>
              <div class="detail-item">
                <div class="detail-item__label">发货时间</div>
                <div class="detail-item__value">{{ formatDateTime(logistics.shipped_at) }}</div>
              </div>
              <div class="detail-item">
                <div class="detail-item__label">关联订单</div>
                <div class="detail-item__value">
                  <router-link v-if="logistics.order_id" :to="`/orders/${logistics.order_id}`">
                    #{{ logistics.order_id }}
                  </router-link>
                  <span v-else>—</span>
                </div>
              </div>
              <div class="detail-item">
                <div class="detail-item__label">当前位置</div>
                <div class="detail-item__value">{{ logistics.current_location || '—' }}</div>
              </div>
              <div class="detail-item">
                <div class="detail-item__label">预计送达</div>
                <div class="detail-item__value">{{ formatDateTime(logistics.estimated_delivery_at) }}</div>
              </div>
              <div class="detail-item">
                <div class="detail-item__label">收货地址</div>
                <div class="detail-item__value">{{ logistics.shipping_address || '—' }}</div>
              </div>
              <div class="detail-item">
                <div class="detail-item__label">签收时间</div>
                <div class="detail-item__value">{{ formatDateTime(logistics.delivered_at) }}</div>
              </div>
            </div>
          </div>
        </div>

        <div v-if="analysis" class="card">
          <div class="card__head">
            <span class="card__title">异常分析</span>
            <el-tag
              :type="analysis.analysis?.is_abnormal ? 'danger' : 'success'"
              size="small"
              round
            >
              {{ analysis.analysis?.is_abnormal ? '存在异常' : '物流正常' }}
            </el-tag>
          </div>
          <div class="card__body">
            <p class="analysis-summary">{{ analysis.analysis?.summary || '—' }}</p>
            <div class="toolbar-row">
              <span class="text-muted text-small">
                异常类型：{{ analysis.analysis?.abnormal_type || 'none' }}
              </span>
              <span class="text-muted text-small">
                停顿时长：{{ analysis.analysis?.stale_hours ?? '—' }} 小时
              </span>
              <span class="text-muted text-small">
                知识引用：{{ analysis.knowledge_used ? '已使用' : '未使用' }}
              </span>
            </div>
            <ol v-if="analysis.suggestions?.length" class="suggestion-list">
              <li v-for="(item, index) in analysis.suggestions" :key="index">{{ item }}</li>
            </ol>
            <div v-if="analysis.knowledge_refs?.length" class="knowledge-refs">
              <div class="detail-item__label">知识检索依据</div>
              <div v-for="(ref, index) in analysis.knowledge_refs" :key="index" class="knowledge-ref">
                {{ ref.title || ref.source || ref.content || JSON.stringify(ref) }}
              </div>
            </div>
          </div>
        </div>

        <LogisticsTimeline
          :events="events"
          :status="logistics.shipping_status"
          :loading="loading"
          @refresh="load"
        />
      </template>
    </template>

    <el-dialog v-model="reportVisible" title="上报物流异常" width="460px">
      <el-form label-width="80px">
        <el-form-item label="运单号">
          <span class="mono">{{ logistics?.logistics_no || '—' }}</span>
        </el-form-item>
        <el-form-item label="异常类型">
          <el-select v-model="reportForm.issue_type" style="width: 100%">
            <el-option label="长时间未更新" value="stale" />
            <el-option label="包裹破损" value="damaged" />
            <el-option label="配送超时" value="delay" />
            <el-option label="丢件" value="lost" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="reportForm.description" type="textarea" :rows="3" maxlength="200" show-word-limit />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reportVisible = false">取消</el-button>
        <el-button type="danger" :loading="reporting" @click="submitReport">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 物流详情：异常提醒 + 运单信息 + 轨迹时间线。 */
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import LogisticsAlert from '@/components/logistics/LogisticsAlert.vue'
import LogisticsTimeline from '@/components/logistics/LogisticsTimeline.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as logisticsApi from '@/api/logistics'
import { errorText, formatDateTime, pickItems } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const logisticsId = computed(() => route.params.id)
const logistics = ref(null)
const events = ref([])
const loading = ref(false)
const analyzing = ref(false)
const analysis = ref(null)

const reportVisible = ref(false)
const reporting = ref(false)
const reportForm = reactive({ issue_type: 'stale', description: '' })

async function load() {
  loading.value = true
  try {
    const detail = await logisticsApi.getLogistics(logisticsId.value)
    if (!detail) {
      logistics.value = null
      events.value = []
      return
    }
    let tracking = null
    if (detail.logistics_no) {
      try {
        tracking = await logisticsApi.trackLogistics(detail.logistics_no)
      } catch {
        tracking = null
      }
    }
    // 基础信息来自 getLogistics，轨迹与派生字段来自 trackLogistics
    logistics.value = { ...detail, ...(tracking || {}) }
    events.value = pickItems(tracking?.events)
  } catch {
    logistics.value = null
    events.value = []
  } finally {
    loading.value = false
  }
}

async function analyze() {
  if (!logisticsId.value) return
  analyzing.value = true
  try {
    analysis.value = await logisticsApi.analyzeLogistics(logisticsId.value)
  } catch (error) {
    analysis.value = null
    ElMessage.error(errorText(error, '分析失败'))
  } finally {
    analyzing.value = false
  }
}

function openReport() {
  reportForm.issue_type = 'stale'
  reportForm.description = ''
  reportVisible.value = true
}

async function submitReport() {
  if (!logistics.value?.id) return
  if (!reportForm.description.trim()) {
    ElMessage.warning('请填写异常描述（后端要求必填）')
    return
  }
  reporting.value = true
  try {
    await logisticsApi.reportIssue(logistics.value.id, { ...reportForm })
    ElMessage.success('异常已上报')
    reportVisible.value = false
    load()
  } catch (error) {
    ElMessage.error(errorText(error, '上报失败'))
  } finally {
    reporting.value = false
  }
}

function callCarrier() {
  if (logistics.value?.carrier_phone) {
    window.location.href = `tel:${logistics.value.carrier_phone}`
  }
}

watch(logisticsId, load, { immediate: true })
</script>

<style scoped>
.analysis-summary {
  margin: 0;
  font-size: 13px;
  line-height: 1.8;
  color: var(--cs-text-secondary);
}

.toolbar-row {
  display: flex;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
  margin-top: 8px;
}

.suggestion-list {
  margin: 10px 0 0;
  padding-left: 20px;
  font-size: 13px;
  line-height: 1.9;
  color: var(--cs-text-secondary);
}

.knowledge-refs {
  margin-top: 12px;
  padding-top: 10px;
  border-top: dashed 1px var(--cs-border);
  font-size: 12px;
  color: var(--cs-text-muted);
}

.knowledge-ref {
  margin-top: 4px;
  line-height: 1.6;
}
</style>
