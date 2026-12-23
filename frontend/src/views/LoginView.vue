<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { FormInstance, FormRules } from 'element-plus'
import { Lock, User } from '@element-plus/icons-vue'
import { useAuthStore } from '../stores/auth'
import { getErrorMessage } from '../utils/errors'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const formRef = ref<FormInstance>()
const loading = ref(false)
const errorMessage = ref('')
const form = reactive({ username: '', password: '' })

const rules: FormRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function submit() {
  if (loading.value) return
  errorMessage.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  try {
    await auth.login(form.username, form.password)
    const requested = typeof route.query.redirect === 'string' ? route.query.redirect : ''
    const target = requested.startsWith('/') && !requested.startsWith('//') ? requested : '/dashboard'
    await router.replace(target)
  } catch (error) {
    errorMessage.value = getErrorMessage(error, '登录失败，请检查用户名和密码')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main class="login-page">
    <section class="login-context" aria-labelledby="product-name">
      <div class="login-brand">
        <span class="login-brand__mark" aria-hidden="true">原</span>
        <div>
          <strong id="product-name">原料台账系统</strong>
          <span>RAW MATERIAL LEDGER</span>
        </div>
      </div>

      <div class="login-context__body">
        <span class="login-kicker">单工厂 · 单仓库 · 批次追溯</span>
        <h1>每一包原料，<br />都有清晰去向。</h1>
        <p>围绕原料、入库批次和包装单元记录真实业务，确保入库、取样和库存余量可核对。</p>
        <dl class="login-facts">
          <div>
            <dt>管理粒度</dt>
            <dd>原料 / 批次 / 包装</dd>
          </div>
          <div>
            <dt>数量精度</dt>
            <dd class="numeric">原料 kg · 0.001 / 包材 pc · 整数</dd>
          </div>
          <div>
            <dt>过账保护</dt>
            <dd>服务端校验 · 防重复提交</dd>
          </div>
        </dl>
      </div>

      <p class="login-context__footer">请在工厂授权网络内使用本人账号登录</p>
    </section>

    <section class="login-form-section" aria-labelledby="login-title">
      <div class="login-form-wrap">
        <div class="login-form-heading">
          <span>账号认证</span>
          <h2 id="login-title">登录工作台</h2>
          <p>使用系统分配的账号与密码继续</p>
        </div>

        <el-alert
          v-if="errorMessage"
          class="login-error"
          type="error"
          :title="errorMessage"
          show-icon
          :closable="false"
        />

        <el-form
          ref="formRef"
          :model="form"
          :rules="rules"
          label-position="top"
          size="large"
          @submit.prevent="submit"
        >
          <el-form-item label="用户名" prop="username">
            <el-input
              v-model="form.username"
              :prefix-icon="User"
              autocomplete="username"
              placeholder="请输入用户名"
              :disabled="loading"
              autofocus
            />
          </el-form-item>
          <el-form-item label="密码" prop="password">
            <el-input
              v-model="form.password"
              :prefix-icon="Lock"
              type="password"
              autocomplete="current-password"
              placeholder="请输入密码"
              show-password
              :disabled="loading"
              @keyup.enter="submit"
            />
          </el-form-item>
          <el-button
            class="login-submit"
            type="primary"
            size="large"
            native-type="submit"
            :loading="loading"
            :disabled="loading"
          >
            {{ loading ? '正在验证账号…' : '登录' }}
          </el-button>
        </el-form>

        <div class="login-security-note">
          <span aria-hidden="true"></span>
          <p>登录状态保存在当前浏览器。离开工位前请退出账号，不要共享密码。</p>
        </div>
      </div>
    </section>
  </main>
</template>

<style scoped>
.login-page {
  display: grid;
  grid-template-columns: minmax(400px, 0.95fr) minmax(480px, 1.05fr);
  min-height: 100vh;
  background: #fff;
}

.login-context {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 32px 48px;
  border-right: 1px solid var(--border-color);
  background: var(--surface-muted);
}

.login-brand {
  display: flex;
  align-items: center;
  gap: 12px;
}

.login-brand__mark {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 4px;
  background: var(--color-primary);
  color: #fff;
  font-size: 20px;
  font-weight: 700;
}

.login-brand strong,
.login-brand span {
  display: block;
}

.login-brand strong {
  color: var(--text-strong);
  font-size: 17px;
}

.login-brand div > span {
  margin-top: 2px;
  color: var(--text-muted);
  font-size: 10px;
  letter-spacing: 0.13em;
}

.login-context__body {
  width: 100%;
  max-width: 560px;
  margin: auto 0;
  padding: 48px 0;
}

.login-kicker {
  display: inline-block;
  padding-bottom: 8px;
  border-bottom: 2px solid var(--color-primary);
  color: var(--color-primary-dark);
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.06em;
}

.login-context h1 {
  margin: 24px 0 16px;
  color: var(--text-strong);
  font-size: clamp(36px, 4vw, 52px);
  font-weight: 650;
  line-height: 1.25;
  letter-spacing: -0.045em;
}

.login-context__body > p {
  max-width: 480px;
  margin: 0;
  color: var(--text-muted);
  font-size: 15px;
  line-height: 1.9;
}

.login-facts {
  margin: 32px 0 0;
  border-top: 1px solid var(--border-strong);
}

.login-facts > div {
  display: grid;
  grid-template-columns: 96px 1fr;
  gap: 16px;
  padding: 12px 0;
  border-bottom: 1px solid var(--border-color);
}

.login-facts dt {
  color: var(--text-muted);
}

.login-facts dd {
  margin: 0;
  color: var(--text-strong);
  font-weight: 600;
}

.login-context__footer {
  margin: 0;
  color: var(--text-muted);
  font-size: 12px;
}

.login-form-section {
  display: grid;
  place-items: center;
  padding: 48px 32px;
}

.login-form-wrap {
  width: 100%;
  max-width: 400px;
}

.login-form-heading > span {
  color: var(--color-primary);
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.08em;
}

.login-form-heading h2 {
  margin: 8px 0 4px;
  color: var(--text-strong);
  font-size: 28px;
  font-weight: 650;
  letter-spacing: -0.02em;
}

.login-form-heading p {
  margin: 0 0 32px;
  color: var(--text-muted);
}

.login-error {
  margin-bottom: 16px;
}

.login-submit {
  width: 100%;
  margin-top: 8px;
}

.login-security-note {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid var(--border-color);
  color: var(--text-muted);
  font-size: 12px;
}

.login-security-note > span {
  width: 6px;
  height: 6px;
  flex: 0 0 6px;
  margin-top: 7px;
  border-radius: 50%;
  background: var(--color-primary);
}

.login-security-note p {
  margin: 0;
}

@media (max-width: 900px) {
  .login-page {
    grid-template-columns: minmax(0, 1fr);
  }

  .login-context {
    padding: 24px;
    border-right: 0;
    border-bottom: 1px solid var(--border-color);
  }

  .login-context__body {
    padding: 32px 0 8px;
  }

  .login-context h1 {
    margin: 16px 0 8px;
    font-size: 30px;
  }

  .login-context h1 br {
    display: none;
  }

  .login-facts,
  .login-context__footer {
    display: none;
  }

  .login-form-section {
    padding: 32px 24px 48px;
  }
}

@media (max-width: 480px) {
  .login-context {
    padding: 20px;
  }

  .login-context__body > p {
    font-size: 13px;
  }

  .login-form-section {
    padding: 28px 20px 40px;
  }
}
</style>
