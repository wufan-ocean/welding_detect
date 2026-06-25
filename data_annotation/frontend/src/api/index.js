import axios from 'axios'
import { ElMessage } from 'element-plus'
import router from '../router'

const API_BASE = '/api'

const api = axios.create({
  baseURL: API_BASE,
  timeout: 300000
})

// ========== 请求拦截器：自动带 token ==========
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

// ========== 响应拦截器：token 过期自动跳转登录 ==========
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token')
      localStorage.removeItem('user')
      ElMessage.error('登录已过期，请重新登录')
      router.push('/login')
    }
    return Promise.reject(error)
  }
)

// ========== 认证 API ==========
export const authAPI = {
  login: (data) => api.post('/auth/login', data),
  register: (data) => api.post('/auth/register', data),
  getMe: () => api.get('/auth/me'),
  listUsers: () => api.get('/auth/users'),
  deleteUser: (userId) => api.delete(`/auth/users/${userId}`)
}

// ========== 项目 API ==========
export const projectAPI = {
  list: () => api.get('/projects/'),
  create: (data) => api.post('/projects/', data),
  get: (id) => api.get(`/projects/${id}`),
  delete: (id, password) => api.delete(`/projects/${id}`, { data: { password } })
}

// ========== 上传 API ==========
export const uploadAPI = {
  uploadImages: (projectId, files) => {
    const formData = new FormData()
    files.forEach(file => {
      formData.append('files', file)
    })
    return api.post(`/upload/images/${projectId}`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    })
  },
  uploadVideo: (projectId, file, interval = 1) => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('interval', interval)
    return api.post(`/upload/video/${projectId}`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    })
  },
  listImages: (projectId, params = {}) => api.get(`/upload/images/${projectId}`, { params }),
  deleteImages: (projectId, imageIds, password) =>
    api.delete(`/upload/images/${projectId}`, { data: { image_ids: imageIds, password } })
}

// ========== 任务 API（焊缝识别已禁用） ==========
// export const taskAPI = {
//   create: (data) => api.post('/tasks/create', data),
//   getStatus: (taskId) => api.get(`/tasks/${taskId}`),
//   list: (projectId) => api.get('/tasks/', { params: { project_id: projectId } }),
//   cancel: (taskId) => api.delete(`/tasks/${taskId}`)
// }

// ========== 标注 API ==========
export const annotationAPI = {
  save: (data) => api.post('/annotation/save', data),
  submit: (projectId, imageId) =>
    api.post('/annotation/submit', null, { params: { project_id: projectId, image_id: imageId } }),
  review: (data) => api.post('/annotation/review', data),
  getReviewList: (projectId) => api.get(`/annotation/review-list/${projectId}`),
  get: (projectId, imageId) => api.get(`/annotation/${projectId}/${imageId}`),
  list: (projectId) => api.get(`/annotation/${projectId}`),
  getStats: (projectId) => api.get(`/annotation/stats/${projectId}`),
  getDefectStats: (projectId) => api.get(`/annotation/defect-stats/${projectId}`),
  exportYolo: (projectId, split = 'train') => {
    if (split === 'all') {
      return api.get(`/annotation/export-all/${projectId}`)
    }
    return api.get(`/annotation/export/${projectId}`, { params: { split } })
  }
}

// ========== 分配 API ==========
export const assignmentAPI = {
  assign: (data) => api.post('/assignment/assign', data),
  autoAssign: (data) => api.post('/assignment/auto-assign', data),
  customAssign: (data) => api.post('/assignment/custom-assign', data),
  batchAssign: (data) => api.post('/assignment/batch-assign', data),
  unassign: (data) => api.post('/assignment/unassign', data),
  myTasks: (projectId, status) =>
    api.get('/assignment/my-tasks', { params: { project_id: projectId, status_filter: status } }),
  getStats: (projectId) => api.get(`/assignment/stats/${projectId}`)
}

// ========== 数据看板 API ==========
export const dashboardAPI = {
  get: () => api.get('/dashboard/')
}

export default api
