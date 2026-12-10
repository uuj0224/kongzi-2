<script setup lang="ts">
import { computed, onBeforeUnmount, onDeactivated, ref, shallowRef, watch } from 'vue'
import Icon from './Icon.vue'
import { comicQuotes, createComicQuote, renderComicPanels, type ComicPassage, type ComicQuote } from './comicScenes'

const props = defineProps<{ aiAvailable: boolean; askDisabled?: boolean; passage?: ComicPassage }>()
const emit = defineEmits<{ ask: [question: string]; source: [id: string] }>()

const quote = shallowRef<ComicQuote>(props.passage ? createComicQuote(props.passage) : comicQuotes[0])
const availableQuotes = computed(() => {
  if (!props.passage) return comicQuotes
  return [quote.value, ...comicQuotes.filter(item => item.id !== quote.value.id)]
})
const panels = shallowRef<string[]>([])
const aiImage = ref('')
const loading = ref(false)
const error = ref('')
const announcement = ref('')
const ordinals = ['一', '二', '三']
let variant = 0
let activeRequest: AbortController | undefined

function cancelGeneration() {
  activeRequest?.abort()
  activeRequest = undefined
  loading.value = false
}

function drawLocal() {
  cancelGeneration()
  error.value = ''
  try {
    panels.value = renderComicPanels(quote.value.id, variant, quote.value.passageText)
    aiImage.value = ''
    announcement.value = `已绘成「${quote.value.topic}」的第 ${variant + 1} 幅场景漫画。`
  } catch {
    error.value = '浏览器暂时无法绘制画面，请再试一次。'
  }
}

function chooseQuote(event: Event) {
  const id = (event.target as HTMLSelectElement).value
  const selected = availableQuotes.value.find(item => item.id === id)
  if (!selected || selected.id === quote.value.id) return
  quote.value = selected
  variant = 0
  panels.value = []
  aiImage.value = ''
  drawLocal()
}

watch(() => props.passage?.id, () => {
  if (!props.passage) return
  quote.value = createComicQuote(props.passage)
  variant = 0
  panels.value = []
  aiImage.value = ''
  drawLocal()
})

function redraw() {
  variant += 1
  drawLocal()
}

async function drawWithAI() {
  if (loading.value) return
  const controller = new AbortController()
  activeRequest = controller
  loading.value = true
  error.value = ''
  try {
    const response = await fetch('/api/comics', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ passage_id: quote.value.id, quote: quote.value.quote }),
      signal: controller.signal,
    })
    const data = await response.json()
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '请稍后再试。')
    if (typeof data.image !== 'string' || !/^data:image\/(png|jpe?g|webp);base64,/.test(data.image)) {
      throw new Error('未能读取画面，请再试一次。')
    }
    if (controller.signal.aborted) return
    aiImage.value = data.image
    announcement.value = `「${quote.value.topic}」的 AI 漫画已绘成。`
  } catch (failure) {
    if (!controller.signal.aborted) {
      error.value = failure instanceof TypeError || failure instanceof SyntaxError
        ? '暂时无法连接绘图服务，请稍后再试。'
        : `这幅画暂未绘成。${failure instanceof Error ? failure.message : '请稍后再试。'}`
    }
  } finally {
    if (activeRequest === controller) {
      activeRequest = undefined
      loading.value = false
    }
  }
}

drawLocal()
onDeactivated(cancelGeneration)
onBeforeUnmount(cancelGeneration)
</script>

<template>
  <section class="comic-studio" aria-labelledby="comic-heading">
    <header class="studio-heading">
      <div>
        <h1 id="comic-heading">名句漫画</h1>
        <p>{{ props.passage ? '依据当前原文的语境，把章句展开为三格场景。' : '选一句经典，看它如何在三格画里发生。' }}</p>
      </div>
      <label class="quote-picker">
        <span>选读名句</span>
        <span class="picker-field"><select :value="quote.id" @change="chooseQuote">
          <option v-for="item in availableQuotes" :key="item.id" :value="item.id">{{ item.topic }} · {{ item.quote }}</option>
        </select><Icon name="chevron" :size="14" /></span>
      </label>
    </header>

    <article class="comic-sheet" aria-labelledby="comic-quote">
      <header class="quote-header">
        <span class="print-seal">{{ quote.topic }}</span>
        <div>
          <h2 id="comic-quote">{{ quote.quote }}</h2>
          <button class="source-button" type="button" :aria-label="'查看原文：' + quote.source" @click="emit('source', quote.id)"><Icon name="book" :size="15" />{{ quote.source }}<Icon name="chevron" :size="12" /></button>
          <details v-if="quote.passageText" class="source-context"><summary>本次漫画依据的原文</summary><p>{{ quote.passageText }}</p></details>
        </div>
      </header>

      <figure v-if="aiImage" class="ai-spread"><img :src="aiImage" :alt="'以「' + quote.quote + '」为题展开的三格漫画，按从左到右的顺序阅读。'"></figure>
      <ol v-else class="triptych" aria-label="三格漫画">
        <li v-for="(panel, index) in quote.panels" :key="quote.id + index">
          <figure>
            <img v-if="panels[index]" class="panel-art" :src="panels[index]" alt="">
            <figcaption><span class="panel-no" aria-hidden="true">{{ ordinals[index] }}</span><span>{{ panel.caption }}</span></figcaption>
          </figure>
        </li>
      </ol>

      <footer class="sheet-footer">
        <p>{{ aiImage ? 'AI 绘制' : '即时绘制' }}<span aria-hidden="true"> · </span>本篇为情景演绎</p>
        <div class="studio-actions">
          <button class="redraw" type="button" @click="redraw">{{ aiImage || loading ? '重绘本地场景' : '换一幅画' }}</button>
          <button v-if="aiAvailable" class="ai-draw" type="button" :disabled="loading" @click="drawWithAI">{{ loading ? '正在绘制…' : '用 AI 绘制' }}</button>
        </div>
      </footer>
    </article>
    <div aria-live="polite" role="status" class="sr-only">{{ loading ? '正在绘制 AI 漫画。' : announcement }}</div>
    <p v-if="error" class="comic-error" role="alert">{{ error }}</p>
    <div class="studio-discuss"><button type="button" :disabled="askDisabled" @click="emit('ask', `夫子，弟子读到「${quote.quote}」，该如何在生活中践行这句话？`)">就这句话请教夫子 <Icon name="arrow" :size="16" /></button></div>
  </section>
</template>

<style scoped>
.comic-studio {
  --print-ink: #303e35;
  --print-line: #cfcbbc;
  width: min(100%, 1380px);
  margin: 0 auto;
  padding: clamp(24px, 3.6vw, 52px) clamp(16px, 4.5vw, 68px) 44px;
  color: var(--print-ink);
}
.studio-heading { display: flex; align-items: end; justify-content: space-between; gap: 24px; margin-bottom: 26px; }
.studio-heading h1 { margin: 0; font: 500 clamp(32px, 3.4vw, 51px)/1.3 var(--serif); letter-spacing: .07em; }
.studio-heading p { margin: 7px 0 0; color: var(--muted); font-size: 14px; line-height: 1.8; }
.quote-picker { display: grid; gap: 7px; width: min(34%, 330px); min-width: 190px; font-size: 12px; color: var(--muted); }
.picker-field { display: flex; position: relative; align-items: center; }
.picker-field select { appearance: none; width: 100%; padding: 9px 29px 9px 12px; border: 1px solid #bebfb3; border-radius: 3px; color: var(--print-ink); background: #fffefa; font: 14px/1.5 var(--serif); text-overflow: ellipsis; cursor: pointer; }
.picker-field > svg { position: absolute; right: 10px; color: #556450; pointer-events: none; transform: rotate(90deg); }
.comic-sheet { background: #fffdf6; border: 1px solid var(--print-line); padding: clamp(18px, 2.8vw, 38px); box-shadow: 0 3px 0 -1px #f6f3e9, 0 4px 0 -1px var(--print-line); }
.quote-header { display: flex; align-items: flex-start; gap: clamp(12px, 1.5vw, 23px); margin-bottom: clamp(21px, 2.5vw, 33px); }
.quote-header h2 { font: 500 clamp(23px, 2.6vw, 40px)/1.5 var(--serif); margin: -.12em 0 6px; letter-spacing: .035em; }
.print-seal { display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; writing-mode: vertical-rl; border: 1px solid var(--accent); color: var(--accent); padding: 6px 3px 5px; font: 500 13px/1.25 var(--serif); letter-spacing: .1em; }
.source-button, .studio-discuss button { display: inline-flex; align-items: center; gap: 7px; padding: 4px 0; border: 0; background: transparent; color: #62685b; font-size: 12px; line-height: 1.7; }
.source-button:hover, .studio-discuss button:hover { color: var(--accent); text-decoration: underline; text-underline-offset: 3px; }
.triptych { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: clamp(12px, 1.6vw, 23px); margin: 0; padding: 0; list-style: none; }
.triptych figure, .ai-spread { margin: 0; }
.panel-art, .ai-spread img { display: block; width: 100%; height: auto; border: 1px solid #9b9a87; }
.triptych figcaption { display: flex; align-items: baseline; gap: 9px; margin-top: 12px; font: 500 clamp(14px, 1.25vw, 17px)/1.8 var(--serif); }
.panel-no { flex-shrink: 0; min-width: 1.65em; text-align: center; font: 500 13px/1.55 var(--serif); color: #715741; border: 1px solid #bcac95; }
.sheet-footer { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px 18px; border-top: 1px solid var(--print-line); padding-top: 15px; margin-top: 23px; }
.sheet-footer p { font-size: 12px; line-height: 1.7; color: var(--muted); margin: 0; }
.studio-actions { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.studio-actions button { min-height: 36px; padding: 6px 15px; border-radius: 3px; font-size: 13px; }
.redraw { color: #fffdf6; background: #475744; border: 1px solid #475744; }
.redraw:hover { background: #344632; }
.ai-draw { color: var(--print-ink); background: transparent; border: 1px solid #a6ad99; }
.ai-draw:hover:not(:disabled) { background: #ecefe4; }
.ai-draw:disabled { opacity: .65; }
.comic-error { font-size: 13px; color: #903b2d; line-height: 1.7; }
.studio-discuss { margin-top: 18px; text-align: right; }
.studio-discuss button { color: var(--accent); font-size: 14px; }
.studio-discuss button:disabled { opacity: .55; text-decoration: none; }
@media (max-width: 720px) {
  .studio-heading { align-items: flex-start; flex-direction: column; gap: 16px; margin-bottom: 18px; }
  .quote-picker { width: 100%; min-width: 0; }
  .triptych { grid-template-columns: 1fr; gap: 22px; }
  .triptych figcaption { margin-top: 7px; }
  .sheet-footer { align-items: flex-start; }
}
</style>
