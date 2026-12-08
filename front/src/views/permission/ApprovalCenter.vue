<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">审批中心</h2>
        <p class="page__desc">
          Agent 调用高风险工具或退款等操作会生成审批单，由人工确认后继续执行。
        </p>
      </div>
      <div class="page__actions">
        <el-button :loading="loading" @click="loadList">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div class="stat-grid">
      <div class="stat-card stat-card--warning">
        <div class="stat-card__top">
          <span class="stat-card__label">待审批</span>
          <span class="stat-card__icon"><el-icon><Clock /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(counts.pending) }}</div>
      </div>
      <div class="stat-card stat-card--success">
        <div class="stat-card__top">
          <span class="stat-card__label">已同意</span>
          <span class="stat-card__icon"><el-icon><CircleCheck /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(counts.approved) }}</div>
      </div>
      <div class="stat-card stat-card--danger">
        <div class="stat-card__top">
          <span class="stat-card__label">已驳回</span>
          <span class="stat-card__icon"><el-icon><CircleClose /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(counts.rejected) }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-card__top">
          <span class="stat-card__label">当前列表</span>
          <span class="stat-card__icon"><el-icon><Stamp /></el-icon></span>
        </div>
        <div class="stat-card__value">{{ formatNumber(items.length) }}</div>
        <div class="stat-card__hint">筛选状态：{{ status || '全部' }}</div>
      </div>
    </div>

    <div class="card">
      <div class="card__body approval-tabs">
        <el-radio-group v-model="status" @change="loadList">
          <el-radio-button value="">全部</el-radio-button>
          <el-radio-button value="pending">待审批</el-radio-button>
          <el-radio-button value="approved">已同意</el-radio-button>
          <el-radio-button value="rejected">已驳回</el-radio-button>
        </el-radio-group>
        <span class="text-muted text-small">
          审批操作会调用 <code class="mono">/permissions/approvals/{no}/approve|reject</code>
        </span>
      </div>
    </div>

    <div v-loading="loading" class="approval-grid">
      <ApprovalCard
        v-for="item in items"
        :key="item.approval_no || item.id"
        :approval="item"
        :loading="actingNo === item.approval_no ? actingType : ''"
        @approve="approve"
        @reject="reject"
        @detail="showDetail"
      />

      <div v-if="!items.length && !loading" class="card card--pad approval-empty">
        <el-empty :description="error || '暂无审批单，Agent 触发高风险操作后会出现在这里'" :image-size="90">
          <el-button type="primary" @click="loadList">重新加载</el-button>
        </el-empty>
      </div>
    </div>

    <!-- 审批详情 -->
    <el-dialog v-model="detailVisible" title="审批单详情" width="620px">
      <template v-if="activeApproval">
        <div class="detail-grid">
          <div class="detail-item">
            <div class="detail-item__label">审批单号</div>
            <div class="detail-item__value mono">{{ activeApproval.approval_no }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">状态</div>
            <div class="detail-item__value">
              <StatusTag category="approval" :status="activeApproval.status" />
            </div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">工具</div>
            <div class="detail-item__value mono">{{ activeApproval.tool_name }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">风险等级</div>
            <div class="detail-item__value">
              <StatusTag category="risk" :status="activeApproval.risk_level || 'medium'" />
            </div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">发起人</div>
            <div class="detail-item__value">{{ activeApproval.requested_by || activeApproval.agent_name || '—' }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">创建时间</div>
            <div class="detail-item__value">{{ formatDateTime(activeApproval.created_at) }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">决策人</div>
            <div class="detail-item__value">{{ activeApproval.decided_by || '—' }}</div>
          </div>
          <div class="detail-item">
            <div class="detail-item__label">决策时间</div>
            <div class="detail-item__value">{{ formatDateTime(activeApproval.decided_at) }}</div>
          </div>
        </div>

        <div class="mt-12">
          <div class="detail-item__label">审批原因</div>
          <p class="detail-text">{{ activeApproval.reason || '—' }}</p>
        </div>
        <div class="mt-12">
          <div class="detail-item__label">调用参数</div>
          <pre class="pre-box mono">{{ prettyJson(activeApproval.arguments) }}</pre>
        </div>
        <div v-if="activeApproval.decision_comment" class="mt-12">
          <div class="detail-item__label">审批意见</div>
          <p class="detail-text">{{ activeApproval.decision_comment }}</p>
        </div>
      </template>
      <template #footer>
        <el-button @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
/** 审批中心：待审批卡片、同意/驳回（带意见）、审批详情。 */
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import ApprovalCard from '@/components/chat/ApprovalCard.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import * as permissionApi from '@/api/permission'
import { errorText, formatDateTime, formatNumber, pickItems, prettyJson } from '@/utils/format'

const status = ref('')
const items = ref([])
const loading = ref(false)
const error = ref('')
const actingNo = ref('')
const actingType = ref('')

const detailVisible = ref(false)
const activeApproval = ref(null)

const counts = computed(() => {
  const result = { pending: 0, approved: 0, rejected: 0 }
  items.value.forEach((item) => {
    const key = String(item.status || '')
    if (key in result) result[key] += 1
  })
  return result
})

async function loadList() {
  loading.value = true
  error.value = ''
  try {
    const data = await permissionApi.listApprovals({
      status: status.value || undefined,
      page: 1,
      page_size: 100
    })
    items.value = pickItems(data)
  } catch (err) {
    items.value = []
    error.value = '审批列表加载失败，请确认后端审批接口已启动'
  } finally {
    loading.value = false
  }
}

function showDetail(item) {
  activeApproval.value = item
  detailVisible.value = true
}

async function decide(item, approved) {
  const approvalNo = item.approval_no || item.id
  if (!approvalNo) return
  let comment = ''
  try {
    const { value } = await ElMessageBox.prompt(
      approved ? '确认同意该审批？可填写审批意见。' : '请填写驳回原因（建议说明理由）。',
      approved ? '同意审批' : '驳回审批',
      {
        confirmButtonText: approved ? '同意' : '驳回',
        cancelButtonText: '取消',
        inputType: 'textarea',
        inputPlaceholder: '审批意见（可选/必填）',
        inputValidator: (value) => (!approved && !String(value || '').trim() ? '驳回时请填写原因' : true)
      }
    )
    comment = value || ''
  } catch {
    return
  }

  actingNo.value = approvalNo
  actingType.value = approved ? 'approve' : 'reject'
  try {
    const payload = { comment }
    if (approved) await permissionApi.approveApproval(approvalNo, payload)
    else await permissionApi.rejectApproval(approvalNo, payload)
    ElMessage.success(approved ? '已同意该审批' : '已驳回该审批')
    loadList()
  } catch (err) {
    ElMessage.error(errorText(err, '审批提交失败'))
  } finally {
    actingNo.value = ''
    actingType.value = ''
  }
}

function approve(item) {
  decide(item, true)
}

function reject(item) {
  decide(item, false)
}

onMounted(loadList)
</script>

<style scoped>
.approval-tabs {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.approval-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 16px;
  align-items: start;
}

.approval-empty {
  grid-column: 1 / -1;
}

.detail-text {
  margin: 4px 0 0;
  font-size: 13px;
  line-height: 1.8;
  color: var(--cs-text-secondary);
}
</style>
