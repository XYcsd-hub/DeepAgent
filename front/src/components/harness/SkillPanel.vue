<template>
  <div class="panel card">
    <div class="card__head">
      <div class="card__title">
        技能管理
        <el-tag size="small" type="info" round>{{ skills.length }} 个技能</el-tag>
      </div>
      <div class="flex-center">
        <el-button size="small" :loading="reloading" @click="reload">
          <el-icon><RefreshRight /></el-icon>重新加载技能
        </el-button>
        <el-button text size="small" :loading="loading" @click="refresh">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="card__body">
      <div v-if="skills.length" class="skill-grid">
        <div v-for="skill in skills" :key="skill.name" class="skill-card">
          <div class="skill-card__head">
            <div class="skill-card__icon">
              <el-icon><MagicStick /></el-icon>
            </div>
            <div class="skill-card__title">
              <span class="mono">{{ skill.name }}</span>
              <span class="text-muted text-small">{{ skill.metadata?.version || '内置技能' }}</span>
            </div>
          </div>

          <p class="skill-card__desc">{{ skill.description || '暂无描述' }}</p>

          <div class="skill-card__meta">
            <el-tag
              v-for="keyword in keywordsOf(skill)"
              :key="keyword"
              size="small"
              type="primary"
              effect="plain"
              round
            >
              {{ keyword }}
            </el-tag>
          </div>

          <div class="skill-card__actions">
            <el-button text size="small" @click="showContent(skill)">
              <el-icon><Document /></el-icon>查看 SKILL.md
            </el-button>
          </div>
        </div>
      </div>

      <el-empty v-else :description="error || '暂无技能（app/skills/builtin 下没有 SKILL.md）'" :image-size="80" />
    </div>

    <el-dialog v-model="dialogVisible" :title="`技能内容 · ${activeSkill?.name || ''}`" width="680px">
      <pre class="pre-box mono skill-content">{{ activeSkill?.content || '该技能未返回正文内容' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup>
/** Harness 技能面板：技能卡片、关键词与 SKILL.md 内容查看。 */
import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { ElMessage } from 'element-plus'
import { useHarnessStore } from '@/stores/harness'
import * as skillApi from '@/api/skill'
import { errorText, pickItems } from '@/utils/format'

const store = useHarnessStore()
const { skills: data } = storeToRefs(store)

const loading = computed(() => Boolean(store.loading.skills))
const error = computed(() => store.errors.skills)
const reloading = ref(false)
const dialogVisible = ref(false)
const activeSkill = ref(null)

const skills = computed(() => {
  const value = data.value
  if (!value) return []
  const list = pickItems(value)
  if (list.length) return list
  if (Array.isArray(value.skills)) return value.skills
  if (value.skills && typeof value.skills === 'object') return Object.values(value.skills)
  return []
})

function keywordsOf(skill) {
  const keywords = skill?.metadata?.keywords || skill?.keywords || []
  if (Array.isArray(keywords)) return keywords.slice(0, 6)
  if (typeof keywords === 'string') return keywords.split(/[,，\s]+/).filter(Boolean).slice(0, 6)
  return []
}

function showContent(skill) {
  activeSkill.value = skill
  dialogVisible.value = true
}

async function refresh() {
  await store.load('skills')
}

async function reload() {
  reloading.value = true
  try {
    await skillApi.reloadSkills()
    ElMessage.success('技能目录已重新加载')
    await refresh()
  } catch (err) {
    ElMessage.error(errorText(err, '技能重载失败'))
  } finally {
    reloading.value = false
  }
}

onMounted(refresh)
</script>

<style scoped>
.skill-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 14px;
}

.skill-card {
  border: 1px solid var(--cs-border);
  border-radius: var(--cs-radius-sm);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition: box-shadow 0.16s ease;
}

.skill-card:hover {
  box-shadow: var(--cs-shadow-hover);
}

.skill-card__head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.skill-card__icon {
  width: 32px;
  height: 32px;
  border-radius: 9px;
  background: var(--cs-primary-soft);
  color: var(--cs-primary);
  display: flex;
  align-items: center;
  justify-content: center;
}

.skill-card__title {
  display: flex;
  flex-direction: column;
  font-size: 13px;
  font-weight: 600;
  color: var(--cs-text);
}

.skill-card__desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--cs-text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.skill-card__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.skill-card__actions {
  margin-top: auto;
}

.skill-content {
  max-height: 460px;
}
</style>
