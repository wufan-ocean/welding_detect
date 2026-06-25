<template>
  <div id="app">
    <el-config-provider>
      <template v-if="isLoggedIn">
        <div class="app-layout">
          <header class="app-header">
            <div class="header-left">
              <h1 @click="$router.push('/projects')">焊缝缺陷数据标注平台</h1>
              <span class="role-tag">
                <el-tag v-if="userRole === 'admin'" type="danger" size="small">管理员</el-tag>
                <el-tag v-else-if="userRole === 'reviewer'" type="warning" size="small">审核员</el-tag>
                <el-tag v-else type="info" size="small">标注员</el-tag>
              </span>
            </div>
            <div class="header-right">
              <el-button v-if="userRole === 'admin'" text size="small" @click="$router.push('/dashboard')">
                数据看板
              </el-button>
              <el-button v-if="userRole === 'admin'" text size="small" @click="userDialogVisible = true; loadUsers()">
                用户管理
              </el-button>
              <el-button v-if="userRole === 'reviewer'" text size="small" @click="$router.push('/projects')">
                审核任务
              </el-button>
              <span class="user-name">{{ userName }}</span>
              <el-button text @click="handleLogout">退出</el-button>
            </div>
          </header>
          <main class="app-main">
            <router-view />
          </main>
        </div>

        <!-- 用户管理对话框（顶层） -->
        <el-dialog v-model="userDialogVisible" title="用户管理" width="600px" destroy-on-close>
          <el-form :inline="true" :model="newUserForm" label-width="0">
            <el-form-item><el-input v-model="newUserForm.username" placeholder="用户名" /></el-form-item>
            <el-form-item><el-input v-model="newUserForm.password" placeholder="密码" type="password" /></el-form-item>
            <el-form-item>
              <el-select v-model="newUserForm.role" placeholder="角色" style="width: 110px">
                <el-option label="标注员" value="annotator" />
                <el-option label="审核员" value="reviewer" />
                <el-option label="管理员" value="admin" />
              </el-select>
            </el-form-item>
            <el-form-item><el-input v-model="newUserForm.display_name" placeholder="显示名称" /></el-form-item>
            <el-form-item>
              <el-button type="primary" @click="createUser">创建用户</el-button>
            </el-form-item>
          </el-form>
          <el-table :data="users" size="small" style="margin-top: 12px">
            <el-table-column prop="username" label="用户名" />
            <el-table-column prop="display_name" label="显示名" />
            <el-table-column prop="role" label="角色" width="90">
              <template #default="{ row }">
                <el-tag v-if="row.role === 'admin'" type="danger" size="small">管理员</el-tag>
                <el-tag v-else-if="row.role === 'reviewer'" type="warning" size="small">审核员</el-tag>
                <el-tag v-else type="info" size="small">标注员</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="70">
              <template #default="{ row }">
                <el-button size="small" type="danger" @click="deleteUser(row.id)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-dialog>
      </template>

      <router-view v-else />
    </el-config-provider>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import router from './router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { authAPI } from './api'

// ========== 用户信息（响应式，不使用 computed 读 localStorage） ==========
const userInfo = ref({})

const readUserInfo = () => {
  try {
    userInfo.value = JSON.parse(localStorage.getItem('user') || '{}')
  } catch {
    userInfo.value = {}
  }
}

onMounted(() => {
  readUserInfo()
  router.afterEach(() => {
    readUserInfo()
  })
})

const isLoggedIn = computed(() => !!userInfo.value.username)

const userRole = computed(() => userInfo.value.role || '')
const userName = computed(() => userInfo.value.display_name || userInfo.value.username || '')

const handleLogout = () => {
  localStorage.removeItem('token')
  localStorage.removeItem('user')
  userInfo.value = {}
  router.push('/login')
}

// ========== 用户管理 ==========
const userDialogVisible = ref(false)
const users = ref([])
const newUserForm = ref({ username: '', password: '', role: 'annotator', display_name: '' })

const loadUsers = async () => {
  try {
    const res = await authAPI.listUsers()
    users.value = res.data.users || []
  } catch (e) {
    console.error('加载用户列表失败')
  }
}

const createUser = async () => {
  if (!newUserForm.value.username || !newUserForm.value.password) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  try {
    await authAPI.register(newUserForm.value)
    ElMessage.success('用户创建成功')
    newUserForm.value = { username: '', password: '', role: 'annotator', display_name: '' }
    loadUsers()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '创建失败')
  }
}

const deleteUser = async (userId) => {
  try {
    await ElMessageBox.confirm('确定删除该用户吗？', '确认', { type: 'warning' })
    await authAPI.deleteUser(userId)
    ElMessage.success('已删除')
    loadUsers()
  } catch (e) {
    if (e !== 'cancel') ElMessage.error('删除失败')
  }
}
</script>

<style>
#app {
  font-family: 'Microsoft YaHei', Arial, sans-serif;
  height: 100vh;
  background-color: #f5f5f5;
}

* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}
</style>

<style scoped>
.app-layout {
  display: flex;
  flex-direction: column;
  height: 100vh;
}

.app-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 24px;
  height: 56px;
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
  flex-shrink: 0;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.header-left h1 {
  font-size: 18px;
  color: #303133;
  cursor: pointer;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.user-name {
  color: #606266;
  font-size: 14px;
}

.app-main {
  flex: 1;
  overflow-y: auto;
}
</style>
