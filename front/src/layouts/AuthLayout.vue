<template>
  <div class="auth-layout">
    <!-- 背景光晕 -->
    <div class="auth-layout__glow auth-layout__glow--one"></div>
    <div class="auth-layout__glow auth-layout__glow--two"></div>

    <!-- 左侧品牌区 -->
    <section class="auth-brand">
      <div class="auth-brand__logo">
        <img src="/logo.svg" alt="系统 Logo" />
        <div>
          <h2>智服 · 工单台</h2>
          <p>Deep Agent + Agent Harness</p>
        </div>
      </div>

      <h1 class="auth-brand__title">
        让每一次客服对话<br />
        都有 Agent 兜底
      </h1>
      <p class="auth-brand__desc">
        智能体自动规划、调用工具、检索知识库，高风险动作转人工审批，
        全链路事件可追溯。客服坐席只需专注真正需要人的地方。
      </p>

      <img
        class="auth-brand__illustration"
        src="@/assets/images/login-illustration.svg"
        alt="智能客服工作台插画"
      />

      <ul class="auth-brand__points">
        <li><span class="dot"></span>工单 / 退款 / 物流全流程闭环</li>
        <li><span class="dot"></span>SSE 流式输出，思考过程可见</li>
        <li><span class="dot"></span>人工审批与权限策略双保险</li>
      </ul>
    </section>

    <!-- 右侧表单卡片 -->
    <section class="auth-panel">
      <div class="auth-panel__card">
        <router-view />
      </div>
      <p class="auth-panel__footer">
        © 2026 智能客服与工单处理系统 · Agent Harness 工作台
      </p>
    </section>
  </div>
</template>

<script setup>
/** 认证页布局：左侧品牌插画（渐变深色背景）+ 右侧登录/注册卡片。 */
</script>

<style scoped>
.auth-layout {
  position: relative;
  display: flex;
  min-height: 100vh;
  background: radial-gradient(circle at 18% 18%, #26386b 0%, #111a2e 55%, #0b1220 100%);
  overflow: hidden;
}

.auth-layout__glow {
  position: absolute;
  border-radius: 50%;
  filter: blur(90px);
  opacity: 0.5;
  pointer-events: none;
}

.auth-layout__glow--one {
  width: 460px;
  height: 460px;
  left: -120px;
  top: -100px;
  background: rgba(79, 110, 247, 0.55);
}

.auth-layout__glow--two {
  width: 520px;
  height: 520px;
  right: -160px;
  bottom: -200px;
  background: rgba(96, 208, 255, 0.22);
}

.auth-brand {
  position: relative;
  z-index: 1;
  flex: 1.15;
  padding: 56px 64px;
  display: flex;
  flex-direction: column;
  color: #ffffff;
  justify-content: center;
  max-width: 720px;
}

.auth-brand__logo {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 40px;
}

.auth-brand__logo img {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  box-shadow: 0 8px 24px rgba(79, 110, 247, 0.45);
}

.auth-brand__logo h2 {
  margin: 0;
  font-size: 18px;
  letter-spacing: 1px;
}

.auth-brand__logo p {
  margin: 2px 0 0;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.55);
  letter-spacing: 1.5px;
}

.auth-brand__title {
  font-size: 34px;
  line-height: 1.35;
  margin: 0 0 18px;
  font-weight: 600;
  letter-spacing: 1px;
}

.auth-brand__desc {
  margin: 0 0 20px;
  max-width: 460px;
  font-size: 14px;
  line-height: 1.9;
  color: rgba(255, 255, 255, 0.68);
}

.auth-brand__illustration {
  width: 100%;
  max-width: 400px;
  margin: 6px 0 24px;
  align-self: flex-start;
}

.auth-brand__points {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 10px 26px;
  font-size: 13px;
  color: rgba(255, 255, 255, 0.72);
}

.auth-brand__points li {
  display: flex;
  align-items: center;
}

.auth-panel {
  position: relative;
  z-index: 1;
  flex: 0.85;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 52px;
}

.auth-panel__card {
  width: 100%;
  max-width: 420px;
  background: #ffffff;
  border-radius: 18px;
  box-shadow: 0 24px 60px rgba(6, 12, 26, 0.45);
  padding: 36px 34px 30px;
}

.auth-panel__footer {
  margin: 22px 0 0;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.4);
}

@media (max-width: 1024px) {
  .auth-brand {
    display: none;
  }

  .auth-panel {
    flex: 1;
    padding: 24px;
  }
}
</style>
