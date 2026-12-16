<template>
  <header class="app-header">
    <div class="app-header__left">
      <el-button class="app-header__collapse" text @click="$emit('toggle')">
        <el-icon :size="18">
          <component :is="collapsed ? 'Expand' : 'Fold'" />
        </el-icon>
      </el-button>
      <AppBreadcrumb class="app-header__crumb" />
    </div>

    <div class="app-header__right">
      <!-- Agent 运行状态徽标（仅员工可见，避免客户角色请求员工接口） -->
      <el-tooltip v-if="isStaff" :content="runtimeTip" placement="bottom">
        <div class="runtime-badge" :class="`runtime-badge--${runtimeState}`">
          <span class="dot" :class="runtimeDotClass"></span>
          <span class="runtime-badge__text">{{ runtimeText }}</span>
        </div>
      </el-tooltip>

      <el-tooltip v-if="canViewApprovals" content="人工审批中心" placement="bottom">
        <el-badge :value="pendingApprovals" :hidden="!pendingApprovals" :max="99" class="header-badge">
          <el-button text circle @click="router.push('/permission/approvals')">
            <el-icon :size="17"><Bell /></el-icon>
          </el-button>
        </el-badge>
      </el-tooltip>

      <el-divider direction="vertical" />

      <el-dropdown trigger="click" @command="handleCommand">
        <div class="user-chip">
          <div class="user-chip__avatar">{{ userStore.initial }}</div>
          <div class="user-chip__info">
            <span class="user-chip__name">{{ userStore.displayName }}</span>
            <span class="user-chip__role">{{ roleLabel }}</span>
          </div>
          <el-icon class="user-chip__caret"><ArrowDown /></el-icon>
        </div>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="profile">
              <el-icon><UserFilled /></el-icon>个人中心
            </el-dropdown-item>
            <el-dropdown-item v-if="canViewApprovals" command="approvals">
              <el-icon><Stamp /></el-icon>审批中心
            </el-dropdown-item>
            <el-dropdown-item v-if="isStaff" command="harness" divided>
              <el-icon><Setting /></el-icon>Harness 总览
            </el-dropdown-item>
            <el-dropdown-item command="logout" divided>
              <el-icon><SwitchButton /></el-icon>退出登录
            </el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </div>
  </header>
</template>

<script setup>
/** 白色顶栏：折叠按钮、面包屑、Agent 运行状态、审批角标、用户下拉。 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import AppBreadcrumb from './AppBreadcrumb.vue'
import * as harnessApi from '@/api/harness'
import * as permissionApi from '@/api/permission'
import { usePermission } from '@/composables/usePermission'
import { useUserStore } from '@/stores/user'
import { pickItems } from '@/utils/format'
import { resolveStatus } from '@/utils/constants'

defineProps({
  collapsed: { type: Boolean, default: false }
})
defineEmits(['toggle'])

const router = useRouter()
const userStore = useUserStore()
const { isAdmin, isStaff, canAny } = usePermission()

/** 与后端 ApprovalReader 一致：管理员或具备 monitor:read / ticket:assign 任一权限 */
const canViewApprovals = computed(
  () => isAdmin.value || canAny(['system:monitor:read', 'ticket:assign'])
)

const runtimeState = ref('offline')
const runtimeText = ref('Agent 未连接')
const runtimeTip = ref('无法获取 Harness 运行时状态')
const pendingApprovals = ref(0)

let timer = null

const roleLabel = computed(() => resolveStatus('role', userStore.role).label)

const runtimeDotClass = computed(() => {
  if (runtimeState.value === 'running') return 'dot--pulse'
  if (runtimeState.value === 'idle') return ''
  return 'dot--danger'
})

/** 拉取 Runtime 状态（静默失败，不打断页面） */
async function loadRuntime() {
  if (!isStaff.value) return
  try {
    const runtime = await harnessApi.getRuntime({ silent: true })
    const running = Number(
      runtime?.status?.running_tasks ?? runtime?.snapshot?.scheduler?.running ?? runtime?.running ?? 0
    )
    const maxConcurrency = Number(
      runtime?.status?.max_concurrency ??
        runtime?.snapshot?.scheduler?.max_concurrency ??
        runtime?.max_concurrency ??
        0
    )
    if (running > 0) {
      runtimeState.value = 'running'
      runtimeText.value = `Agent 运行中 ${running}`
    } else {
      runtimeState.value = 'idle'
      runtimeText.value = 'Agent 空闲'
    }
    runtimeTip.value = maxConcurrency
      ? `运行时已就绪，最大并发 ${maxConcurrency}，当前运行 ${running} 个任务`
      : `运行时已就绪，当前运行 ${running} 个任务`
  } catch {
    runtimeState.value = 'offline'
    runtimeText.value = 'Agent 未连接'
    runtimeTip.value = '无法获取 Harness 运行时状态，请确认后端服务已启动'
  }
}

/** 待审批数量（静默失败） */
async function loadPendingApprovals() {
  if (!canViewApprovals.value) {
    pendingApprovals.value = 0
    return
  }
  try {
    const data = await permissionApi.listApprovals({ status: 'pending', page_size: 1 })
    pendingApprovals.value = Number(data?.total ?? pickItems(data).length ?? 0)
  } catch {
    pendingApprovals.value = 0
  }
}

async function handleCommand(command) {
  if (command === 'profile') {
    router.push('/profile')
    return
  }
  if (command === 'approvals') {
    router.push('/permission/approvals')
    return
  }
  if (command === 'harness') {
    router.push('/harness')
    return
  }
  if (command === 'logout') {
    try {
      await ElMessageBox.confirm('确认退出当前账号？', '退出登录', {
        confirmButtonText: '退出',
        cancelButtonText: '取消',
        type: 'warning'
      })
    } catch {
      return
    }
    await userStore.logout()
    router.push('/login')
  }
}

onMounted(() => {
  loadRuntime()
  loadPendingApprovals()
  timer = setInterval(() => {
    loadRuntime()
    loadPendingApprovals()
  }, 60000)
})

// 刷新后资料异步加载完成时，补拉一次员工专属状态
watch(isStaff, (value) => {
  if (value) loadRuntime()
})
watch(canViewApprovals, (value) => {
  if (value) loadPendingApprovals()
})

onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})

defineExpose({ refresh: loadRuntime })
</script>

<style scoped>
.app-header {
  height: var(--cs-header-height);
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 20px 0 12px;
  background: #ffffff;
  border-bottom: 1px solid var(--cs-border);
  box-shadow: 0 1px 4px rgba(17, 26, 46, 0.04);
  z-index: 9;
}

.app-header__left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.app-header__collapse {
  color: var(--cs-text-secondary);
}

.app-header__crumb {
  min-width: 0;
}

.app-header__right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.runtime-badge {
  display: flex;
  align-items: center;
  gap: 2px;
  height: 30px;
  padding: 0 12px;
  border-radius: 999px;
  font-size: 12px;
  background: #f0f7f2;
  color: #2c8a3f;
  border: 1px solid #d6ecdb;
  white-space: nowrap;
}

.runtime-badge--running {
  background: #eef1ff;
  color: var(--cs-primary);
  border-color: #dbe2ff;
}

.runtime-badge--offline {
  background: #fdf0ef;
  color: var(--cs-danger);
  border-color: #f7d8d5;
}

.runtime-badge__text {
  margin-left: 4px;
}

.header-badge :deep(.el-badge__content) {
  top: 5px;
  right: 8px;
}

.user-chip {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 8px 4px 4px;
  border-radius: 999px;
  cursor: pointer;
  transition: background 0.16s ease;
}

.user-chip:hover {
  background: #f5f7fb;
}

.user-chip__avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: linear-gradient(135deg, #6d8bff, #4f6ef7);
  color: #ffffff;
  font-size: 14px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 4px 10px rgba(79, 110, 247, 0.28);
}

.user-chip__info {
  display: flex;
  flex-direction: column;
  line-height: 1.2;
}

.user-chip__name {
  font-size: 13px;
  color: var(--cs-text);
  font-weight: 500;
}

.user-chip__role {
  font-size: 11px;
  color: var(--cs-text-muted);
}

.user-chip__caret {
  color: var(--cs-text-muted);
  font-size: 12px;
}

@media (max-width: 900px) {
  .runtime-badge__text,
  .user-chip__info {
    display: none;
  }
}
</style>
