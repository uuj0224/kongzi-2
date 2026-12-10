<script setup lang="ts">
import Icon from './Icon.vue'
const props = defineProps<{modelValue: string; busy: boolean; locked: boolean; error: string; notice?: string}>()
const emit = defineEmits<{ 'update:modelValue': [value: string]; submit: []; 'clear-error': []; stop: [] }>()
function keydown(e: KeyboardEvent) { if(e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if(!props.busy && !props.locked && props.modelValue.trim()) emit('submit') } }
</script>
<template>
  <div class="composer-area">
    <div v-if="error" class="notice error" role="alert"><span>{{ error }}</span><button @click="emit('clear-error')" aria-label="关闭错误提示"><Icon name="close" /></button></div>
    <p v-if="notice" class="composer-notice" role="status">{{ notice }}</p>
    <form class="composer" @submit.prevent="emit('submit')">
      <label class="sr-only" for="question">你的问题</label>
      <textarea id="question" :value="modelValue" maxlength="1200" rows="2" placeholder="夫子，弟子有一事不解……" aria-describedby="question-help" :disabled="busy || locked" @input="emit('update:modelValue', ($event.target as HTMLTextAreaElement).value)" @keydown="keydown"></textarea>
      <div class="composer-footer">
        <span id="question-help" class="input-help"><kbd>Shift + Enter</kbd> 换行</span>
        <div class="send-group"><span v-if="modelValue.length" class="character-count">{{ modelValue.length }}/1200</span>
          <button v-if="busy" type="button" class="text-button" @click="emit('stop')">停止等待</button>
          <el-button v-else type="primary" native-type="submit" :disabled="!modelValue.trim() || locked">向夫子请教<Icon name="arrow" :size="16" /></el-button>
        </div>
      </div>
    </form>
  </div>
</template>
