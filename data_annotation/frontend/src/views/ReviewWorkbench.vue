<template>
  <div class="review-workbench">
    <div class="header">
      <div>
        <el-button @click="goBack">返回</el-button>
        <h2>{{ project.name }} — 审核工作台</h2>
        <p class="description">{{ project.description }}</p>
      </div>
    </div>

    <!-- 统计条 -->
    <div class="stats-bar">
      <span>待审核：<strong>{{ reviewImages.length }}</strong></span>
      <span v-for="a in stats.annotators" :key="a.user_id" class="annotator-stat">
        {{ a.display_name }}：待审 <strong>{{ a.submitted }}</strong>
      </span>
    </div>

    <el-card class="review-main">
      <template #header>
        <div class="image-header-row">
          <span>待审核图片 ({{ reviewImages.length }}张)</span>
          <el-tag v-if="reviewImages.length === 0" type="success">全部审核完毕</el-tag>
        </div>
      </template>

      <div v-if="reviewImages.length > 0" class="review-grid">
        <div
          v-for="img in reviewImages"
          :key="img.id"
          class="review-card"
          @click="openReview(img)"
        >
          <img :src="img.original" :alt="img.filename" />
          <div class="review-card-info">
            <div class="info-row">
              <el-tag size="small" type="warning">待审核</el-tag>
              <span class="badge">{{ img.annotation_count }} 个缺陷</span>
            </div>
            <div class="info-row" v-if="img.assignee_name">
              <span class="annotator">标注人: {{ img.assignee_name }}</span>
            </div>
            <div class="info-row">
              <span class="filename">{{ img.original_name || img.filename }}</span>
            </div>
          </div>
        </div>
      </div>
      <el-empty v-else description="暂无待审核图片" :image-size="80" />
    </el-card>

    <!-- 审核历史 -->
    <el-card v-if="reviewedImages.length > 0" class="review-history" style="margin-top: 20px">
      <template #header>
        <span>已审核 ({{ reviewedImages.length }}张)</span>
      </template>
      <div class="reviewed-grid">
        <div
          v-for="img in reviewedImages"
          :key="img.id"
          class="reviewed-card"
          @click="openReview(img)"
        >
          <img :src="img.original" :alt="img.filename" />
          <div class="reviewed-card-info">
            <el-tag :type="img.status === 'approved' ? 'success' : 'danger'" size="small">
              {{ img.status === 'approved' ? '已通过' : '已驳回' }}
            </el-tag>
          </div>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { projectAPI, annotationAPI } from '../api'

const router = useRouter()
const route = useRoute()
const projectId = route.params.id
const project = ref({})
const reviewImages = ref([])
const reviewedImages = ref([])
const stats = ref({ annotators: [] })

const loadProject = async () => {
  try {
    const res = await projectAPI.get(projectId)
    project.value = res.data
  } catch (e) {
    ElMessage.error('加载项目信息失败')
  }
}

const loadReviewList = async () => {
  try {
    const res = await annotationAPI.getReviewList(projectId)
    // submitted images
    reviewImages.value = (res.data.images || []).filter(img => img.status === 'submitted')
    // also load approved/rejected for history
    const allRes = await annotationAPI.list(projectId)
    const allAnnotations = allRes.data.annotations || []
    // just use the review list data for now
  } catch (e) {
    console.error('加载审核列表失败')
  }
}

const loadReviewed = async () => {
  try {
    // Load all images and filter by approved/rejected
    const { uploadAPI } = await import('../api')
    const res = await uploadAPI.listImages(projectId)
    const allImages = res.data.images || []
    reviewedImages.value = allImages.filter(
      img => img.status === 'approved' || img.status === 'rejected'
    )
  } catch (e) {
    console.error('加载已审核列表失败')
  }
}

const loadStats = async () => {
  try {
    const res = await annotationAPI.getStats(projectId)
    stats.value = res.data || { annotators: [] }
  } catch (e) {
    console.error('加载统计失败')
  }
}

const openReview = (img) => {
  router.push(`/project/${projectId}/review/annotate?image=${img.id}`)
}

const goBack = () => {
  router.push('/projects')
}

onMounted(() => {
  loadProject()
  loadReviewList()
  loadReviewed()
  loadStats()
})
</script>

<style scoped>
.review-workbench {
  padding: 20px;
}

.header {
  display: flex;
  align-items: center;
  gap: 15px;
  margin-bottom: 20px;
}

.header h2 {
  color: #303133;
}

.description {
  color: #909399;
  font-size: 14px;
  margin-top: 4px;
}

.stats-bar {
  display: flex;
  gap: 24px;
  padding: 12px 20px;
  background: #fff;
  border-radius: 8px;
  margin-bottom: 16px;
  flex-wrap: wrap;
  border: 1px solid #e4e7ed;
}

.stats-bar span {
  font-size: 14px;
  color: #606266;
}

.stats-bar strong {
  color: #e6a23c;
}

.annotator-stat strong {
  color: #409eff;
}

.image-header-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.review-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 16px;
}

.review-card {
  border: 2px solid #e6a23c;
  border-radius: 8px;
  overflow: hidden;
  cursor: pointer;
  transition: transform 0.2s, box-shadow 0.2s;
  background: #fef8e8;
}

.review-card:hover {
  transform: translateY(-3px);
  box-shadow: 0 4px 12px rgba(230, 162, 60, 0.2);
}

.review-card img {
  width: 100%;
  height: 120px;
  object-fit: cover;
}

.review-card-info {
  padding: 8px 10px;
}

.review-card-info .info-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.review-card-info .badge {
  background: #409eff;
  color: #fff;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 10px;
}

.review-card-info .annotator {
  font-size: 12px;
  color: #606266;
}

.review-card-info .filename {
  font-size: 11px;
  color: #909399;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  display: block;
}

.reviewed-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 12px;
}

.reviewed-card {
  border-radius: 6px;
  overflow: hidden;
  cursor: pointer;
  border: 1px solid #e4e7ed;
  transition: transform 0.15s;
}

.reviewed-card:hover {
  transform: translateY(-2px);
}

.reviewed-card img {
  width: 100%;
  height: 90px;
  object-fit: cover;
  opacity: 0.7;
}

.reviewed-card-info {
  padding: 6px 8px;
  text-align: center;
}
</style>
