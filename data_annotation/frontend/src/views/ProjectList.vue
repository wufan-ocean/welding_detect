<template>
  <div class="project-list">
    <div class="header">
      <h1>数据标注平台</h1>
      <el-button type="primary" @click="showCreateDialog = true">创建项目</el-button>
    </div>

    <el-dialog v-model="showCreateDialog" title="创建新项目" width="500px">
      <el-form :model="newProject" label-width="80px">
        <el-form-item label="项目名称">
          <el-input v-model="newProject.name" placeholder="请输入项目名称" />
        </el-form-item>
        <el-form-item label="项目描述">
          <el-input
            v-model="newProject.description"
            type="textarea"
            :rows="3"
            placeholder="请输入项目描述"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreateDialog = false">取消</el-button>
        <el-button type="primary" @click="createProject">创建</el-button>
      </template>
    </el-dialog>

    <div class="project-grid">
      <el-card
        v-for="project in projects"
        :key="project.id"
        class="project-card"
        @click="goToProject(project.id)"
      >
        <template #header>
          <div class="card-header">
            <span>{{ project.name }}</span>
            <el-button link type="primary" @click.stop="deleteProject(project.id)">
              删除
            </el-button>
          </div>
        </template>
        <div class="project-info">
          <p>描述: {{ project.description || '暂无描述' }}</p>
          <p>图片数量: {{ project.image_count }}</p>
          <div v-if="project.db_image_count > 0" class="progress-row">
            <span>标注进度: {{ project.annotated_count }}/{{ project.db_image_count }}</span>
            <el-progress
              :percentage="Math.round(project.annotated_count / project.db_image_count * 100)"
              :status="project.annotated_count === project.db_image_count ? 'success' : undefined"
              :stroke-width="8"
            />
          </div>
          <p>已处理: {{ project.processed_count }}</p>
          <p>创建时间: {{ formatDate(project.created_at) }}</p>
        </div>
      </el-card>

      <el-empty v-if="projects.length === 0" description="暂无项目" />
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { projectAPI } from '../api'

const router = useRouter()
const projects = ref([])
const showCreateDialog = ref(false)
const newProject = ref({
  name: '',
  description: ''
})

const loadProjects = async () => {
  try {
    const res = await projectAPI.list()
    projects.value = res.data.projects || []
  } catch (error) {
    ElMessage.error('加载项目列表失败')
  }
}

const createProject = async () => {
  if (!newProject.value.name) {
    ElMessage.warning('请输入项目名称')
    return
  }

  try {
    await projectAPI.create(newProject.value)
    ElMessage.success('项目创建成功')
    showCreateDialog.value = false
    newProject.value = { name: '', description: '' }
    loadProjects()
  } catch (error) {
    ElMessage.error('创建项目失败')
  }
}

const deleteProject = async (id) => {
  try {
    const user = JSON.parse(localStorage.getItem('user') || '{}')

    // 管理员账号：双重确认
    if (user.role === 'admin') {
      await ElMessageBox.confirm(
        '当前为管理员账号，点击删除将会使数据永久丢失，确认删除吗？',
        '危险操作警告',
        { type: 'warning', confirmButtonText: '确认删除' }
      )

      // 第二重：输入密码
      const { value: password } = await ElMessageBox.prompt(
        '请输入删除密码以确认操作',
        '密码验证',
        { confirmButtonText: '确认删除', cancelButtonText: '取消', inputType: 'password' }
      )

      if (!password) {
        ElMessage.warning('密码不能为空')
        return
      }

      await projectAPI.delete(id, password)
    } else {
      // 普通账号：只需密码验证
      const { value: password } = await ElMessageBox.prompt(
        '请输入删除密码',
        '密码验证',
        { confirmButtonText: '确认删除', cancelButtonText: '取消', inputType: 'password' }
      )

      if (!password) {
        ElMessage.warning('密码不能为空')
        return
      }

      await projectAPI.delete(id, password)
    }

    ElMessage.success('项目已删除')
    loadProjects()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') {
      ElMessage.error('删除失败：' + (error?.response?.data?.detail || error.message || '未知错误'))
    }
  }
}

const goToProject = (id) => {
  const user = JSON.parse(localStorage.getItem('user') || '{}')
  if (user.role === 'reviewer') {
    router.push(`/project/${id}/review`)
  } else {
    router.push(`/project/${id}`)
  }
}

const formatDate = (dateStr) => {
  if (!dateStr) return '-'
  return new Date(dateStr).toLocaleString('zh-CN')
}

onMounted(() => {
  loadProjects()
})
</script>

<style scoped>
.project-list {
  padding: 20px;
}

.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}

.header h1 {
  font-size: 24px;
  color: #333;
}

.project-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 20px;
}

.project-card {
  cursor: pointer;
  transition: transform 0.2s;
}

.project-card:hover {
  transform: translateY(-5px);
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.project-info p {
  margin: 8px 0;
  color: #666;
  font-size: 14px;
}

.progress-row {
  margin: 8px 0;
}

.progress-row span {
  color: #666;
  font-size: 13px;
  display: block;
  margin-bottom: 4px;
}
</style>
