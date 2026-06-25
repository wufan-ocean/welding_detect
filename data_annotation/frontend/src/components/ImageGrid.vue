<template>
  <div class="image-grid">
    <div
      v-for="img in images"
      :key="img.id"
      :class="['image-item', { selected: selectedIds.includes(img.id) }]"
    >
      <img :src="img.thumbnail || img.original" :alt="img.filename" loading="lazy" draggable="false" @click="$emit('click', img)" />
      <el-checkbox
        class="image-checkbox"
        :model-value="selectedIds.includes(img.id)"
        @change="$emit('toggle-select', img.id)"
        @click.stop
      />
      <el-button
        class="img-delete-btn"
        size="small"
        type="danger"
        circle
        @click.stop="$emit('delete', img.id)"
      >x</el-button>
      <div class="image-info" @click="$emit('click', img)">
        <span class="img-name">{{ img.filename }}</span>
        <div class="image-tags">
          <el-tag v-if="img.weld_result" type="success" size="small">已处理</el-tag>
          <el-tag v-else type="warning" size="small">待处理</el-tag>
          <el-tag v-if="img.assignee_name" size="small" effect="plain">{{ img.assignee_name }}</el-tag>
          <el-tag v-if="img.annotation_count > 0" type="primary" size="small">
            {{ img.annotation_count }}
          </el-tag>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
defineProps({
  images: { type: Array, required: true },
  selectedIds: { type: Array, required: true }
})

defineEmits(['toggle-select', 'delete', 'click'])
</script>

<style scoped>
.image-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 10px;
}

.image-item {
  border: 1px solid #ddd;
  border-radius: 4px;
  overflow: hidden;
  cursor: pointer;
  transition: transform 0.2s;
  position: relative;
}

.image-item:hover {
  transform: scale(1.03);
}

.image-item.selected {
  border-color: #409eff;
  box-shadow: 0 0 0 1px #409eff;
}

.image-item img {
  width: 100%;
  height: 120px;
  object-fit: cover;
}

.image-checkbox {
  position: absolute;
  top: 4px;
  left: 4px;
  z-index: 2;
}

.img-delete-btn {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 22px;
  height: 22px;
  padding: 0;
  font-size: 12px;
  opacity: 0;
  z-index: 2;
}

.image-item:hover .img-delete-btn {
  opacity: 1;
}

.image-info {
  padding: 8px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 12px;
  gap: 4px;
}

.img-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  min-width: 0;
}

.image-tags {
  display: flex;
  gap: 2px;
  flex-shrink: 0;
}
</style>