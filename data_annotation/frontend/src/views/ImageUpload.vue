<template>
  <div class="upload-page">
    <div class="header">
      <el-button @click="goBack">返回</el-button>
      <h2>上传图片 - {{ projectName }}</h2>
    </div>

    <el-card>
      <template #header>批量上传图片</template>

      <div style="display: flex; gap: 10px; align-items: center; flex-wrap: wrap;">
        <el-upload
          ref="uploadRef"
          :auto-upload="false"
          :on-change="handleFileChange"
          :on-remove="handleFileRemove"
          :file-list="fileList"
          multiple
          accept="image/*"
          :limit="100"
        >
          <el-button type="primary">选择图片</el-button>
        </el-upload>

        <el-button type="success" @click="triggerFolderSelect">选择文件夹</el-button>
        <input
          ref="folderInputRef"
          type="file"
          webkitdirectory
          directory
          multiple
          accept="image/*"
          style="display: none"
          @change="handleFolderSelect"
        />

        <span style="color: #999; font-size: 13px;">支持 jpg、png、bmp 格式，单次最多100张图片</span>
      </div>

      <div class="upload-actions">
        <el-button @click="fileList = []">清空列表</el-button>
        <el-button
          type="success"
          :loading="uploading"
          :disabled="fileList.length === 0"
          @click="startUpload"
        >
          开始上传 ({{ fileList.length }}张)
        </el-button>
      </div>

      <el-progress
        v-if="uploading"
        :percentage="uploadProgress"
        :status="uploadProgress === 100 ? 'success' : undefined"
        style="margin-top: 20px"
      />

      <div v-if="uploadResult" class="upload-result">
        <el-alert :type="uploadResult.failed > 0 ? 'warning' : 'success'" show-icon>
          <template #title>
            上传完成: 成功 {{ uploadResult.success }} 张
            <span v-if="uploadResult.failed > 0">，失败 {{ uploadResult.failed }} 张</span>
          </template>
        </el-alert>

        <div v-if="uploadResult.errors.length > 0" class="error-list">
          <h4>失败文件:</h4>
          <ul>
            <li v-for="(err, idx) in uploadResult.errors" :key="idx">{{ err }}</li>
          </ul>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { projectAPI, uploadAPI } from '../api'

const router = useRouter()
const route = useRoute()

const uploadRef = ref(null)
const folderInputRef = ref(null)
const fileList = ref([])
const uploading = ref(false)
const uploadProgress = ref(0)
const uploadResult = ref(null)
const projectName = ref('')

const projectId = route.params.id

const loadProject = async () => {
  try {
    const res = await projectAPI.get(projectId)
    projectName.value = res.data.name
  } catch (error) {
    projectName.value = '未知项目'
  }
}

const handleFileChange = (file, files) => {
  fileList.value = files
}

const handleFileRemove = (file, files) => {
  fileList.value = files
}

const triggerFolderSelect = () => {
  folderInputRef.value.click()
}

const handleFolderSelect = (e) => {
  const files = Array.from(e.target.files).filter(f => f.type.startsWith('image/'))
  if (files.length === 0) {
    ElMessage.warning('所选文件夹中没有图片文件')
    return
  }
  const newFiles = files.map(f => ({
    name: f.name,
    raw: f,
    size: f.size,
    uid: Date.now() + Math.random()
  }))
  fileList.value = [...fileList.value, ...newFiles].slice(0, 100)
  ElMessage.success(`已添加 ${Math.min(files.length, 100)} 张图片`)
  e.target.value = ''
}

const startUpload = async () => {
  if (fileList.value.length === 0) {
    ElMessage.warning('请选择要上传的图片')
    return
  }

  uploading.value = true
  uploadProgress.value = 0
  uploadResult.value = null

  try {
    const files = fileList.value.map(f => f.raw)
    const res = await uploadAPI.uploadImages(projectId, files)

    uploadResult.value = res.data
    uploadProgress.value = 100

    if (res.data.failed === 0) {
      ElMessage.success('上传成功！')
    } else {
      ElMessage.warning(`部分上传失败: ${res.data.failed}张`)
    }

    fileList.value = []
  } catch (error) {
    ElMessage.error('上传失败: ' + (error.message || '未知错误'))
  } finally {
    uploading.value = false
  }
}

const goBack = () => {
  router.push(`/project/${projectId}`)
}

loadProject()
</script>

<style scoped>
.upload-page {
  padding: 20px;
}

.header {
  display: flex;
  align-items: center;
  gap: 15px;
  margin-bottom: 20px;
}

.upload-actions {
  margin-top: 20px;
  display: flex;
  gap: 10px;
}

.upload-result {
  margin-top: 20px;
}

.error-list {
  margin-top: 15px;
  padding: 10px;
  background: #fff3f3;
  border-radius: 4px;
}

.error-list h4 {
  color: #f56c6c;
  margin-bottom: 10px;
}

.error-list ul {
  margin: 0;
  padding-left: 20px;
  color: #666;
}

.error-list li {
  margin: 5px 0;
}
</style>
