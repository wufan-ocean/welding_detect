<template>
  <div class="project-detail">
    <div class="header">
      <div>
        <el-button @click="goBack">返回</el-button>
        <h2>{{ project.name }}</h2>
        <p class="description">{{ project.description }}</p>
      </div>
      <div class="header-actions" v-if="userRole === 'admin'">
        <el-button type="primary" plain size="small" @click="showAssignDialog">
          分配任务
        </el-button>
      </div>
    </div>

    <!-- 分配任务对话框 -->
    <el-dialog v-model="assignVisible" title="分配任务" width="520px" destroy-on-close>
      <div style="margin-bottom: 16px; color: #606266;">
        未分配图片：<strong>{{ unassignedCount }}</strong> 张
      </div>

      <!-- 模式切换 -->
      <el-radio-group v-model="assignMode" style="margin-bottom: 16px;">
        <el-radio-button value="auto">平均分配</el-radio-button>
        <el-radio-button value="custom">手动指定数量</el-radio-button>
      </el-radio-group>

      <!-- 标注员列表 -->
      <div v-if="annotators.length === 0" style="padding: 16px;">
        <el-empty description="暂无标注员账号，请先创建标注员" :image-size="60" />
      </div>

      <template v-else>
        <!-- 平均分配模式：勾选标注员 -->
        <div v-if="assignMode === 'auto'" style="margin-bottom: 8px; color: #909399; font-size: 13px;">
          已选 <strong>{{ selectedAnnotatorIds.length }}</strong> 人，
          每人约 <strong>{{ selectedAnnotatorIds.length > 0 ? Math.floor(unassignedCount / selectedAnnotatorIds.length) : 0 }}</strong> 张
        </div>
        <el-checkbox-group v-if="assignMode === 'auto'" v-model="selectedAnnotatorIds">
          <div v-for="u in annotators" :key="u.id" style="padding: 8px 12px; border-bottom: 1px solid #ebeef5;">
            <el-checkbox :value="u.id" :label="u.id">
              {{ u.display_name }} ({{ u.username }})
            </el-checkbox>
          </div>
        </el-checkbox-group>

        <!-- 手动模式：每行一个输入框 -->
        <div v-if="assignMode === 'custom'" style="max-height: 300px; overflow-y: auto;">
          <div v-for="u in annotators" :key="u.id" style="display: flex; align-items: center; padding: 6px 0; border-bottom: 1px solid #ebeef5;">
            <span style="flex: 1; font-size: 14px;">{{ u.display_name }} ({{ u.username }})</span>
            <el-input-number
              v-model="customCounts[u.id]"
              :min="0"
              :max="unassignedCount"
              size="small"
              style="width: 120px;"
              placeholder="0"
            />
            <span style="margin-left: 6px; font-size: 13px; color: #909399;">张</span>
          </div>
          <div style="margin-top: 8px; font-size: 13px; color: #909399;">
            合计: <strong :style="{ color: totalCustomCount > unassignedCount ? '#f56c6c' : '#303133' }">{{ totalCustomCount }}</strong>
            / {{ unassignedCount }} 张
            <span v-if="totalCustomCount > unassignedCount" style="color: #f56c6c;">&nbsp;超出可分配数量</span>
          </div>
        </div>
      </template>

      <template #footer>
        <el-button @click="assignVisible = false">取消</el-button>
        <el-button
          type="primary"
          :disabled="!canAssign"
          :loading="assigning"
          @click="doAssign"
        >
          {{ assignMode === 'auto' ? '确认平摊分配' : '确认分配' }}
        </el-button>
      </template>
    </el-dialog>

    <!-- 紧凑项目统计条 -->
    <div class="stats-bar">
      <span>图片总数：<strong>{{ images.length }}</strong></span>
      <span>已标注：<strong>{{ annotatedImages.length }}</strong></span>
      <span>未分配：<strong>{{ unassignedCount }}</strong></span>
      <span v-if="assignmentStats" v-for="a in assignmentStats.annotators" :key="a.user_id" class="annotator-stat">
        {{ a.display_name }}：<strong>{{ a.completed }}/{{ a.assigned }}</strong>
      </span>
    </div>

    <el-card class="image-main">
      <template #header>
        <div class="image-header-row">
          <span>图片列表 ({{ images.length }}张)</span>
          <div class="upload-bar" v-if="userRole === 'admin'">
            <input
              ref="fileInput"
              type="file"
              multiple
              accept="image/*"
              style="display:none"
              @change="onFilesSelected"
            />
            <input
              ref="folderInputRef"
              type="file"
              webkitdirectory
              directory
              multiple
              accept="image/*"
              style="display:none"
              @change="handleFolderSelect"
            />
            <input
              ref="videoInput"
              type="file"
              accept="video/*"
              style="display:none"
              @change="onVideoSelected"
            />
            <el-button type="primary" size="small" @click="$refs.fileInput.click()">
              上传图片
            </el-button>
            <el-button type="success" size="small" @click="$refs.folderInputRef.click()">
              选择文件夹
            </el-button>
            <el-button type="warning" size="small" @click="showVideoDialog">
              上传视频
            </el-button>
            <template v-if="pendingFiles.length > 0">
              <el-button size="small" @click="clearPending">清空列表</el-button>
              <el-button
                size="small"
                type="success"
                :loading="uploading"
                @click="startUpload"
              >
                开始上传 ({{ pendingFiles.length }}张)
              </el-button>
              <span class="pending-hint">已选择 {{ pendingFiles.length }} 张图片</span>
            </template>
          </div>
          <div v-else class="role-hint">
            <el-tag size="small" type="info">标注员 — 仅查看已分配的图片</el-tag>
          </div>
        </div>
      </template>

      <!-- 视频上传对话框 -->
      <el-dialog v-model="videoDialogVisible" title="上传视频" width="450px">
        <el-form label-width="100px">
          <el-form-item label="选择视频">
            <el-input v-model="selectedVideoName" placeholder="点击选择视频文件" readonly />
            <el-button type="primary" size="small" style="margin-top: 8px" @click="$refs.videoInput.click()">
              选择视频文件
            </el-button>
          </el-form-item>
          <el-form-item label="帧间隔(秒)">
            <el-input-number v-model="videoInterval" :min="0.5" :max="60" :step="0.5" />
            <span style="margin-left: 8px; color: #909399">
              (视频时长 ÷ 间隔 = 图片数量)
            </span>
          </el-form-item>
          <el-form-item label="预估数量">
            <span v-if="videoDuration > 0" style="color: #409eff; font-weight: bold">
              约 {{ Math.ceil(videoDuration / videoInterval) }} 张图片
            </span>
            <span v-else style="color: #909399">选择视频后显示</span>
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="videoDialogVisible = false">取消</el-button>
          <el-button type="primary" :loading="videoUploading" :disabled="!selectedVideoFile" @click="uploadVideo">
            开始提取帧
          </el-button>
        </template>
      </el-dialog>

      <div v-if="uploading" style="margin-bottom: 12px">
        <el-progress
          :percentage="uploadProgress"
          :status="uploadProgress === 100 ? 'success' : undefined"
        />
      </div>

      <div v-if="uploadResult" class="upload-result">
        <el-alert :type="uploadResult.failed > 0 ? 'warning' : 'success'" show-icon>
          <template #title>
            上传完成: 成功 {{ uploadResult.success }} 张
            <span v-if="uploadResult.failed > 0">，失败 {{ uploadResult.failed }} 张</span>
          </template>
        </el-alert>
        <div v-if="uploadResult.errors.length > 0" class="error-list">
          <ul>
            <li v-for="(err, idx) in uploadResult.errors" :key="idx">{{ err }}</li>
          </ul>
        </div>
      </div>

      <div v-if="images.length > 0">
        <div v-if="selectedIds.length > 0" class="batch-bar">
          <el-checkbox v-model="selectAll" :indeterminate="isIndeterminate" @change="toggleAll">全选</el-checkbox>
          <span>已选 {{ selectedIds.length }} 张</span>
          <el-button size="small" type="danger" @click="batchDelete">删除选中</el-button>
        </div>

        <ImageGrid
          :images="images"
          :selectedIds="selectedIds"
          @toggle-select="toggleSelect"
          @delete="deleteSingle"
          @click="selectImage"
        />

        <!-- 分页组件 -->
        <div v-if="totalPages > 1" class="pagination-wrapper">
          <el-pagination
            v-model:current-page="currentPage"
            :page-size="pageSize"
            :total="totalImages"
            :page-sizes="[50, 100, 200, 500]"
            layout="total, sizes, prev, pager, next, jumper"
            @current-change="handlePageChange"
            @size-change="handlePageSizeChange"
          />
        </div>
      </div>
      <el-empty v-else description="暂无图片，请上传" />
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, /* onUnmounted */ } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { projectAPI, uploadAPI, /* taskAPI, */ authAPI, assignmentAPI, annotationAPI } from '../api'
import ImageGrid from '../components/ImageGrid.vue'

const router = useRouter()
const route = useRoute()
const project = ref({})
const images = ref([])
// const tasks = ref([])  // 焊缝识别已禁用
// let pollTimer = null  // 焊缝识别已禁用

const pendingFiles = ref([])
const uploading = ref(false)
const uploadProgress = ref(0)
const uploadResult = ref(null)

// ========== 用户信息（从后端获取，防篡改） ==========
const userInfoFromApi = ref({})
const userRole = computed(() => userInfoFromApi.value.role || '')
const currentUserId = computed(() => userInfoFromApi.value.id || '')

// ========== 分配相关 ==========
const assignVisible = ref(false)
const assigning = ref(false)
const assignMode = ref('auto')  // 'auto' | 'custom'
const selectedAnnotatorIds = ref([])
const customCounts = reactive({})  // { annotator_id: number }
const annotators = ref([])
const assignmentStats = ref(null)

// ========== 缺陷统计 ==========
const defectStats = ref(null)

const unassignedCount = computed(() =>
  images.value.filter(img => !img.assigned_to).length
)

const totalCustomCount = computed(() =>
  Object.values(customCounts).reduce((sum, v) => sum + (v || 0), 0)
)

const canAssign = computed(() => {
  if (assignMode.value === 'auto') {
    return selectedAnnotatorIds.value.length > 0 && unassignedCount.value > 0
  }
  // custom mode: at least one with count > 0, total <= unassigned
  const total = totalCustomCount.value
  return total > 0 && total <= unassignedCount.value
})

/*
const unrecognizedImages = computed(() =>
  images.value.filter(img => !img.weld_result)
)

const recognizedUnannotated = computed(() =>
  images.value.filter(img => img.weld_result && (!img.annotation_count || img.annotation_count === 0))
)
*/

const annotatedImages = computed(() =>
  images.value.filter(img => img.annotation_count > 0)
)

const loadProject = async () => {
  try {
    const res = await projectAPI.get(route.params.id)
    project.value = res.data
  } catch (error) {
    ElMessage.error('加载项目信息失败')
  }
}

const loadImages = async () => {
  try {
    const res = await uploadAPI.listImages(route.params.id, { page: currentPage.value, page_size: pageSize.value })
    images.value = res.data.images || []
    totalImages.value = res.data.total || 0
    totalPages.value = res.data.total_pages || 0
  } catch (error) {
    console.error('加载图片失败')
  }
}

// ========== 分页相关 ==========
const currentPage = ref(1)
const pageSize = ref(50)
const totalImages = ref(0)
const totalPages = ref(0)

const handlePageChange = (page) => {
  currentPage.value = page
  loadImages()
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

const handlePageSizeChange = (size) => {
  pageSize.value = size
  currentPage.value = 1
  loadImages()
}

/*
const loadTasks = async () => {
  try {
    const res = await taskAPI.list(route.params.id)
    tasks.value = res.data.tasks || []
  } catch (error) {
    console.error('加载任务失败')
  }
}
*/

const goBack = () => {
  router.push('/projects')
}

const selectedIds = ref([])

const selectAll = computed(() =>
  images.value.length > 0 && selectedIds.value.length === images.value.length
)
const isIndeterminate = computed(() =>
  selectedIds.value.length > 0 && selectedIds.value.length < images.value.length
)

const toggleAll = (val) => {
  selectedIds.value = val ? images.value.map(i => i.id) : []
}

const toggleSelect = (id) => {
  const idx = selectedIds.value.indexOf(id)
  if (idx >= 0) {
    selectedIds.value.splice(idx, 1)
  } else {
    selectedIds.value.push(id)
  }
}

const deleteSingle = async (id) => {
  try {
    await ElMessageBox.confirm('确定删除这张图片吗？相关焊缝结果和标注也会被删除。', '确认删除', { type: 'warning' })
    let password = undefined
    if (userRole.value !== 'admin') {
      try {
        const { value } = await ElMessageBox.prompt('请输入删除密码', '身份验证', {
          inputType: 'password',
          confirmButtonText: '确认',
          cancelButtonText: '取消',
        })
        password = value
      } catch {
        return
      }
    }
    await uploadAPI.deleteImages(route.params.id, [id], password)
    ElMessage.success('已删除')
    loadImages()
    loadProject()
  } catch (e) {
    if (e !== 'cancel') ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

const batchDelete = async () => {
  if (selectedIds.value.length === 0) return
  try {
    await ElMessageBox.confirm(`确定删除选中的 ${selectedIds.value.length} 张图片吗？`, '确认批量删除', { type: 'warning' })
    let password = undefined
    if (userRole.value !== 'admin') {
      try {
        const { value } = await ElMessageBox.prompt('请输入删除密码', '身份验证', {
          inputType: 'password',
          confirmButtonText: '确认',
          cancelButtonText: '取消',
        })
        password = value
      } catch {
        return
      }
    }
    await uploadAPI.deleteImages(route.params.id, selectedIds.value, password)
    ElMessage.success(`已删除 ${selectedIds.value.length} 张图片`)
    selectedIds.value = []
    loadImages()
    loadProject()
  } catch (e) {
    if (e !== 'cancel') ElMessage.error('删除失败')
  }
}

const selectImage = (img) => {
  router.push(`/project/${route.params.id}/annotate?image=${img.id}`)
}

// ========== 分配任务 ==========
const showAssignDialog = async () => {
  try {
    const res = await authAPI.listUsers()
    annotators.value = (res.data.users || []).filter(u => u.role === 'annotator')
  } catch (e) {
    console.error('加载标注员列表失败')
  }
  selectedAnnotatorIds.value = []
  // 重置 customCounts：先删旧属性再设新值
  Object.keys(customCounts).forEach(k => delete customCounts[k])
  assignMode.value = 'auto'
  assignVisible.value = true
}

const doAssign = async () => {
  assigning.value = true
  try {
    let res
    if (assignMode.value === 'auto') {
      res = await assignmentAPI.autoAssign({
        project_id: route.params.id,
        annotator_ids: selectedAnnotatorIds.value,
      })
    } else {
      const assignments = annotators.value
        .map(u => ({ annotator_id: u.id, count: customCounts[u.id] || 0 }))
        .filter(a => a.count > 0)
      res = await assignmentAPI.customAssign({
        project_id: route.params.id,
        assignments,
      })
    }

    if (!res.data.success) {
      ElMessage.warning(res.data.message || '分配失败')
      return
    }
    const result = res.data.result || []
    const names = result.map(r => `${r.display_name}: ${r.count}张`).join('，')
    ElMessageBox.alert(
      `已分配 ${res.data.total} 张图片给 ${result.length} 位标注员：\n${names}`,
      '分配完成',
      { confirmButtonText: '知道了', type: 'success' }
    ).catch(() => {})
    assignVisible.value = false
    loadImages()
    loadAssignmentStats()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '分配失败')
  } finally {
    assigning.value = false
  }
}

const loadAssignmentStats = async () => {
  if (userRole.value !== 'admin') return
  try {
    const res = await assignmentAPI.getStats(route.params.id)
    assignmentStats.value = res.data
  } catch (e) {
    console.error('加载分配统计失败')
  }
}

const loadDefectStats = async () => {
  try {
    const res = await annotationAPI.getDefectStats(route.params.id)
    defectStats.value = res.data
  } catch (e) {
    console.error('加载缺陷统计失败')
  }
}

const exportDefectCsv = () => {
  if (!defectStats.value || !defectStats.value.defect_types.length) {
    ElMessage.warning('暂无缺陷统计数据')
    return
  }
  const rows = [
    ['缺陷类型(中文)', '缺陷类型(英文)', '数量', '占比(%)'],
    ...defectStats.value.defect_types.map(d => [
      d.defect_type_cn, d.defect_type, d.count, d.percentage,
    ]),
  ]
  // 加 BOM 让 Excel 正确识别 UTF-8 中文
  const csv = '\uFEFF' + rows.map(r => r.join(',')).join('\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `缺陷统计_${project.value.name || route.params.id}.csv`
  a.click()
  URL.revokeObjectURL(url)
  ElMessage.success('已导出 CSV 报告')
}

// ========== 标注员操作 ==========
const submitAnnotation = async (imageId) => {
  try {
    await annotationAPI.submit(route.params.id, imageId)
    ElMessage.success('已提交审核')
    loadImages()
  } catch (e) {
    ElMessage.error('提交失败')
  }
}

const onFilesSelected = (e) => {
  const selected = Array.from(e.target.files)
  pendingFiles.value = [...pendingFiles.value, ...selected]
  uploadResult.value = null
  e.target.value = ''
}

const handleFolderSelect = (e) => {
  const files = Array.from(e.target.files).filter(f => f.type.startsWith('image/'))
  if (files.length === 0) {
    ElMessage.warning('所选文件夹中没有图片文件')
    return
  }
  pendingFiles.value = [...pendingFiles.value, ...files]
  uploadResult.value = null
  ElMessage.success(`已添加 ${files.length} 张图片`)
  e.target.value = ''
}

const clearPending = () => {
  pendingFiles.value = []
  uploadResult.value = null
}

const startUpload = async () => {
  if (pendingFiles.value.length === 0) return

  uploading.value = true
  uploadProgress.value = 0
  uploadResult.value = null

  try {
    const res = await uploadAPI.uploadImages(route.params.id, pendingFiles.value)
    uploadResult.value = res.data
    uploadProgress.value = 100

    if (res.data.failed === 0) {
      ElMessage.success(`成功上传 ${res.data.success} 张图片`)
    } else {
      ElMessage.warning(`部分上传失败: ${res.data.failed}张`)
    }

    pendingFiles.value = []
    loadImages()
    loadProject()
  } catch (error) {
    ElMessage.error('上传失败')
  } finally {
    uploading.value = false
  }
}

// ========== 视频上传相关 ==========
const videoDialogVisible = ref(false)
const videoInput = ref(null)
const selectedVideoFile = ref(null)
const selectedVideoName = ref('')
const videoInterval = ref(1)
const videoDuration = ref(0)
const videoUploading = ref(false)

const showVideoDialog = () => {
  videoDialogVisible.value = true
  selectedVideoFile.value = null
  selectedVideoName.value = ''
  videoDuration.value = 0
}

const onVideoSelected = (e) => {
  const file = e.target.files[0]
  if (!file) return

  selectedVideoFile.value = file
  selectedVideoName.value = file.name

  // 获取视频时长
  const video = document.createElement('video')
  video.preload = 'metadata'
  video.onloadedmetadata = () => {
    videoDuration.value = video.duration
    URL.revokeObjectURL(video.src)
  }
  video.src = URL.createObjectURL(file)
  e.target.value = ''
}

const uploadVideo = async () => {
  if (!selectedVideoFile.value) {
    ElMessage.warning('请先选择视频文件')
    return
  }

  videoUploading.value = true

  try {
    const res = await uploadAPI.uploadVideo(route.params.id, selectedVideoFile.value, videoInterval.value)
    const data = res.data

    ElMessage.success(
      `视频处理完成！提取了 ${data.total_frames} 张图片（间隔${data.interval}，时长${data.video_duration}，FPS${data.video_fps}）`
    )

    videoDialogVisible.value = false
    selectedVideoFile.value = null
    selectedVideoName.value = ''
    videoDuration.value = 0
    loadImages()
    loadProject()
  } catch (error) {
    ElMessage.error('视频处理失败: ' + (error.response?.data?.detail || error.message))
  } finally {
    videoUploading.value = false
  }
}

/*
const startRecognition = async () => {
  try {
    const imageIds = unrecognizedImages.value.map(img => img.id)
    const res = await taskAPI.create({
      project_id: route.params.id,
      image_ids: imageIds,
      api_key: ''
    })

    ElMessage.success('任务已创建')
    loadTasks()
  } catch (error) {
    ElMessage.error('创建任务失败')
  }
}

const cancelTask = async (taskId) => {
  try {
    await taskAPI.cancel(taskId)
    ElMessage.success('任务已取消')
    loadTasks()
  } catch (error) {
    ElMessage.error('取消任务失败')
  }
}

const getStatusType = (status) => {
  const types = {
    pending: 'info',
    processing: 'warning',
    completed: 'success',
    failed: 'danger',
    cancelled: 'info'
  }
  return types[status] || 'info'
}

const getStatusText = (status) => {
  const texts = {
    pending: '等待中',
    processing: '处理中',
    completed: '已完成',
    failed: '失败',
    cancelled: '已取消'
  }
  return texts[status] || status
}
*/

const formatDate = (dateStr) => {
  if (!dateStr) return '-'
  return new Date(dateStr).toLocaleString('zh-CN')
}

/*
const pollTasks = async () => {
  await loadTasks()
  const hasActive = tasks.value.some(t => t.status === 'pending' || t.status === 'processing')
  if (hasActive) {
    await loadImages()
    await loadProject()
    pollTimer = setTimeout(pollTasks, 2000)
  } else {
    pollTimer = setTimeout(pollTasks, 10000)
  }
}
*/

onMounted(() => {
  authAPI.getMe().then(res => { userInfoFromApi.value = res.data }).catch(() => {})
  loadProject()
  loadImages()
  // loadTasks()  // 焊缝识别已禁用
  loadAssignmentStats()
  // pollTimer = setTimeout(pollTasks, 2000)  // 焊缝识别已禁用
})

/*
onUnmounted(() => {
  if (pollTimer) {
    clearTimeout(pollTimer)
  }
})
*/
</script>

<style scoped>
.project-detail {
  padding: 20px;
}

.header {
  margin-bottom: 20px;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}

.header-actions {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
}

.header h2 {
  margin: 10px 0;
}

.description {
  color: #666;
}

.stats-bar {
  display: flex;
  gap: 24px;
  flex-wrap: wrap;
  padding: 10px 16px;
  margin-bottom: 16px;
  background: #f5f7fa;
  border-radius: 6px;
  font-size: 13px;
  color: #606266;
}

.stats-bar strong {
  color: #303133;
}

.annotator-stat {
  color: #909399;
}

.annotator-stat strong {
  color: #409eff;
}

.image-main {
  margin-bottom: 20px;
}

.image-header-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.upload-bar {
  display: flex;
  align-items: center;
  gap: 8px;
}

.pending-hint {
  color: #909399;
  font-size: 12px;
}

.upload-result {
  margin: 8px 0 16px 0;
}

.error-list {
  margin-top: 8px;
  padding: 8px 12px;
  background: #fff3f3;
  border-radius: 4px;
}

.pagination-wrapper {
  display: flex;
  justify-content: center;
  padding: 16px 0;
  border-top: 1px solid #eee;
  margin-top: 16px;
}

.error-list ul {
  margin: 0;
  padding-left: 20px;
  color: #666;
  font-size: 13px;
}

.error-list li {
  margin: 3px 0;
}

.batch-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 12px;
  margin-bottom: 16px;
  background: #ecf5ff;
  border-radius: 4px;
  font-size: 13px;
}

.role-hint {
  color: #909399;
}
</style>