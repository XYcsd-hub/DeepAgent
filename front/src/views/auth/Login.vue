<template>
  <div class="login">
    <h2 class="login__title">欢迎回来</h2>
    <p class="login__sub">登录智能客服工作台，处理会话、工单与 Agent 任务</p>

    <el-alert class="login__demo" type="info" :closable="false">
      <template #title>
        <div class="login__demo-row">
          <span>演示账号：<b>admin / admin123</b></span>
          <el-button link type="primary" size="small" @click="fillDemo">一键填入</el-button>
        </div>
      </template>
    </el-alert>

    <el-form
      ref="formRef"
      :model="form"
      :rules="rules"
      size="large"
      label-position="top"
      @submit.prevent="submit"
    >
      <el-form-item label="用户名" prop="username">
        <el-input v-model="form.username" placeholder="请输入用户名" clearable :prefix-icon="User" />
      </el-form-item>
      <el-form-item label="密码" prop="password">
        <el-input
          v-model="form.password"
          type="password"
          placeholder="请输入密码"
          show-password
          :prefix-icon="Lock"
          @keyup.enter="submit"
        />
      </el-form-item>

      <div class="login__row">
        <el-checkbox v-model="remember">记住用户名</el-checkbox>
        <span class="text-muted text-small">忘记密码请联系管理员重置</span>
      </div>

      <el-button type="primary" class="login__submit" :loading="loading" @click="submit">
        登 录
      </el-button>
    </el-form>

    <div class="login__footer">
      还没有账号？<router-link to="/register">立即注册</router-link>
    </div>
  </div>
</template>

<script setup>
/** 登录页：表单校验 + 登录后拉取 /auth/me 写入 Pinia。 */
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, User } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { errorText } from '@/utils/format'

const LAST_USER_KEY = 'cs_last_username'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()

const formRef = ref(null)
const loading = ref(false)
const remember = ref(true)

const form = reactive({
  username: '',
  password: ''
})

const rules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 3, max: 64, message: '用户名长度为 3-64 个字符', trigger: 'blur' }
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 6, max: 64, message: '密码长度为 6-64 个字符', trigger: 'blur' }
  ]
}

function fillDemo() {
  form.username = 'admin'
  form.password = 'admin123'
}

async function submit() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }

  loading.value = true
  try {
    await userStore.login({ username: form.username.trim(), password: form.password })
    if (remember.value) {
      localStorage.setItem(LAST_USER_KEY, form.username.trim())
    } else {
      localStorage.removeItem(LAST_USER_KEY)
    }
    ElMessage.success(`欢迎回来，${userStore.displayName}`)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/dashboard'
    router.push(redirect)
  } catch (error) {
    ElMessage.error(errorText(error, '登录失败，请检查账号密码'))
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  const lastUser = localStorage.getItem(LAST_USER_KEY)
  if (lastUser) {
    form.username = lastUser
  }
})
</script>

<style scoped>
.login__title {
  margin: 0 0 6px;
  font-size: 24px;
  font-weight: 600;
  color: var(--cs-text);
}

.login__sub {
  margin: 0 0 20px;
  font-size: 13px;
  color: var(--cs-text-muted);
  line-height: 1.7;
}

.login__demo {
  margin-bottom: 18px;
  border-radius: 10px;
}

.login__demo-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
}

.login__row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 18px;
}

.login__submit {
  width: 100%;
  height: 44px;
  font-size: 15px;
  letter-spacing: 4px;
  border-radius: 10px;
  background: linear-gradient(135deg, #5b7bff, #3f5be0);
  border: none;
  box-shadow: 0 8px 20px rgba(79, 110, 247, 0.32);
}

.login__footer {
  margin-top: 20px;
  text-align: center;
  font-size: 13px;
  color: var(--cs-text-muted);
}
</style>
