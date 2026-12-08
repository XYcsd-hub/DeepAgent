<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">权限配置</h2>
        <p class="page__desc">
          以「资源 × 动作」矩阵配置角色权限，保存后调用
          <code class="mono">PUT /permissions/roles/{role}/permissions</code>。
        </p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/permission/roles')">
          <el-icon><Back /></el-icon>角色管理
        </el-button>
        <el-button :loading="loading" @click="loadPermissions">
          <el-icon><Refresh /></el-icon>重新加载
        </el-button>
        <el-button type="primary" :loading="saving" @click="save">
          <el-icon><Select /></el-icon>保存权限
        </el-button>
      </div>
    </div>

    <div class="card">
      <div class="card__body permission-toolbar">
        <div class="flex-center">
          <span class="text-strong">目标角色：</span>
          <el-select v-model="role" style="width: 180px" @change="loadPermissions">
            <el-option v-for="item in roleOptions" :key="item" :label="item" :value="item" />
          </el-select>
          <StatusTag category="role" :status="role" />
        </div>
        <div class="flex-center">
          <el-tag size="small" type="info" round>已选 {{ checked.length }} 项</el-tag>
          <el-button text size="small" @click="checkAll">全选</el-button>
          <el-button text size="small" @click="clearAll">清空</el-button>
        </div>
      </div>
    </div>

    <div v-if="patterns.length" class="card">
      <div class="card__body">
        <div class="flex-between pattern-row">
          <div class="flex-center flex-wrap">
            <span class="text-strong">当前策略模式：</span>
            <el-tag
              v-for="pattern in patterns"
              :key="pattern"
              size="small"
              :type="pattern.includes('*') ? 'warning' : 'primary'"
              effect="plain"
              round
            >
              {{ pattern }}
            </el-tag>
          </div>
          <span class="text-muted text-small">
            含通配符（如 <code class="mono">*:read</code>）；保存后将替换为下方勾选的精确权限
          </span>
        </div>
      </div>
    </div>

    <div v-loading="loading" class="card">
      <div class="card__head">
        <span class="card__title">权限矩阵</span>
        <span class="text-muted text-small">勾选后点击右上角「保存权限」生效</span>
      </div>
      <div class="card__body card__body--flush">
        <el-table :data="matrix" size="small" border>
          <el-table-column prop="label" label="资源" width="130" fixed>
            <template #default="{ row }">
              <span class="text-strong">{{ row.label }}</span>
              <div class="mono text-muted text-small">{{ row.resource }}</div>
            </template>
          </el-table-column>
          <el-table-column
            v-for="action in ALL_ACTIONS"
            :key="action"
            :label="ACTION_LABEL[action] || action"
            align="center"
            min-width="86"
          >
            <template #default="{ row }">
              <el-checkbox
                v-if="row.actions.includes(action)"
                :model-value="checked.includes(`${row.resource}:${action}`)"
                @change="(value) => toggle(`${row.resource}:${action}`, value)"
              />
              <span v-else class="text-muted">—</span>
            </template>
          </el-table-column>
          <el-table-column label="整行" width="70" align="center">
            <template #default="{ row }">
              <el-checkbox
                :model-value="row.actions.every((action) => checked.includes(`${row.resource}:${action}`))"
                :indeterminate="
                  row.actions.some((action) => checked.includes(`${row.resource}:${action}`)) &&
                  !row.actions.every((action) => checked.includes(`${row.resource}:${action}`))
                "
                @change="(value) => toggleRow(row, value)"
              />
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>

    <div class="card">
      <div class="card__body">
        <el-alert type="info" :closable="false" show-icon title="权限标识说明">
          <p class="tip-text">
            权限以 <code class="mono">resource:action</code> 形式表示（如
            <code class="mono">refund:approve</code>）。后端
            <code class="mono">DEFAULT_ROLE_POLICIES</code> 支持 <code class="mono">*</code> 通配，
            admin 角色默认拥有全部权限。
          </p>
        </el-alert>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 权限配置：按资源矩阵勾选、批量选择并保存为权限列表。 */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import StatusTag from '@/components/common/StatusTag.vue'
import * as permissionApi from '@/api/permission'
import { ACTION_LABEL, PERMISSION_RESOURCES } from '@/utils/constants'
import { errorText } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const ALL_ACTIONS = ['read', 'write', 'delete', 'approve', 'reject', 'assign', 'close', 'run', 'config', 'execute', 'analyze', 'cancel']

const role = ref(typeof route.query.role === 'string' ? route.query.role : 'agent')
const roleOptions = ref(['admin', 'agent', 'customer'])
const checked = ref([])
const patterns = ref([])
const loading = ref(false)
const saving = ref(false)

const matrix = computed(() => PERMISSION_RESOURCES)

async function loadRoles() {
  try {
    const data = await permissionApi.listRoles()
    const raw = data?.roles ?? data
    if (Array.isArray(raw) && raw.length) {
      roleOptions.value = raw.map((item) => (typeof item === 'string' ? item : item.role || item.name)).filter(Boolean)
    }
  } catch {
    roleOptions.value = ['admin', 'agent', 'customer']
  }
}

async function loadPermissions() {
  loading.value = true
  try {
    const data = await permissionApi.getRolePermissions(role.value)
    let list = []
    if (Array.isArray(data)) list = data
    else if (Array.isArray(data?.permissions)) list = data.permissions
    else if (data && typeof data === 'object') {
      list = Object.entries(data)
        .filter(([, value]) => value === true || (Array.isArray(value) && value.length))
        .flatMap(([key, value]) => (Array.isArray(value) ? value : [key]))
    }
    // 后端可能返回资源 → 动作数组，转换为 resource:action
    patterns.value = list.filter((item) => typeof item === 'string')
    checked.value = list
      .map((item) => {
        if (typeof item === 'string') return item
        if (item?.resource && item?.action) return `${item.resource}:${item.action}`
        return null
      })
      .filter((item) => Boolean(item) && !item.includes('*'))
  } catch {
    checked.value = []
    patterns.value = []
  } finally {
    loading.value = false
  }
}

function toggle(permission, value) {
  if (value) {
    if (!checked.value.includes(permission)) checked.value = [...checked.value, permission]
  } else {
    checked.value = checked.value.filter((item) => item !== permission)
  }
}

function toggleRow(row, value) {
  const permissions = row.actions.map((action) => `${row.resource}:${action}`)
  if (value) {
    checked.value = Array.from(new Set([...checked.value, ...permissions]))
  } else {
    checked.value = checked.value.filter((item) => !permissions.includes(item))
  }
}

function checkAll() {
  checked.value = PERMISSION_RESOURCES.flatMap((item) =>
    item.actions.map((action) => `${item.resource}:${action}`)
  )
}

function clearAll() {
  checked.value = []
}

async function save() {
  if (!checked.value.length) {
    ElMessage.warning('至少选择一项权限')
    return
  }
  saving.value = true
  try {
    await permissionApi.updateRolePermissions(role.value, { permissions: checked.value })
    ElMessage.success(`角色「${role.value}」权限已保存`)
  } catch (error) {
    ElMessage.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  await loadRoles()
  await loadPermissions()
})
</script>

<style scoped>
.permission-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.pattern-row {
  align-items: flex-start;
}

.tip-text {
  margin: 4px 0 0;
  font-size: 12.5px;
  line-height: 1.8;
}
</style>
