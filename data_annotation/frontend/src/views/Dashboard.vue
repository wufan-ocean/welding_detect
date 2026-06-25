<template>
  <div class="dashboard">
    <div class="page-header">
      <el-button @click="goBack">返回项目列表</el-button>
      <h2>数据看板</h2>
    </div>

    <!-- 全局汇总 -->
    <div class="summary-cards">
      <el-card class="summary-item">
        <div class="summary-num">{{ summary.projects }}</div>
        <div class="summary-label">活跃项目</div>
      </el-card>
      <el-card class="summary-item">
        <div class="summary-num">{{ summary.total_images }}</div>
        <div class="summary-label">图片总数</div>
      </el-card>
      <el-card class="summary-item">
        <div class="summary-num">{{ summary.total_annotated }}</div>
        <div class="summary-label">已标注</div>
      </el-card>
      <el-card class="summary-item">
        <div class="summary-num">{{ summary.total_submitted }}</div>
        <div class="summary-label">待审核</div>
      </el-card>
      <el-card class="summary-item">
        <div class="summary-num">{{ summary.total_approved }}</div>
        <div class="summary-label">已审核通过</div>
      </el-card>
      <el-card class="summary-item">
        <div class="summary-num">{{ summary.completion_rate }}%</div>
        <div class="summary-label">完成率</div>
      </el-card>
      <el-card class="summary-item defect-total-card">
        <div class="summary-num defect-total-num">
          {{ globalDefectStats.total_defects }}
        </div>
        <div class="summary-label">总缺陷数</div>
      </el-card>
    </div>

    <!-- 全局缺陷统计 -->
    <el-card class="global-defect-card" v-if="globalDefectStats.total_defects > 0">
      <template #header>
        <div class="defect-card-header">
          <span>全局缺陷类型统计（共 {{ globalDefectStats.total_defects }} 个）</span>
          <el-button size="small" @click="exportDefectCsv(globalDefectStats, '全局')">导出 CSV</el-button>
        </div>
      </template>
      <el-table :data="globalDefectStats.defect_types" size="small" stripe>
        <el-table-column prop="defect_type_cn" label="缺陷类型" min-width="120" />
        <el-table-column label="数量" width="100" sortable :sort-by="(row) => row.count">
          <template #default="{ row }">
            <strong>{{ row.count }}</strong>
          </template>
        </el-table-column>
        <el-table-column label="占比" min-width="200">
          <template #default="{ row }">
            <el-progress :percentage="row.percentage" :stroke-width="14" />
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 项目详情 -->
    <div v-if="projects.length === 0" style="text-align: center; padding: 40px; color: #909399;">
      暂无项目数据
    </div>

    <div v-for="project in projects" :key="project.project_id" class="project-section">
      <el-card>
        <template #header>
          <div class="project-header">
            <span class="project-name">{{ project.name }}</span>
            <span class="project-meta">创建于 {{ formatDate(project.created_at) }}</span>
          </div>
        </template>

        <div class="project-stats-row">
          <div class="project-stat">
            <span class="label">图片总数</span>
            <strong>{{ project.image_total }}</strong>
          </div>
          <div class="project-stat">
            <span class="label">已标注</span>
            <strong>{{ project.annotated }}</strong>
          </div>
          <div class="project-stat">
            <span class="label">待审核</span>
            <strong>{{ project.submitted }}</strong>
          </div>
          <div class="project-stat">
            <span class="label">已审核</span>
            <strong>{{ project.approved }}</strong>
          </div>
          <div class="project-stat">
            <span class="label">未分配</span>
            <strong style="color: #e6a23c">{{ project.unassigned }}</strong>
          </div>
        </div>

        <el-progress
          v-if="project.image_total > 0"
          :percentage="Math.round(project.annotated / project.image_total * 100)"
          :status="project.annotated === project.image_total ? 'success' : undefined"
          style="margin: 12px 0"
        />

        <!-- 标注员明细 -->
        <div v-if="project.annotators && project.annotators.length > 0">
          <el-divider style="margin: 12px 0" />
          <div style="font-size: 13px; color: #606266; margin-bottom: 8px;">标注员进度</div>
          <el-table :data="project.annotators" size="small">
            <el-table-column prop="display_name" label="标注员" width="120" />
            <el-table-column label="进度" min-width="200">
              <template #default="{ row }">
                <div style="display: flex; align-items: center; gap: 8px;">
                  <el-progress
                    :percentage="row.assigned ? Math.round(row.completed / row.assigned * 100) : 0"
                    :status="row.completed === row.assigned ? 'success' : undefined"
                    style="flex: 1;"
                  />
                  <span style="font-size: 12px; color: #909399; white-space: nowrap;">
                    {{ row.completed }}/{{ row.assigned }}
                    <template v-if="row.submitted > 0">
                      ({{ row.submitted }}待审)
                    </template>
                  </span>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <!-- 缺陷统计（折叠面板，默认收起） -->
        <el-collapse v-if="project.defect_stats && project.defect_stats.total_defects > 0">
          <el-collapse-item>
            <template #title>
              <span style="font-size: 13px; color: #606266;">
                缺陷类型统计（{{ project.defect_stats.total_defects }} 个）
              </span>
            </template>
            <el-button size="small" style="margin-bottom: 8px;"
              @click="exportDefectCsv(project.defect_stats, project.name)">
              导出 CSV
            </el-button>
            <el-table :data="project.defect_stats.defect_types" size="small" stripe>
              <el-table-column prop="defect_type_cn" label="缺陷类型" min-width="120" />
              <el-table-column label="数量" width="80">
                <template #default="{ row }">
                  <strong>{{ row.count }}</strong>
                </template>
              </el-table-column>
              <el-table-column label="占比" min-width="180">
                <template #default="{ row }">
                  <el-progress :percentage="row.percentage" :stroke-width="12" />
                </template>
              </el-table-column>
            </el-table>
          </el-collapse-item>
        </el-collapse>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { dashboardAPI } from '../api'

const router = useRouter()
const goBack = () => {
  router.push('/projects')
}

const summary = ref({
  projects: 0,
  total_images: 0,
  total_annotated: 0,
  total_submitted: 0,
  total_approved: 0,
  completion_rate: 0,
})
const projects = ref([])
const globalDefectStats = ref({ total_defects: 0, defect_types: [] })

const loadDashboard = async () => {
  try {
    const res = await dashboardAPI.get()
    summary.value = res.data.summary
    projects.value = res.data.projects || []
    globalDefectStats.value = res.data.global_defect_stats || { total_defects: 0, defect_types: [] }
  } catch (e) {
    ElMessage.error('加载看板数据失败')
  }
}

const exportDefectCsv = (stat, scopeName) => {
  if (!stat || !stat.defect_types || !stat.defect_types.length) {
    ElMessage.warning('暂无缺陷统计数据')
    return
  }
  const rows = [
    ['缺陷类型(中文)', '缺陷类型(英文)', '数量', '占比(%)'],
    ...stat.defect_types.map(d => [
      d.defect_type_cn, d.defect_type, d.count, d.percentage,
    ]),
  ]
  // 加 BOM 让 Excel 正确识别 UTF-8 中文
  const csv = '\uFEFF' + rows.map(r => r.join(',')).join('\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  const safeName = (scopeName || '缺陷统计').replace(/[\\/:*?"<>|]/g, '_')
  a.download = `缺陷统计_${safeName}.csv`
  a.click()
  URL.revokeObjectURL(url)
  ElMessage.success('已导出 CSV 报告')
}

const formatDate = (dateStr) => {
  if (!dateStr) return '-'
  return new Date(dateStr).toLocaleString('zh-CN')
}

onMounted(loadDashboard)
</script>

<style scoped>
.dashboard {
  padding: 20px;
}

.page-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 20px;
}

.page-header h2 {
  margin: 0;
  font-size: 20px;
  color: #303133;
}

.summary-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}

.summary-item {
  text-align: center;
}

.summary-item :deep(.el-card__body) {
  padding: 20px 16px;
}

.summary-num {
  font-size: 28px;
  font-weight: 700;
  color: #409eff;
}

.summary-label {
  font-size: 13px;
  color: #909399;
  margin-top: 4px;
}

.project-section {
  margin-bottom: 20px;
}

.project-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.project-name {
  font-weight: 600;
  font-size: 15px;
}

.project-meta {
  font-size: 12px;
  color: #909399;
}

.project-stats-row {
  display: flex;
  gap: 24px;
  margin-bottom: 4px;
}

.project-stat {
  display: flex;
  align-items: center;
  gap: 6px;
}

.project-stat .label {
  font-size: 13px;
  color: #909399;
}

.project-stat strong {
  font-size: 16px;
}

.defect-total-card {
  border-color: #f56c6c;
}

.defect-total-num {
  color: #f56c6c !important;
}

.global-defect-card {
  margin-bottom: 20px;
}

.defect-card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
</style>
