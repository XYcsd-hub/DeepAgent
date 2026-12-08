<template>
  <div class="panel card">
    <div class="card__head">
      <div class="card__title">
        权限策略
        <el-tag size="small" type="info" round>{{ roleItems.length }} 个角色</el-tag>
        <el-tag v-if="pendingApprovals" size="small" type="warning" round>
          待审批 {{ pendingApprovals }}
        </el-tag>
      </div>
      <div class="flex-center">
        <el-button text size="small" :loading="loading" @click="refresh">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <div v-if="roleItems.length" class="role-grid">
        <div v-for="item in roleItems" :key="item.role" class="role-card">
          <div class="role-card__head">
            <StatusTag category="role" :status="item.role" />
            <el-tag size="small" type="info" round>{{ item.permissions.length }} 项</el-tag>
          </div>
          <div class="role-card__body">
            <el-tag
              v-for="permission in item.permissions"
              :key="permission"
              size="small"
              effect="plain"
              class="permission-tag"
              :type="permission === '*' ? 'danger' : 'primary'"
            >
              {{ permission === '*' ? '全部权限' : permission }}
            </el-tag>
            <span v-if="!item.permissions.length" class="text-muted text-small">未配置任何权限</span>
          </div>
        </div>
      </div>

      <el-empty v-else :description="error || '暂无权限策略快照'" :image-size="80" />

      <div v-if="approvalStats" class="approval-summary mt-16">
        <el-icon><Stamp /></el-icon>
        <span>审批队列：</span>
        <el-tag size="small" type="warning" round>待审批 {{ approvalStats.pending }}</el-tag>
        <el-tag size="small" type="success" round>已通过 {{ approvalStats.approved }}</el-tag>
        <el-tag size="small" type="danger" round>已驳回 {{ approvalStats.rejected }}</el-tag>
        <router-link to="/permission/approvals" class="text-small">前往审批中心 →</router-link>
      </div>
    </div>
  </div>
</template>

<script setup>
/** Harness 权限面板：角色权限快照（permission_manager.snapshot）与审批队列概览。 */
import { computed, onMounted } from 'vue'
import { storeToRefs } from 'pinia'
import StatusTag from '@/components/common/StatusTag.vue'
import { useHarnessStore } from '@/stores/harness'

const store = useHarnessStore()
const { permissions: data } = storeToRefs(store)

const loading = computed(() => Boolean(store.loading.permissions))
const error = computed(() => store.errors.permissions)

/** 后端结构：{snapshot: {roles: {role: {permissions: [...]}}, policies, overrides}, approvals: [...]} */
const snapshot = computed(() => data.value?.snapshot || data.value || {})

/** 单个角色的权限数组（兼容 {permissions: []} / [] / dict） */
function normalizePermissions(value) {
  if (!value) return []
  if (Array.isArray(value)) return value.map(String)
  if (typeof value === 'object') {
    if (Array.isArray(value.permissions)) return value.permissions.map(String)
    if (typeof value.permissions === 'string') return [value.permissions]
    return Object.entries(value)
      .filter(([, allowed]) => allowed === true)
      .map(([key]) => key)
  }
  return [String(value)]
}

const roleItems = computed(() => {
  const roles = snapshot.value.roles || snapshot.value.policies || {}
  if (Array.isArray(roles)) {
    return roles.map((item) => ({
      role: item.role || item.name,
      permissions: normalizePermissions(item)
    }))
  }
  return Object.entries(roles).map(([role, info]) => ({
    role,
    permissions: normalizePermissions(info)
  }))
})

const approvals = computed(() => (Array.isArray(data.value?.approvals) ? data.value.approvals : []))

const approvalStats = computed(() => {
  if (!data.value || !approvals.value.length) return null
  const result = { pending: 0, approved: 0, rejected: 0 }
  approvals.value.forEach((item) => {
    const status = String(item.status || '').toLowerCase()
    if (status in result) result[status] += 1
  })
  return result
})

const pendingApprovals = computed(() => approvalStats.value?.pending || 0)

async function refresh() {
  await store.load('permissions')
}

onMounted(refresh)
</script>

<style scoped>
.role-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 14px;
}

.role-card {
  border: 1px solid var(--cs-border);
  border-radius: var(--cs-radius-sm);
  overflow: hidden;
}

.role-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  background: #f7f9ff;
  border-bottom: 1px solid var(--cs-border);
}

.role-card__body {
  padding: 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-height: 220px;
  overflow-y: auto;
}

.permission-tag {
  font-family: 'JetBrains Mono', Consolas, monospace;
  font-size: 11px;
}

.approval-summary {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 12px 14px;
  border-radius: var(--cs-radius-sm);
  background: #fafbff;
  border: 1px dashed var(--cs-border);
  font-size: 13px;
}
</style>
