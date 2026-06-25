<template>
  <div class="annotate-page">
    <div class="header">
      <el-button @click="goBack">返回</el-button>
      <h2 v-if="!isReviewMode">缺陷标注</h2>
      <h2 v-else>审核标注</h2>
      <div class="header-actions" v-if="!isReviewMode">
        <el-tag v-if="annotations.length > 0" type="primary">
          {{ annotations.length }} 个缺陷
        </el-tag>
        <el-button type="primary" @click="saveAnnotations" :loading="saving">
          <kbd>Ctrl+S</kbd> 保存标注
        </el-button>
        <el-button @click="showExportDialog">导出YOLO</el-button>
      </div>
      <div class="header-actions" v-else>
        <el-tag v-if="imageStatus" :type="imageStatus === 'submitted' ? 'warning' : imageStatus === 'approved' ? 'success' : 'danger'">
          {{ statusLabel }}
        </el-tag>
        <el-tag v-if="annotations.length > 0" type="primary">
          {{ annotations.length }} 个缺陷
        </el-tag>
        <el-button type="primary" @click="saveAnnotations" :loading="saving">
          <kbd>Ctrl+S</kbd> 保存标注
        </el-button>
        <el-button type="success" @click="showApproveDialog">
          <kbd>A</kbd> 通过
        </el-button>
        <el-button type="danger" @click="showRejectDialog">
          <kbd>R</kbd> 驳回
        </el-button>
      </div>
    </div>

    <el-dialog v-model="exportDialogVisible" title="导出YOLO格式" width="400px">
      <el-form label-width="80px">
        <el-form-item label="导出划分">
          <el-select v-model="exportSplit" style="width: 100%">
            <el-option label="训练集 (train)" value="train" />
            <el-option label="验证集 (val)" value="val" />
            <el-option label="测试集 (test)" value="test" />
            <el-option label="全部 (all)" value="all" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="exportDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="exportLabels">确认导出</el-button>
      </template>
    </el-dialog>

    <!-- 驳回理由对话框 -->
    <el-dialog v-model="rejectDialogVisible" title="驳回标注" width="450px">
      <el-form label-width="80px">
        <el-form-item label="驳回理由">
          <el-input
            v-model="rejectComment"
            type="textarea"
            :rows="3"
            placeholder="请填写驳回理由（必填），标注员将看到此反馈"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="rejectDialogVisible = false">取消</el-button>
        <el-button type="danger" :disabled="!rejectComment.trim()" :loading="reviewing" @click="doReject">
          确认驳回
        </el-button>
      </template>
    </el-dialog>

    <el-row :gutter="16">
      <el-col :span="18">
        <el-card>
          <template #header>
            <span>标注画布 - {{ currentImage?.filename }}</span>
            <span v-if="isReviewMode && imageAssigneeName" style="margin-left: 12px; color: #909399; font-size: 13px;">
              标注人: {{ imageAssigneeName }}
            </span>
          </template>
          <div class="canvas-container" ref="containerRef" :class="{ 'alt-zoom': isAltHeld }">
            <div class="canvas-wrapper" ref="canvasWrapper" :style="wrapperStyle"
            @mousedown="onCanvasMouseDown"
            @mousemove="onCanvasMouseMove"
            @mouseup="onCanvasMouseUp"
            @mouseleave="onCanvasMouseUp">
              <img
                ref="imageRef"
                :src="currentImage?.weld_result || currentImage?.original"
                :style="imageStyle"
                :class="{ 'snapping-cursor': snappingToClose }"
                draggable="false"
                @dragstart.prevent
                @load="onImageLoad"
                @mousedown="startDraw"
                @mousemove="drawing"
                @mouseup="endDraw"
                @mouseleave="onMouseLeave"
                @click="handleImageClick"
                @dblclick="handleImageDblClick"
              />
              <div class="annotation-overlay">
                <svg class="annotation-svg" :style="imageStyle" viewBox="0 0 100 100" preserveAspectRatio="none">
                  <g v-for="(ann, idx) in annotations" :key="'ann-' + idx" :class="{ 'annotation-clickable': annotationMode === 'view' }">
                    <polygon
                      v-if="ann.points"
                      :points="getPolygonPoints(ann.points)"
                      :class="['annotation-polygon', 'type-' + ann.defect_type, { selected: selectedIndex === idx }]"
                      @click.stop="annotationMode === 'view' && selectAnnotation(idx)"
                    />
                    <rect
                      v-else
                      :x="ann.x + '%'"
                      :y="ann.y + '%'"
                      :width="ann.width + '%'"
                      :height="ann.height + '%'"
                      :class="['annotation-box', 'type-' + ann.defect_type, { selected: selectedIndex === idx }]"
                      @click.stop="annotationMode === 'view' && selectAnnotation(idx)"
                    />
                    <text
                      v-if="ann.points"
                      :x="getPolygonLabelPos(ann.points).x + '%'"
                      :y="getPolygonLabelPos(ann.points).y + '%'"
                      class="annotation-label"
                      :class="'type-' + ann.defect_type"
                    >{{ getDefectLabel(ann.defect_type) }}</text>
                    <text
                      v-else
                      :x="ann.x + '%'"
                      :y="ann.y + '%'"
                      class="annotation-label"
                      :class="'type-' + ann.defect_type"
                    >{{ getDefectLabel(ann.defect_type) }}</text>
                  </g>
                  <polyline
                    v-if="currentPolygonPoints.length > 0"
                    :points="getCurrentPolygonPoints()"
                    class="drawing-polygon"
                  />
                  <line
                    v-if="currentPolygonPoints.length > 0 && annotationMode === 'polygon'"
                    :x1="currentPolygonPoints[currentPolygonPoints.length - 1].x"
                    :y1="currentPolygonPoints[currentPolygonPoints.length - 1].y"
                    :x2="mousePolygonX"
                    :y2="mousePolygonY"
                    class="preview-line"
                  />
                  <line
                    v-if="currentPolygonPoints.length > 1 && snappingToClose"
                    :x1="currentPolygonPoints[currentPolygonPoints.length - 1].x"
                    :y1="currentPolygonPoints[currentPolygonPoints.length - 1].y"
                    :x2="currentPolygonPoints[0].x"
                    :y2="currentPolygonPoints[0].y"
                    class="snap-indicator"
                  />
                  <circle
                    v-for="(pt, idx) in currentPolygonPoints"
                    :key="'pt-' + idx"
                    :cx="pt.x"
                    :cy="pt.y"
                    :r="idx === 0 && snappingToClose ? 0.8 : 0.4"
                    :class="['polygon-point', { 'snap-active': idx === 0 && snappingToClose }]"
                  />
                  <!-- 吸附到同类型顶点的指示器 -->
                  <circle
                    v-if="snappedVertex"
                    :cx="snappedVertex.x"
                    :cy="snappedVertex.y"
                    r="1.2"
                    class="vertex-snap-indicator"
                  />
                </svg>
                <svg
                  v-if="isDrawingCircle"
                  class="circle-preview-svg"
                  :style="imageStyle"
                  viewBox="0 0 100 100"
                  preserveAspectRatio="none"
                >
                  <circle
                    :cx="circleCenterX"
                    :cy="circleCenterY"
                    :r="circleRadius"
                    class="circle-preview"
                  />
                </svg>
              </div>
            </div>
          </div>

          <div class="toolbar">
            <el-button-group>
              <el-button
                :type="annotationMode === 'polygon' ? 'primary' : ''"
                @click="annotationMode = 'polygon'"
              >多边形标注</el-button>
              <el-button
                :type="annotationMode === 'circle' ? 'primary' : ''"
                @click="annotationMode = 'circle'"
              >圆形标注</el-button>
              <el-button
                :type="annotationMode === 'view' ? 'primary' : ''"
                @click="annotationMode = 'view'"
              >查看模式</el-button>
            </el-button-group>

            <el-tag v-if="annotationMode === 'polygon'" type="warning">点击打点，靠近首点自动吸附闭合</el-tag>
            <el-tag v-if="annotationMode === 'circle'" type="warning">点击圆心，拖动设置半径</el-tag>
            <el-tag v-if="annotationMode === 'view'" type="info">按 1-9 快速切换缺陷类型</el-tag>

            <el-button
              v-if="currentPolygonPoints.length > 0"
              size="small"
              type="warning"
              @click="cancelPolygon"
            >取消当前多边形</el-button>
            <el-button
              v-if="annotations.length > 0"
              size="small"
              @click="undoLast"
            >撤销 (Ctrl+Z)</el-button>
            <el-button
              v-if="selectedIndex >= 0"
              size="small"
              type="danger"
              @click="deleteAnnotation(selectedIndex)"
            >删除选中 (Del)</el-button>

            <div style="flex: 1"></div>

            <div class="zoom-controls" title="Alt+滚轮 缩放">
              <el-button size="small" @click="zoomOut" :disabled="zoom <= 0.1">-</el-button>
              <span class="zoom-text">{{ zoomPercent }}%</span>
              <el-button size="small" @click="zoomIn" :disabled="zoom >= 10">+</el-button>
              <el-button size="small" @click="fitZoom">适应</el-button>
              <el-button size="small" @click="resetZoom100">1:1</el-button>
            </div>
          </div>
        </el-card>
      </el-col>

      <el-col :span="6">
        <el-card class="config-card">
          <template #header>缺陷类型</template>
          <el-radio-group v-model="currentDefectType" class="defect-type-group">
            <el-radio v-for="(label, key) in DEFECT_TYPES" :key="key" :value="key">
              <kbd>{{ DEFECT_KEYS[key] }}</kbd> {{ label }}
            </el-radio>
          </el-radio-group>
        </el-card>

        <el-card class="list-card">
          <template #header>
            <span>已标注 ({{ annotations.length }})</span>
            <el-button size="small" @click="clearAll" :disabled="annotations.length === 0">清空</el-button>
          </template>
          <div class="annotation-list">
            <div
              v-for="(ann, idx) in annotations"
              :key="idx"
              :class="['annotation-item', { active: selectedIndex === idx }]"
              @click="selectAnnotation(idx)"
            >
              <span class="defect-name">{{ getDefectLabel(ann.defect_type) }}</span>
              <span class="defect-count">#{{ idx + 1 }}</span>
            </div>
            <el-empty v-if="annotations.length === 0" description="暂无标注" :image-size="60" />
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-card class="navigation">
      <template #header>
        <span>图片列表</span>
        <div class="nav-header-actions">
          <span class="nav-stats">
            {{ annotatedCount }} / {{ totalImages }} 已标注
            <span v-if="!isReviewMode" class="page-info">({{ currentPage }}/{{ totalPages }})</span>
          </span>
          <template v-if="selectedIds.length > 0">
            <el-checkbox
              :model-value="selectAll"
              :indeterminate="isIndeterminate"
              @change="toggleAll"
            >全选</el-checkbox>
            <span class="selected-count">已选 {{ selectedIds.length }} 张</span>
            <el-button size="small" type="danger" @click="batchDelete">删除选中</el-button>
          </template>
        </div>
      </template>
      <div class="image-list" @scroll="handleScroll" ref="imageListRef">
        <div
          v-for="img in images"
          :key="img.id"
          :class="['thumb', { active: img.id === currentImageId, processed: img.weld_result, selected: selectedIds.includes(img.id) }]"
          @click="selectImage(img)"
        >
          <el-checkbox
            :model-value="selectedIds.includes(img.id)"
            @click.stop
            @change="toggleSelect(img.id)"
            class="thumb-checkbox"
          />
          <img :src="img.thumbnail || img.original" :alt="img.filename" loading="lazy" />
          <div class="thumb-tags">
            <el-tag v-if="img.weld_result" type="success" size="small">已处理</el-tag>
            <el-tag v-if="img.annotation_count > 0" type="primary" size="small">
              {{ img.annotation_count }}
            </el-tag>
          </div>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { uploadAPI, annotationAPI } from '../api'

const router = useRouter()
const route = useRoute()

const projectId = route.params.id
const imageId = route.query.image

const isReviewMode = computed(() => route.name === 'ReviewAnnotate')

const images = ref([])
const currentImageId = ref(null)
const currentImage = ref(null)

const annotations = ref([])
const annotationCounts = ref({})
const selectedIndex = ref(-1)
const saving = ref(false)
const exportDialogVisible = ref(false)
const exportSplit = ref('train')

// ========== 图片多选删除 ==========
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

const batchDelete = async () => {
  if (selectedIds.value.length === 0) return
  try {
    await ElMessageBox.confirm(
      `确定删除选中的 ${selectedIds.value.length} 张图片吗？`,
      '确认批量删除',
      { type: 'warning' }
    )
    let password = undefined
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
    await uploadAPI.deleteImages(projectId, selectedIds.value, password)
    ElMessage.success(`已删除 ${selectedIds.value.length} 张图片`)
    selectedIds.value = []
    reloadImages()
  } catch (e) {
    if (e !== 'cancel') ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

// ========== 审核模式状态 ==========
const rejectDialogVisible = ref(false)
const rejectComment = ref('')
const reviewing = ref(false)
const imageStatus = ref('')
const imageAssigneeName = ref('')

const statusLabel = computed(() => {
  const map = { submitted: '待审核', approved: '已通过', rejected: '已驳回' }
  return map[imageStatus.value] || imageStatus.value
})

const annotationMode = ref('polygon')
const currentDefectType = ref('crack')

const isDrawingCircle = ref(false)
const circleCenterX = ref(0)
const circleCenterY = ref(0)
const circleRadius = ref(0)
const currentPolygonPoints = ref([])
const snappingToClose = ref(false)
const mousePolygonX = ref(0)
const mousePolygonY = ref(0)

const SNAP_THRESHOLD = 0.8
const VERTEX_SNAP_THRESHOLD = 0.8
const snappedVertex = ref(null)  // { x, y } 当前吸附到的目标顶点

const imageRef = ref(null)
const containerRef = ref(null)
const canvasWrapper = ref(null)
const imageStyle = ref({})
const imageListRef = ref(null)  // 图片列表滚动容器

// ========== 滚动加载 ==========
const handleScroll = (e) => {
  if (isReviewMode.value) return  // 审核模式不需要滚动加载
  const el = e.target
  const threshold = 200  // 距离底部多少像素时触发加载
  if (el.scrollHeight - el.scrollTop - el.clientHeight < threshold) {
    loadMore()
  }
}

// ========== 缩放 & 平移 ==========
const zoom = ref(1)
const panX = ref(0)
const panY = ref(0)
const naturalFit = ref(1)  // 图片适配画布时用的缩放比例，用于 1:1 按钮
const naturalW = ref(0)
const naturalH = ref(0)
const isPanning = ref(false)
const panStartMouseX = ref(0)
const panStartMouseY = ref(0)
const panStartPanX = ref(0)
const panStartPanY = ref(0)

// Alt 键状态，用于切换缩放光标
const isAltHeld = ref(false)

const onKeyDown = (e) => {
  if (e.key === 'Alt') {
    isAltHeld.value = true
  }
}

const onKeyUp = (e) => {
  if (e.key === 'Alt') {
    isAltHeld.value = false
  }
}

const onBlur = () => { isAltHeld.value = false }

const zoomPercent = computed(() => Math.round(zoom.value * 100))

const wrapperStyle = computed(() => ({
  transform: `translate(${panX.value}px, ${panY.value}px) scale(${zoom.value})`,
  transformOrigin: '0 0',
}))

const DEFECT_TYPES = {
  crack: '裂纹',
  porosity: '气孔',
  spatters: '飞溅',
  weld_line: '焊缝',
  overlap: '焊瘤',
  undercut: '咬边',
  incomplete_fusion: '未熔合',
  slag_inclusion: '夹渣',
  incomplete_penetration: '未焊透',
  forming_defect: '成形不良',
  burn_through: '烧穿',
  sag: '下榻',
  misalignment: '错边',
  missing_weld: '漏焊',
  dimensional_error: '尺寸不合格',
  arc_strike: '电弧擦伤',
  base_metal_tear: '母材表面撕裂',
  grinding_mark: '磨凿痕',
  excessive_grinding: '打磨过量'
}

const DEFECT_KEYS = {
  crack: '1',
  porosity: '2',
  spatters: '3',
  weld_line: '4',
  overlap: '5',
  undercut: '6',
  incomplete_fusion: '7',
  slag_inclusion: '8',
  incomplete_penetration: '9',
  forming_defect: '10',
  burn_through: '11',
  sag: '12',
  misalignment: '13',
  missing_weld: '14',
  dimensional_error: '15',
  arc_strike: '16',
  base_metal_tear: '17',
  grinding_mark: '18',
  excessive_grinding: '19'
}

const annotatedCount = computed(() => {
  return Object.values(annotationCounts.value).filter(c => c > 0).length
})

const getDefectLabel = (type) => DEFECT_TYPES[type] || type

// ========== 加载图片 ==========
const currentPage = ref(1)
const pageSize = ref(100)
const totalPages = ref(1)
const totalImages = ref(0)

const loadImages = async (append = false) => {
  try {
    // 审核模式不分页，直接加载全部
    if (isReviewMode.value) {
      try {
        const reviewRes = await annotationAPI.getReviewList(projectId)
        const newImages = reviewRes.data.images || []
        images.value = newImages
        totalImages.value = newImages.length
        totalPages.value = 1
      } catch {
        images.value = []
        totalImages.value = 0
        totalPages.value = 1
      }
      for (const img of images.value) {
        annotationCounts.value[img.id] = img.annotation_count || 0
      }
      if (imageId) {
        currentImageId.value = imageId
      } else if (images.value.length > 0) {
        currentImageId.value = images.value[0].id
      }
      updateCurrentImage()
      return
    }

    // 普通标注模式：分页加载
    const res = await uploadAPI.listImages(projectId, { page: currentPage.value, page_size: pageSize.value })
    let newImages = res.data.images || []

    totalImages.value = res.data.total || 0
    totalPages.value = res.data.total_pages || 1

    if (append) {
      // 追加模式（滚动加载）
      const existingIds = new Set(images.value.map(img => img.id))
      const uniqueNew = newImages.filter(img => !existingIds.has(img.id))
      images.value = [...images.value, ...uniqueNew]
    } else {
      // 替换模式
      images.value = newImages
    }

    for (const img of images.value) {
      annotationCounts.value[img.id] = img.annotation_count || 0
    }

    if (imageId) {
      currentImageId.value = imageId
    } else if (images.value.length > 0 && !append) {
      currentImageId.value = images.value[0].id
    }
    updateCurrentImage()
  } catch (error) {
    ElMessage.error('加载图片失败')
  }
}

// 加载下一页
const loadMore = () => {
  if (currentPage.value < totalPages.value) {
    currentPage.value++
    loadImages(true)
  }
}

// 重新加载（用于删除后刷新）
const reloadImages = () => {
  currentPage.value = 1
  images.value = []
  loadImages()
}

const loadAnnotations = async () => {
  if (!currentImage.value) return
  try {
    const res = await annotationAPI.get(projectId, currentImageId.value)
    annotations.value = res.data.annotations || []
    selectedIndex.value = -1
  } catch (error) {
    annotations.value = []
  }
}

const finalizeCurrentPolygon = () => {
  if (annotationMode.value === 'polygon' && currentPolygonPoints.value.length >= 3) {
    annotations.value.push({
      points: [...currentPolygonPoints.value],
      defect_type: currentDefectType.value
    })
    selectedIndex.value = annotations.value.length - 1
    currentPolygonPoints.value = []
    snappingToClose.value = false
  }
}

const autoSave = async () => {
  if (!currentImage.value) return
  finalizeCurrentPolygon()
  try {
    await annotationAPI.save({
      project_id: projectId,
      image_id: currentImageId.value,
      annotations: annotations.value,
      keep_status: isReviewMode.value
    })
    annotationCounts.value[currentImageId.value] = annotations.value.length
  } catch (error) {
    console.error('自动保存失败')
  }
}

const selectImage = async (img) => {
  if (currentImageId.value === img.id) return
  try {
    await autoSave()
  } catch {
    ElMessage.error('自动保存失败，请手动保存后再切换')
    return
  }
  currentImageId.value = img.id
  updateCurrentImage()
  await loadAnnotations()
}

const updateCurrentImage = () => {
  currentImage.value = images.value.find(img => img.id === currentImageId.value) || null
  if (isReviewMode.value && currentImage.value) {
    imageStatus.value = currentImage.value.status || ''
    imageAssigneeName.value = currentImage.value.assignee_name || ''
  }
}

const onImageLoad = () => {
  if (imageRef.value && containerRef.value) {
    naturalW.value = imageRef.value.naturalWidth
    naturalH.value = imageRef.value.naturalHeight
    const container = containerRef.value
    const maxW = container.clientWidth - 20
    const maxH = container.clientHeight - 20
    const fit = Math.min(maxW / naturalW.value, maxH / naturalH.value, 1)
    naturalFit.value = fit
    imageStyle.value = {
      width: Math.round(naturalW.value * fit) + 'px',
      height: Math.round(naturalH.value * fit) + 'px'
    }
    zoom.value = 1
    panX.value = 0
    panY.value = 0
  }
}

const handleImageClick = (e) => {
  if (annotationMode.value === 'circle') return
  if (annotationMode.value !== 'polygon') return
  const rect = e.target.getBoundingClientRect()
  let x = ((e.clientX - rect.left) / rect.width) * 100
  let y = ((e.clientY - rect.top) / rect.height) * 100

  // 优先吸附到同类型已有标注的顶点
  const snapped = findSameTypeSnap(x, y)
  if (snapped) {
    x = snapped.x
    y = snapped.y
  }

  if (snappingToClose.value && currentPolygonPoints.value.length >= 3) {
    annotations.value.push({
      points: [...currentPolygonPoints.value],
      defect_type: currentDefectType.value
    })
    selectedIndex.value = annotations.value.length - 1
    currentPolygonPoints.value = []
    snappingToClose.value = false
    return
  }

  currentPolygonPoints.value.push({ x, y })
}

const handleImageDblClick = (e) => {
  if (annotationMode.value !== 'polygon') return
  if (currentPolygonPoints.value.length >= 3) {
    annotations.value.push({
      points: [...currentPolygonPoints.value],
      defect_type: currentDefectType.value
    })
    selectedIndex.value = annotations.value.length - 1
    currentPolygonPoints.value = []
    snappingToClose.value = false
  }
}

const getCurrentPolygonPoints = () => {
  return currentPolygonPoints.value.map(pt => `${pt.x},${pt.y}`).join(' ')
}

const getPolygonPoints = (points) => {
  if (!points || points.length === 0) return ''
  return points.map(pt => `${pt.x},${pt.y}`).join(' ')
}

const getPolygonCenter = (points) => {
  if (!points || points.length === 0) return { x: 0, y: 0 }
  const sum = points.reduce((acc, pt) => ({ x: acc.x + pt.x, y: acc.y + pt.y }), { x: 0, y: 0 })
  return {
    x: sum.x / points.length,
    y: sum.y / points.length
  }
}

const getPolygonLabelPos = (points) => {
  if (!points || points.length === 0) return { x: 0, y: 0 }
  return {
    x: points[0].x,
    y: Math.max(2, points[0].y - 4)
  }
}

const cancelPolygon = () => {
  currentPolygonPoints.value = []
  snappingToClose.value = false
}

const CIRCLE_POINTS = 24

const generateCirclePoints = (cx, cy, r) => {
  // 补偿图片宽高比，使圆形在非正方形图片上也是正圆
  const ar = (naturalW.value && naturalH.value) ? naturalW.value / naturalH.value : 1
  const points = []
  for (let i = 0; i < CIRCLE_POINTS; i++) {
    const angle = (2 * Math.PI * i) / CIRCLE_POINTS
    points.push({
      x: cx + r * Math.cos(angle),
      y: cy + r * Math.sin(angle) * ar
    })
  }
  return points
}

const startDraw = (e) => {
  if (annotationMode.value === 'circle') {
    isDrawingCircle.value = true
    const rect = e.target.getBoundingClientRect()
    circleCenterX.value = ((e.clientX - rect.left) / rect.width) * 100
    circleCenterY.value = ((e.clientY - rect.top) / rect.height) * 100
    circleRadius.value = 0
    return
  }
  // polygon mode handles click via handleImageClick
}

const checkSnapToClose = (x, y) => {
  if (currentPolygonPoints.value.length < 2) {
    snappingToClose.value = false
    return
  }
  const first = currentPolygonPoints.value[0]
  const dx = x - first.x
  const dy = y - first.y
  const dist = Math.sqrt(dx * dx + dy * dy)
  snappingToClose.value = dist < SNAP_THRESHOLD
}

const findSameTypeSnap = (x, y) => {
  // 查找同类型已有标注中最近的顶点，仅同缺陷类型才吸附
  snappedVertex.value = null
  let bestDist = Infinity
  let best = null
  for (const ann of annotations.value) {
    if (ann.defect_type !== currentDefectType.value) continue
    for (const pt of ann.points) {
      const dx = x - pt.x
      const dy = y - pt.y
      const dist = Math.sqrt(dx * dx + dy * dy)
      if (dist < bestDist && dist < VERTEX_SNAP_THRESHOLD) {
        bestDist = dist
        best = { x: pt.x, y: pt.y }
      }
    }
  }
  if (best) {
    snappedVertex.value = best
    return best
  }
  return null
}

const drawing = (e) => {
  const rect = e.target.getBoundingClientRect()
  let x = ((e.clientX - rect.left) / rect.width) * 100
  let y = ((e.clientY - rect.top) / rect.height) * 100

  if (annotationMode.value === 'circle' && isDrawingCircle.value) {
    const dx = x - circleCenterX.value
    const dy = y - circleCenterY.value
    circleRadius.value = Math.sqrt(dx * dx + dy * dy)
    return
  }

  if (annotationMode.value === 'polygon') {
    const snapped = findSameTypeSnap(x, y)
    if (snapped) {
      mousePolygonX.value = snapped.x
      mousePolygonY.value = snapped.y
    } else {
      mousePolygonX.value = x
      mousePolygonY.value = y
    }
    checkSnapToClose(snapped ? snapped.x : x, snapped ? snapped.y : y)
  }
}

const endDraw = (e) => {
  if (annotationMode.value === 'circle' && isDrawingCircle.value) {
    isDrawingCircle.value = false
    if (circleRadius.value > 0.3) {
      const points = generateCirclePoints(circleCenterX.value, circleCenterY.value, circleRadius.value)
      annotations.value.push({
        points,
        defect_type: currentDefectType.value
      })
      selectedIndex.value = annotations.value.length - 1
    }
    return
  }
}

const onMouseLeave = () => {
  snappingToClose.value = false
  snappedVertex.value = null
  if (isDrawingCircle.value) {
    isDrawingCircle.value = false
  }
}

const selectAnnotation = (idx) => {
  selectedIndex.value = idx
}

const deleteAnnotation = (idx) => {
  if (idx < 0 || idx >= annotations.value.length) return
  annotations.value.splice(idx, 1)
  selectedIndex.value = selectedIndex.value === idx
    ? -1
    : selectedIndex.value > idx ? selectedIndex.value - 1 : selectedIndex.value
}

const clearAll = () => {
  annotations.value = []
  selectedIndex.value = -1
}

const undoLast = () => {
  if (annotations.value.length === 0) return
  annotations.value.pop()
  if (selectedIndex.value >= annotations.value.length) {
    selectedIndex.value = annotations.value.length - 1
  }
}

const saveAnnotations = async () => {
  if (!currentImage.value) {
    ElMessage.warning('请先选择图片')
    return
  }
  saving.value = true
  try {
    finalizeCurrentPolygon()
    await autoSave()
    ElMessage.success(`标注已保存 (${annotations.value.length} 个缺陷)`)
  } catch (error) {
    ElMessage.error('保存失败')
  } finally {
    saving.value = false
  }
}

const showExportDialog = () => {
  exportDialogVisible.value = true
}

const exportLabels = async () => {
  exportDialogVisible.value = false
  try {
    const res = await annotationAPI.exportYolo(projectId, exportSplit.value)
    const count = res.data?.exported ?? res.exported ?? 0
    ElMessage.success(`已导出 ${count} 张图片至焊缝数据集/${exportSplit.value === 'val' ? 'valid' : exportSplit.value}/ 目录`)
  } catch (error) {
    ElMessage.error('导出失败')
  }
}

const switchDefectType = (key) => {
  const types = Object.keys(DEFECT_TYPES)
  const idx = types.indexOf(currentDefectType.value)
  const keys = Object.keys(DEFECT_KEYS)
  const keyIdx = keys.indexOf(key)
  if (keyIdx >= 0) {
    currentDefectType.value = keys[keyIdx]
  }
}

const handleKeydown = (e) => {
  // Alt 键状态跟踪（用于显示缩放光标）
  if (e.key === 'Alt') {
    isAltHeld.value = true
  }

  if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return

  if (e.ctrlKey && e.key === 's') {
    e.preventDefault()
    saveAnnotations()
    return
  }

  if (e.ctrlKey && e.key === 'z') {
    e.preventDefault()
    undoLast()
    return
  }

  if (e.key === 'Delete' || e.key === 'Backspace') {
    if (selectedIndex.value >= 0) {
      e.preventDefault()
      deleteAnnotation(selectedIndex.value)
    }
    return
  }

  if (e.key === 'Escape') {
    selectedIndex.value = -1
    annotationMode.value = annotationMode.value === 'draw' ? 'view' : 'draw'
    return
  }

  // 审核模式快捷键
  if (isReviewMode.value && (e.key === 'a' || e.key === 'A')) {
    e.preventDefault()
    showApproveDialog()
    return
  }
  if (isReviewMode.value && (e.key === 'r' || e.key === 'R')) {
    e.preventDefault()
    showRejectDialog()
    return
  }

  // 左右箭头翻页（标注和审核模式都可用）
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    e.preventDefault()
    const idx = images.value.findIndex(img => img.id === currentImageId.value)
    if (e.key === 'ArrowLeft' && idx > 0) {
      selectImage(images.value[idx - 1])
    } else if (e.key === 'ArrowRight' && idx < images.value.length - 1) {
      selectImage(images.value[idx + 1])
    }
    return
  }

}

// ========== 审核操作 ==========
const showApproveDialog = async () => {
  if (!currentImage.value) return
  try {
    await ElMessageBox.confirm('确认通过此标注吗？标注将被标记为已审核通过。', '确认通过', {
      type: 'success',
      confirmButtonText: '确认通过',
      cancelButtonText: '取消'
    })
    await doApprove()
  } catch {
    // cancelled
  }
}

const doApprove = async () => {
  if (!currentImage.value) return
  reviewing.value = true
  try {
    finalizeCurrentPolygon()
    await annotationAPI.review({
      project_id: projectId,
      image_id: currentImageId.value,
      approve: true,
      comment: '',
      annotations: annotations.value
    })
    ElMessage.success('审核已通过')
    imageStatus.value = 'approved'
    // 跳转到下一张
    await moveToNext()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '审核失败')
  } finally {
    reviewing.value = false
  }
}

const showRejectDialog = () => {
  rejectComment.value = ''
  rejectDialogVisible.value = true
}

const doReject = async () => {
  if (!currentImage.value || !rejectComment.value.trim()) return
  rejectDialogVisible.value = false
  reviewing.value = true
  try {
    finalizeCurrentPolygon()
    await annotationAPI.review({
      project_id: projectId,
      image_id: currentImageId.value,
      approve: false,
      comment: rejectComment.value.trim(),
      annotations: annotations.value
    })
    ElMessage.success('已驳回')
    imageStatus.value = 'rejected'
    await moveToNext()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '驳回失败')
  } finally {
    reviewing.value = false
  }
}

const moveToNext = async () => {
  // 找到当前图片在列表中的位置
  const idx = images.value.findIndex(img => img.id === currentImageId.value)
  if (idx < images.value.length - 1) {
    // 切到下一张未审核的
    currentImageId.value = images.value[idx + 1].id
    updateCurrentImage()
    await loadAnnotations()
  } else {
    ElMessage.success('所有图片已审核完毕')
    router.push(`/project/${projectId}/review`)
  }
}

const goBack = () => {
  if (isReviewMode.value) {
    router.push(`/project/${projectId}/review`)
  } else {
    router.push(`/project/${projectId}`)
  }
}

const handleResize = () => {
  onImageLoad()
}

// ========== 缩放 & 平移操作 ==========
const onWheel = (e) => {
  if (!e.altKey) return
  e.preventDefault()

  const delta = e.deltaY > 0 ? -0.15 : 0.15
  const newZoom = Math.max(0.05, Math.min(10, zoom.value + delta * zoom.value * 0.5))

  // 以鼠标位置为中心缩放
  const wrapper = canvasWrapper.value
  if (!wrapper) return
  const rect = wrapper.getBoundingClientRect()
  const cx = e.clientX - rect.left
  const cy = e.clientY - rect.top

  // rect.left = E + panX，cx = mouseScreenX - E - panX
  // imgX = cx / zoom（正确）
  // 要保持同一点在鼠标下：E + panX_new + imgX * newZoom = mouseScreenX
  // => panX_new = (cx + panX_old) - imgX * newZoom
  const imgX = cx / zoom.value
  const imgY = cy / zoom.value
  const panXOld = panX.value
  const panYOld = panY.value

  zoom.value = newZoom
  panX.value = cx + panXOld - imgX * newZoom
  panY.value = cy + panYOld - imgY * newZoom
}

const onCanvasMouseDown = (e) => {
  // 中键拖拽 或 查看模式下左键拖拽
  if (e.button === 1 || (e.button === 0 && annotationMode.value === 'view')) {
    e.preventDefault()
    isPanning.value = true
    panStartMouseX.value = e.clientX
    panStartMouseY.value = e.clientY
    panStartPanX.value = panX.value
    panStartPanY.value = panY.value
  }
}

const onCanvasMouseMove = (e) => {
  if (!isPanning.value) return
  panX.value = panStartPanX.value + (e.clientX - panStartMouseX.value)
  panY.value = panStartPanY.value + (e.clientY - panStartMouseY.value)
}

const onCanvasMouseUp = () => {
  isPanning.value = false
}

const zoomIn = () => {
  zoomAt(Math.min(10, zoom.value * 1.3))
}

const zoomOut = () => {
  zoomAt(Math.max(0.05, zoom.value / 1.3))
}

const zoomAt = (newZoom) => {
  const wrapper = canvasWrapper.value
  if (!wrapper) return
  const rect = wrapper.getBoundingClientRect()
  const cx = rect.width / 2
  const cy = rect.height / 2
  const imgX = cx / zoom.value
  const imgY = cy / zoom.value
  const panXOld = panX.value
  const panYOld = panY.value
  zoom.value = newZoom
  panX.value = cx + panXOld - imgX * newZoom
  panY.value = cy + panYOld - imgY * newZoom
}

const fitZoom = () => {
  zoom.value = 1
  panX.value = 0
  panY.value = 0
}

const resetZoom100 = () => {
  zoom.value = 1 / naturalFit.value
  panX.value = 0
  panY.value = 0
}

onMounted(() => {
  document.addEventListener('keydown', handleKeydown)
  document.addEventListener('keyup', onKeyUp)
  window.addEventListener('resize', handleResize)
  window.addEventListener('blur', onBlur)
  // 手动添加非 passive 的 wheel 监听，使 Alt+滚轮缩放能正常 preventDefault
  if (canvasWrapper.value) {
    canvasWrapper.value.addEventListener('wheel', onWheel, { passive: false })
  }
  loadImages().then(() => {
    if (currentImageId.value) {
      loadAnnotations()
    }
  })
})

onUnmounted(() => {
  document.removeEventListener('keydown', handleKeydown)
  document.removeEventListener('keyup', onKeyUp)
  window.removeEventListener('resize', handleResize)
  window.removeEventListener('blur', onBlur)
  if (canvasWrapper.value) {
    canvasWrapper.value.removeEventListener('wheel', onWheel)
  }
})

watch(currentImageId, () => {
  if (currentImageId.value) {
    loadAnnotations()
  }
})
</script>

<style scoped>
.annotate-page {
  padding: 20px;
}

.header {
  display: flex;
  align-items: center;
  gap: 15px;
  margin-bottom: 20px;
}

.header h2 {
  flex: 1;
}

.header-actions {
  display: flex;
  gap: 10px;
  align-items: center;
}

.header-actions kbd {
  background: rgba(255,255,255,0.3);
  padding: 1px 5px;
  border-radius: 3px;
  font-size: 11px;
  margin-right: 4px;
}

.canvas-container {
  height: calc(100vh - 280px);
  min-height: 400px;
  background: #f5f5f5;
  display: flex;
  justify-content: center;
  align-items: center;
  overflow: hidden;
}

/* Alt 按下时显示缩放光标 */
.canvas-container.alt-zoom,
.canvas-container.alt-zoom .canvas-wrapper,
.canvas-container.alt-zoom img {
  cursor: zoom-in !important;
}

.canvas-wrapper {
  position: relative;
  display: inline-block;
  line-height: 0;
}

.canvas-wrapper img {
  display: block;
  cursor: crosshair;
  user-select: none;
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}

.snapping-cursor {
  cursor: pointer !important;
}

.circle-preview-svg {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.circle-preview {
  fill: rgba(64, 158, 255, 0.1);
  stroke: #409eff;
  stroke-width: 0.25;
  pointer-events: none;
}

.annotation-overlay {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.annotation-box {
  position: absolute;
  border: 2px solid;
  background: rgba(255, 0, 0, 0.08);
  cursor: pointer;
  pointer-events: auto;
  transition: all 0.15s;
}

.annotation-box:hover {
  background: rgba(255, 0, 0, 0.15);
}

.annotation-box.selected {
  border-width: 3px;
  background: rgba(255, 0, 0, 0.2);
  border-style: solid;
}

.annotation-box.type-crack { border-color: #f56c6c; }
.annotation-box.type-porosity { border-color: #e6a23c; }
.annotation-box.type-spatters { border-color: #9b59b6; }
.annotation-box.type-weld_line { border-color: #409eff; }
.annotation-box.type-incomplete_fusion { border-color: #00bcd4; }
.annotation-box.type-incomplete_penetration { border-color: #67c23a; }
.annotation-box.type-slag_inclusion { border-color: #909399; }
.annotation-box.type-undercut { border-color: #c71585; }
.annotation-box.type-overlap { border-color: #ff8c00; }
.annotation-box.type-burn_through { border-color: #8b0000; }
.annotation-box.type-forming_defect { border-color: #a0522d; }
.annotation-box.type-sag { border-color: #9400d3; }
.annotation-box.type-misalignment { border-color: #20b2aa; }
.annotation-box.type-missing_weld { border-color: #ff6347; }
.annotation-box.type-dimensional_error { border-color: #4682b4; }
.annotation-box.type-arc_strike { border-color: #daa520; }
.annotation-box.type-base_metal_tear { border-color: #cd5c5c; }
.annotation-box.type-grinding_mark { border-color: #2e8b57; }
.annotation-box.type-excessive_grinding { border-color: #b8860b; }

.defect-label {
  position: absolute;
  top: -20px;
  left: 0;
  background: white;
  border: 1px solid;
  border-color: inherit;
  color: inherit;
  padding: 2px 6px;
  font-size: 12px;
  white-space: nowrap;
  border-radius: 2px;
}

.delete-btn {
  position: absolute;
  top: -12px;
  right: -12px;
  width: 20px;
  height: 20px;
  padding: 0;
  font-size: 14px;
  opacity: 0;
  transition: opacity 0.2s;
}

.annotation-box:hover .delete-btn,
.annotation-box.selected .delete-btn {
  opacity: 1;
}

.toolbar {
  margin-top: 15px;
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}

.config-card,
.list-card {
  margin-bottom: 15px;
}

.defect-type-group {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px 8px;
}

.defect-type-group .el-radio {
  font-size: 14px;
  font-weight: 500;
  margin-right: 0;
}

.defect-type-group kbd {
  background: #eee;
  padding: 1px 6px;
  border-radius: 3px;
  font-size: 13px;
  margin-right: 6px;
  border: 1px solid #ccc;
}

.annotation-list {
  max-height: 160px;
  overflow-y: auto;
}

.annotation-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  margin: 4px 0;
  background: #f5f5f5;
  border-radius: 4px;
  cursor: pointer;
  transition: all 0.15s;
}

.annotation-item:hover {
  background: #e0e0e0;
}

.annotation-item.active {
  background: #409eff;
  color: white;
}

.defect-name {
  font-size: 14px;
}

.defect-count {
  font-size: 12px;
  color: #999;
}

.annotation-item.active .defect-count {
  color: #fff;
}

.navigation {
  margin-top: 20px;
}

.nav-stats {
  font-size: 13px;
  color: #666;
  margin-left: 10px;
}

.image-list {
  height: 300px;
  overflow-y: auto;
  position: relative;
  will-change: transform;
  transform: translateZ(0);
  backface-visibility: hidden;
  /* 自动适应屏幕宽度，计算列数 */
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(100px, 1fr));
  gap: 8px;
  padding: 4px;
  box-sizing: border-box;
}

.image-row {
  display: contents;
}

.thumb {
  width: 100px;
  height: 90px;
  border: 2px solid transparent;
  border-radius: 4px;
  overflow: hidden;
  cursor: pointer;
  position: relative;
  justify-self: center;
}

.thumb.active {
  border-color: #409eff;
}

.thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.thumb-tags {
  position: absolute;
  bottom: 2px;
  right: 2px;
  display: flex;
  gap: 2px;
}

.annotation-svg {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.annotation-polygon {
  fill-opacity: 0.15;
  stroke-width: 0.25;
  cursor: pointer;
  pointer-events: none;
  transition: all 0.15s;
}

.annotation-clickable .annotation-polygon {
  pointer-events: auto;
}

.annotation-polygon:hover {
  fill-opacity: 0.3;
}

.annotation-polygon.selected {
  stroke-width: 0.6;
  fill-opacity: 0.3;
}

.annotation-box {
  cursor: pointer;
  pointer-events: none;
}

.annotation-clickable .annotation-box {
  pointer-events: auto;
}

.annotation-label {
  font-size: 2.5px;
  fill: white;
  stroke: rgba(0,0,0,0.2);
  stroke-width: 0.15;
  pointer-events: none;
  text-anchor: middle;
  dominant-baseline: auto;
}

.annotation-label.type-crack { fill: #f56c6c; }
.annotation-label.type-porosity { fill: #e6a23c; }
.annotation-label.type-spatters { fill: #9b59b6; }
.annotation-label.type-weld_line { fill: #409eff; }
.annotation-label.type-overlap { fill: #ff8c00; }
.annotation-label.type-undercut { fill: #c71585; }
.annotation-label.type-incomplete_fusion { fill: #00bcd4; }
.annotation-label.type-slag_inclusion { fill: #909399; }
.annotation-label.type-incomplete_penetration { fill: #67c23a; }
.annotation-label.type-forming_defect { fill: #a0522d; }
.annotation-label.type-burn_through { fill: #8b0000; }
.annotation-label.type-sag { fill: #9400d3; }
.annotation-label.type-misalignment { fill: #20b2aa; }
.annotation-label.type-missing_weld { fill: #ff6347; }
.annotation-label.type-dimensional_error { fill: #4682b4; }
.annotation-label.type-arc_strike { fill: #daa520; }
.annotation-label.type-base_metal_tear { fill: #cd5c5c; }
.annotation-label.type-grinding_mark { fill: #2e8b57; }
.annotation-label.type-excessive_grinding { fill: #b8860b; }

.drawing-polygon {
  fill: none;
  stroke: #409eff;
  stroke-width: 0.3;
  pointer-events: none;
}

.polygon-point {
  fill: #409eff;
  stroke: white;
  stroke-width: 0.3;
  pointer-events: none;
}

.polygon-point.snap-active {
  fill: #67c23a;
  stroke: #67c23a;
  stroke-width: 0.8;
}

.preview-line {
  stroke: #409eff;
  stroke-width: 0.3;
  stroke-dasharray: 0.6 0.4;
  pointer-events: none;
}

.snap-indicator {
  stroke: #67c23a;
  stroke-width: 0.5;
  stroke-dasharray: 0.4 0.3;
  pointer-events: none;
}

.vertex-snap-indicator {
  fill: none;
  stroke: #67c23a;
  stroke-width: 0.6;
  pointer-events: none;
  animation: snap-pulse 0.6s ease-in-out infinite alternate;
}

@keyframes snap-pulse {
  from { r: 2.2; opacity: 0.8; }
  to { r: 2.8; opacity: 1; }
}

.type-crack { stroke: #f56c6c; fill: #f56c6c; }
.type-porosity { stroke: #e6a23c; fill: #e6a23c; }
.type-incomplete_fusion { stroke: #00bcd4; fill: #00bcd4; }
.type-incomplete_penetration { stroke: #67c23a; fill: #67c23a; }
.type-slag_inclusion { stroke: #909399; fill: #909399; }
.type-undercut { stroke: #c71585; fill: #c71585; }
.type-overlap { stroke: #ff8c00; fill: #ff8c00; }
.type-spatters { stroke: #9b59b6; fill: #9b59b6; }
.type-weld_line { stroke: #409eff; fill: #409eff; }
.type-burn_through { stroke: #8b0000; fill: #8b0000; }
.type-forming_defect { stroke: #a0522d; fill: #a0522d; }
.type-sag { stroke: #9400d3; fill: #9400d3; }
.type-misalignment { stroke: #20b2aa; fill: #20b2aa; }
.type-missing_weld { stroke: #ff6347; fill: #ff6347; }
.type-dimensional_error { stroke: #4682b4; fill: #4682b4; }
.type-arc_strike { stroke: #daa520; fill: #daa520; }
.type-base_metal_tear { stroke: #cd5c5c; fill: #cd5c5c; }
.type-grinding_mark { stroke: #2e8b57; fill: #2e8b57; }
.type-excessive_grinding { stroke: #b8860b; fill: #b8860b; }

/* ========== 缩放控件 ========== */
.zoom-controls {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
}

.zoom-text {
  font-size: 13px;
  color: #606266;
  min-width: 40px;
  text-align: center;
  font-variant-numeric: tabular-nums;
}

.nav-header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.selected-count {
  color: #606266;
  font-size: 13px;
}

.thumb.selected {
  outline: 2px solid #409eff;
  outline-offset: 2px;
}

.thumb-checkbox {
  position: absolute;
  top: 4px;
  left: 4px;
  z-index: 1;
}
</style>