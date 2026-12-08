<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">投诉详情</h2>
        <p class="page__desc">投诉内容、智能分析结果与处理记录。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/complaints')">
          <el-icon><Back /></el-icon>返回列表
        </el-button>
        <el-button :loading="analyzing" @click="analyze">
          <el-icon><MagicStick /></el-icon>智能分析
        </el-button>
        <el-button :loading="generatingSolution" @click="generateSolution">
          <el-icon><Document /></el-icon>生成处理方案
        </el-button>
        <el-button type="primary" @click="openHandle">
          <el-icon><Select /></el-icon>处理投诉
        </el-button>
      </div>
    </div>

    <el-skeleton v-if="loading && !complaint" :rows="6" animated class="card card--pad" />

    <template v-else>
      <el-empty v-if="!complaint" description="投诉不存在">
        <el-button type="primary" @click="router.push('/complaints')">返回投诉列表</el-button>
      </el-empty>

      <div v-else class="complaint-detail__grid">
        <ComplaintDetail :complaint="complaint" :loading="loading" />

        <div class="complaint-detail__side">
          <ComplaintAnalysis
            :analysis="analysisResult"
            :sentiment="analysisResult?.sentiment || ''"
            :severity="analysisResult?.severity || complaint.severity || ''"
            :loading="analyzing"
            @analyze="analyze"
          />

          <div v-if="solutionResult" class="card">
            <div class="card__head">
              <span class="card__title">建议处理方案</span>
              <el-tag v-if="solutionResult.knowledge_refs?.length" size="small" type="success" round>
                知识库 {{ solutionResult.knowledge_refs.length }} 条
              </el-tag>
            </div>
            <div class="card__body">
              <p class="solution-text">{{ solutionResult.solution }}</p>
              <ol v-if="solutionResult.suggestions?.length" class="solution-list">
                <li v-for="(item, index) in solutionResult.suggestions" :key="index">{{ item }}</li>
              </ol>
              <div v-if="solutionResult.knowledge_refs?.length" class="knowledge-refs">
                <div class="detail-item__label">知识引用</div>
                <div v-for="(ref, index) in solutionResult.knowledge_refs" :key="index" class="knowledge-ref">
                  {{ ref.title || ref.source || ref.content || JSON.stringify(ref) }}
                </div>
              </div>
            </div>
          </div>

          <div class="card">
            <div class="card__head">
              <span class="card__title">工单跟踪</span>
              <StatusTag v-if="tracking?.ticket" category="ticket" :status="tracking.ticket.status" />
            </div>
            <div class="card__body">
              <template v-if="tracking?.ticket">
                <div class="tracking-head">
                  <router-link :to="`/tickets/${tracking.ticket.id}`" class="mono">
                    {{ tracking.ticket.ticket_no }}
                  </router-link>
                  <span class="text-muted text-small">
                    处理人 {{ tracking.ticket.assignee_id ? `#${tracking.ticket.assignee_id}` : '未分配' }}
                  </span>
                </div>
                <el-timeline v-if="tracking.logs?.length" class="mt-12">
                  <el-timeline-item
                    v-for="log in tracking.logs"
                    :key="log.id"
                    :timestamp="formatDateTime(log.created_at)"
                    placement="top"
                  >
                    <span class="text-small">{{ log.operation_content || log.operation_type }}</span>
                  </el-timeline-item>
                </el-timeline>
                <el-empty v-else description="暂无工单处理日志" :image-size="60" />
              </template>
              <el-empty v-else description="尚未关联工单" :image-size="60" />
            </div>
          </div>

          <div class="card">
            <div class="card__head">
              <span class="card__title">处理记录</span>
            </div>
            <div class="card__body">
              <el-timeline>
                <el-timeline-item :timestamp="formatDateTime(complaint.created_at)" placement="top">
                  客户提交投诉
                </el-timeline-item>
                <el-timeline-item
                  v-if="complaint.resolution"
                  :timestamp="formatDateTime(complaint.resolved_at || complaint.updated_at)"
                  type="success"
                  placement="top"
                >
                  客服已处理：{{ complaint.resolution }}
                </el-timeline-item>
                <el-timeline-item v-else :timestamp="formatDateTime(complaint.updated_at)" placement="top">
                  等待处理中
                </el-timeline-item>
              </el-timeline>
            </div>
          </div>
        </div>
      </div>
    </template>

    <el-dialog v-model="handleVisible" title="处理投诉" width="520px">
      <el-form :model="handleForm" label-width="90px">
        <el-form-item label="处理状态">
          <el-select v-model="handleForm.status" style="width: 100%">
            <el-option label="处理中" value="processing" />
            <el-option label="已解决" value="resolved" />
            <el-option label="已关闭" value="closed" />
          </el-select>
        </el-form-item>
        <el-form-item label="解决方案">
          <el-input
            v-model="handleForm.resolution"
            type="textarea"
            :rows="4"
            maxlength="500"
            show-word-limit
            placeholder="记录补偿方案、沟通结果等"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="handleVisible = false">取消</el-button>
        <el-button type="primary" :loading="handling" @click="submitHandle">提交处理</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 投诉详情：信息卡片 + 分析结果 + 处理提交。 */
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import ComplaintDetail from '@/components/complaint/ComplaintDetail.vue'
import ComplaintAnalysis from '@/components/complaint/ComplaintAnalysis.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as complaintApi from '@/api/complaint'
import { errorText, formatDateTime } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const complaintId = computed(() => route.params.id)
const complaint = ref(null)
const loading = ref(false)
const analyzing = ref(false)
const handleVisible = ref(false)
const handling = ref(false)
const analysisResult = ref(null)
const generatingSolution = ref(false)
const solutionResult = ref(null)
const tracking = ref(null)
const handleForm = reactive({ status: 'resolved', resolution: '' })

async function load() {
  loading.value = true
  try {
    const [detail, track] = await Promise.all([
      complaintApi.getComplaint(complaintId.value),
      complaintApi.getComplaintTracking(complaintId.value).catch(() => null)
    ])
    complaint.value = detail || null
    tracking.value = track || null
  } catch {
    complaint.value = null
    tracking.value = null
  } finally {
    loading.value = false
  }
}

async function generateSolution() {
  if (!complaintId.value) return
  generatingSolution.value = true
  try {
    solutionResult.value = await complaintApi.generateComplaintSolution(complaintId.value)
    ElMessage.success('处理方案已生成')
  } catch (error) {
    ElMessage.error(errorText(error, '生成失败'))
  } finally {
    generatingSolution.value = false
  }
}

async function analyze() {
  if (!complaintId.value) return
  analyzing.value = true
  try {
    const data = await complaintApi.analyzeComplaint(complaintId.value)
    // 分析结果是计算值，不落库；保存在组件本地状态，避免 load() 覆盖
    analysisResult.value = data || null
    ElMessage.success('分析完成')
  } catch (error) {
    ElMessage.error(errorText(error, '分析失败，请确认 LLM 服务可用'))
  } finally {
    analyzing.value = false
  }
}

function openHandle() {
  handleForm.status = complaint.value?.status === 'pending' ? 'processing' : 'resolved'
  handleForm.resolution = complaint.value?.resolution || ''
  handleVisible.value = true
}

async function submitHandle() {
  if (!handleForm.resolution.trim()) {
    ElMessage.warning('请填写解决方案')
    return
  }
  handling.value = true
  try {
    await complaintApi.handleComplaint(complaintId.value, { ...handleForm })
    ElMessage.success('处理结果已提交')
    handleVisible.value = false
    load()
  } catch (error) {
    ElMessage.error(errorText(error, '提交失败'))
  } finally {
    handling.value = false
  }
}

watch(complaintId, load, { immediate: true })
</script>

<style scoped>
.complaint-detail__grid {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.complaint-detail__side {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.solution-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.8;
  color: var(--cs-text-secondary);
  white-space: pre-wrap;
}

.solution-list {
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

.tracking-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

@media (max-width: 1100px) {
  .complaint-detail__grid {
    grid-template-columns: 1fr;
  }
}
</style>
