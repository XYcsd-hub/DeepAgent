<template>
  <div class="page">
    <div class="page__head">
      <div>
        <h2 class="page__title">文档管理</h2>
        <p class="page__desc">上传知识文件或直接导入文本，支持删除已入库文档。</p>
      </div>
      <div class="page__actions">
        <el-button @click="router.push('/knowledge/retrieval')">
          <el-icon><Search /></el-icon>去检索测试
        </el-button>
      </div>
    </div>

    <DocumentUpload @uploaded="refreshDocuments" />

    <DocumentList ref="documentListRef" @changed="refreshDocuments" />
  </div>
</template>

<script setup>
/** 文档管理：上传/导入 + 文档列表。 */
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import DocumentUpload from '@/components/knowledge/DocumentUpload.vue'
import DocumentList from '@/components/knowledge/DocumentList.vue'

const router = useRouter()
const documentListRef = ref(null)

function refreshDocuments() {
  documentListRef.value?.load()
}
</script>
