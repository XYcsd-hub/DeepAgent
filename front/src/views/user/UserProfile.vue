<template>
  <div class="page profile">
    <div class="page__head">
      <div>
        <h2 class="page__title">个人中心</h2>
        <p class="page__desc">查看账号信息、编辑联系资料，并了解当前角色的权限范围。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/dashboard')">返回工作台</el-button>
        <el-button type="danger" plain @click="handleLogout">
          <el-icon><SwitchButton /></el-icon>退出登录
        </el-button>
      </div>
    </div>

    <div class="profile__grid">
      <div class="card profile__summary">
        <div class="profile__avatar">{{ userStore.initial }}</div>
        <h3 class="profile__name">{{ userStore.displayName }}</h3>
        <StatusTag category="role" :status="userStore.role || 'customer'" />
        <p class="profile__username mono">{{ profile.username || '—' }}</p>

        <div class="profile__meta">
          <div>
            <span class="detail-item__label">邮箱</span>
            <div>{{ profile.email || '—' }}</div>
          </div>
          <div>
            <span class="detail-item__label">手机号</span>
            <div>{{ profile.phone || '—' }}</div>
          </div>
          <div>
            <span class="detail-item__label">最近登录</span>
            <div>{{ formatDateTime(profile.last_login_at) }}</div>
          </div>
          <div>
            <span class="detail-item__label">注册时间</span>
            <div>{{ formatDateTime(profile.created_at) }}</div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card__head">
          <span class="card__title">编辑资料</span>
          <el-button text size="small" :loading="loading" @click="loadProfile">
            <el-icon><Refresh /></el-icon>刷新
          </el-button>
        </div>
        <div class="card__body">
          <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
            <el-form-item label="用户名">
              <el-input :model-value="profile.username" disabled />
            </el-form-item>
            <el-form-item label="邮箱" prop="email">
              <el-input v-model="form.email" placeholder="name@example.com" />
            </el-form-item>
            <el-form-item label="手机号" prop="phone">
              <el-input v-model="form.phone" placeholder="可选" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="saving" @click="submit">
                <el-icon><Select /></el-icon>保存资料
              </el-button>
              <el-button @click="fillForm">重置</el-button>
            </el-form-item>
          </el-form>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card__head">
        <span class="card__title">当前角色权限</span>
        <span class="text-muted text-small">前端按钮级控制，最终以后端校验为准</span>
      </div>
      <div class="card__body">
        <div class="permission-list">
          <el-tag
            v-for="permission in permissions"
            :key="permission"
            size="small"
            effect="plain"
            type="primary"
          >
            {{ permission === '*' ? '全部权限' : permission }}
          </el-tag>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
/** 个人中心：展示账号信息、编辑联系资料、查看角色权限。 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import StatusTag from '@/components/common/StatusTag.vue'
import * as authApi from '@/api/auth'
import { useUserStore } from '@/stores/user'
import { usePermission } from '@/composables/usePermission'
import { errorText, formatDateTime } from '@/utils/format'

const router = useRouter()
const userStore = useUserStore()
const { permissions } = usePermission()

const loading = ref(false)
const saving = ref(false)
const formRef = ref(null)

const profile = computed(() => userStore.profile || {})

const form = reactive({
  email: '',
  phone: ''
})

const rules = {
  email: [{ type: 'email', message: '邮箱格式不正确', trigger: 'blur' }]
}

function fillForm() {
  form.email = profile.value.email || ''
  form.phone = profile.value.phone || ''
}

async function loadProfile() {
  loading.value = true
  try {
    await userStore.loadProfile()
    fillForm()
  } catch (error) {
    ElMessage.error(errorText(error, '资料加载失败'))
  } finally {
    loading.value = false
  }
}

async function submit() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  saving.value = true
  try {
    await authApi.updateMe({
      email: form.email || null,
      phone: form.phone || null
    })
    userStore.updateProfile({ email: form.email, phone: form.phone })
    ElMessage.success('资料已保存')
  } catch (error) {
    ElMessage.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}

async function handleLogout() {
  await userStore.logout()
  router.push('/login')
}

onMounted(() => {
  fillForm()
  if (!profile.value.id) loadProfile()
})
</script>

<style scoped>
.profile__grid {
  display: grid;
  grid-template-columns: minmax(0, 320px) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.profile__summary {
  padding: 26px 22px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 8px;
}

.profile__avatar {
  width: 74px;
  height: 74px;
  border-radius: 22px;
  background: linear-gradient(135deg, #6d8bff, #4f6ef7);
  color: #ffffff;
  font-size: 30px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 10px 24px rgba(79, 110, 247, 0.32);
  margin-bottom: 4px;
}

.profile__name {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: var(--cs-text);
}

.profile__username {
  margin: 0;
  color: var(--cs-text-muted);
  font-size: 12.5px;
}

.profile__meta {
  width: 100%;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px dashed var(--cs-border);
  display: flex;
  flex-direction: column;
  gap: 12px;
  text-align: left;
  font-size: 13px;
}

.permission-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

@media (max-width: 1024px) {
  .profile__grid {
    grid-template-columns: 1fr;
  }
}
</style>
