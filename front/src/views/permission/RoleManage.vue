<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">角色管理</h2>
        <p class="page__desc">系统内置 admin / agent / customer 三类角色，可查看并调整其权限集合。</p>
      </div>
      <div class="page__actions">
        <el-button :loading="loading" @click="loadRoles">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
        <el-button type="primary" @click="router.push('/permission/manage')">
          <el-icon><Lock /></el-icon>权限配置
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="role-grid">
      <div v-for="item in roles" :key="item.role" class="card role-card">
        <div class="role-card__head">
          <div class="role-card__icon">
            <el-icon :size="20"><UserFilled /></el-icon>
          </div>
          <div class="role-card__title">
            <StatusTag category="role" :status="item.role" />
            <span class="text-muted text-small">{{ item.permissions.length }} 项权限</span>
          </div>
        </div>

        <p class="role-card__desc">{{ item.description || ROLE_DESC[item.role] || '自定义角色' }}</p>

        <div class="role-card__tags">
          <el-tag
            v-for="permission in item.permissions.slice(0, 8)"
            :key="permission"
            size="small"
            effect="plain"
            type="primary"
            round
          >
            {{ permission === '*' ? '全部权限' : permission }}
          </el-tag>
          <span v-if="item.permissions.length > 8" class="text-muted text-small">
            +{{ item.permissions.length - 8 }}
          </span>
          <span v-if="!item.permissions.length" class="text-muted text-small">未配置权限或接口不可用</span>
        </div>

        <div class="role-card__footer">
          <el-button
            size="small"
            type="primary"
            plain
            @click="router.push({ path: '/permission/manage', query: { role: item.role } })"
          >
            配置权限
          </el-button>
          <el-button size="small" text @click="router.push('/permission/approvals')">
            审批中心
          </el-button>
        </div>
      </div>

      <div v-if="!roles.length && !loading" class="card card--pad role-empty">
        <el-empty description="无法获取角色列表（接口未实现或后端未启动）">
          <el-button type="primary" @click="router.push('/permission/manage')">手动配置权限</el-button>
        </el-empty>
      </div>
    </div>

    <div class="card">
      <div class="card__head">
        <span class="card__title">角色说明</span>
      </div>
      <div class="card__body">
        <el-table :data="roleTable" size="small" border>
          <el-table-column prop="role" label="角色" width="140">
            <template #default="{ row }">
              <StatusTag category="role" :status="row.role" />
            </template>
          </el-table-column>
          <el-table-column prop="desc" label="职责" min-width="260" />
          <el-table-column prop="scope" label="数据范围" min-width="200" />
          <el-table-column prop="approval" label="高风险操作" width="200" />
        </el-table>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 角色管理：展示角色及其权限集合，跳转到权限配置。 */
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import StatusTag from '@/components/common/StatusTag.vue'
import * as permissionApi from '@/api/permission'
import { pickItems } from '@/utils/format'

const router = useRouter()

const ROLE_DESC = {
  admin: '系统管理员，拥有全部权限与审批能力',
  agent: '客服坐席，可处理客户、订单、工单与退款审批',
  customer: '客户账号，仅可查看自己的订单与工单'
}

const roleTable = [
  {
    role: 'admin',
    desc: '配置 Agent / Harness、管理用户与权限策略',
    scope: '全量业务数据',
    approval: '可审批全部人工审批单'
  },
  {
    role: 'agent',
    desc: '接待会话、处理工单、发起退款与投诉处理',
    scope: '分配给自己的客户与工单',
    approval: '可审批退款（金额阈值内）'
  },
  {
    role: 'customer',
    desc: '提交咨询、查看自己的订单与工单进度',
    scope: '仅本人数据',
    approval: '不可审批'
  }
]

const loading = ref(false)
const roles = ref([])

/** 角色列表结构容错：['admin'] / [{role}] / {roles: [...]} */
function normalizeRoles(data) {
  const raw = data?.roles ?? data?.items ?? data
  if (!Array.isArray(raw)) {
    if (raw && typeof raw === 'object') {
      return Object.keys(raw).map((role) => ({ role, permissions: Array.isArray(raw[role]) ? raw[role] : [] }))
    }
    return []
  }
  return raw.map((item) =>
    typeof item === 'string'
      ? { role: item, permissions: [], description: '' }
      : {
          role: item.role || item.name || item.id,
          description: item.description || '',
          permissions: Array.isArray(item.permissions)
            ? item.permissions
            : pickItems(item.permissions)
        }
  )
}

async function loadPermissions(role) {
  try {
    const data = await permissionApi.getRolePermissions(role)
    if (Array.isArray(data)) return data
    if (Array.isArray(data?.permissions)) return data.permissions
    if (data && typeof data === 'object') {
      return Object.entries(data)
        .filter(([, value]) => value === true || (Array.isArray(value) && value.length))
        .map(([key, value]) => (Array.isArray(value) ? value : key))
        .flat()
    }
    return []
  } catch {
    return []
  }
}

async function loadRoles() {
  loading.value = true
  try {
    roles.value = normalizeRoles(await permissionApi.listRoles())
    if (!roles.value.length) {
      roles.value = ['admin', 'agent', 'customer'].map((role) => ({ role, permissions: [] }))
    }
    await Promise.all(
      roles.value.map(async (item) => {
        if (!item.permissions.length) {
          item.permissions = await loadPermissions(item.role)
        }
      })
    )
  } catch {
    roles.value = ['admin', 'agent', 'customer'].map((role) => ({ role, permissions: [] }))
  } finally {
    loading.value = false
  }
}

onMounted(loadRoles)
</script>

<style scoped>
.role-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 16px;
  align-items: start;
}

.role-card {
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.role-card__head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.role-card__icon {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: var(--cs-primary-soft);
  color: var(--cs-primary);
  display: flex;
  align-items: center;
  justify-content: center;
}

.role-card__title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.role-card__desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--cs-text-muted);
  min-height: 38px;
}

.role-card__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-height: 24px;
  align-items: center;
}

.role-card__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-top: 1px dashed var(--cs-border);
  padding-top: 10px;
}

.role-empty {
  grid-column: 1 / -1;
}
</style>
