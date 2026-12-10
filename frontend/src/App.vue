<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import Icon from './Icon.vue'
import QuestionComposer from './QuestionComposer.vue'

const ComicStudio = defineAsyncComponent(() => import('./ComicStudio.vue'))
type View = 'chat' | 'comics' | 'library'
function routeFromHash(): View {
  const hash = window.location.hash.slice(1)
  return hash === 'comics' || hash === 'library' ? hash : 'chat'
}
type Passage = { id: string; book: string; chapter: string; section: number; text: string; note?: string; source_url: string; kind: string }
type Message = { id: number; question: string; answer: string; citations: Passage[]; candidates: Passage[]; elapsed_ms: number; status: string }
type Book = { name: string; kind: string; count: number; chapters: string[] }
const view = ref<View>(routeFromHash()), busy = ref(false), error = ref(''), notice = ref('')
const cid = ref<string>(), messages = ref<Message[]>([]), pendingQuestion = ref('')
const drafts = ref<Record<string, string>>({})
const question = computed({
  get: () => drafts.value[cid.value ?? 'new'] ?? '',
  set: (value: string) => { drafts.value[cid.value ?? 'new'] = value },
})
type History = { id: string; title: string; full_title?: string; updated_at: string; message_count: number; preview: string }
const histories = ref<History[]>([]), historyQuery = ref(''), books = ref<Book[]>([])
const historyRefreshing = ref(false), historyError = ref('')
const activeBook = ref('论语'), chapter = ref(''), query = ref(''), page = ref(1), total = ref(0)
const passages = ref<Passage[]>([]), selected = ref<Passage>()
const comicPassage = ref<Passage>()
const status = ref({ comic_image_configured: false })
const initialBusy = ref(true), historyBusy = ref(false), browseBusy = ref(false)
const turns = ref<HTMLElement>(), copiedId = ref<number>(), copyingId = ref<number>()
const historyOpen = ref(false)
const pageSize = 10
const chapterQuery = ref(''), expandedNotes = ref(false)
const sourceId = ref<string>(), sourceBusy = ref(false), sourceError = ref('')
let chatController: AbortController | undefined
const isLanding = computed(() => view.value === 'chat' && !messages.value.length && !busy.value && !historyBusy.value)
function prepareQuestion(text: string) {
  if (busy.value || historyBusy.value) return
  const draft = question.value.trim()
  const prepared = draft && draft !== text ? draft + '\n\n' + text : text
  if (prepared.length > 1200) { error.value = '当前草稿较长，无法再加入这段内容。请先发送或缩短草稿，已有文字已保留。'; return }
  question.value = prepared; error.value = ''; notice.value = ''; view.value = 'chat'
  nextTick(() => document.getElementById('question')?.focus())
}
function preparePassage(p: Passage) {
  prepareQuestion('请解释《' + p.book + '》' + p.chapter + '中的这段话：' + p.text.slice(0, 850))
}
function openComic(p?: Passage) {
  comicPassage.value = p
  navigate('comics')
}
let browseVersion = 0
let copyVersion = 0
const examples = [
  { label: '读书总记不住', question: '夫子，弟子读书时常常记不牢，该怎样学习？' },
  { label: '与朋友意见不合', question: '夫子，弟子与朋友意见不合，又怕伤了和气，该如何相处？' },
  { label: '犯错后难以释怀', question: '夫子，弟子因一时冲动说错了话，一直耿耿于怀，该怎么办？' },
]
const chapters = computed(() => books.value.find(b => b.name === activeBook.value)?.chapters || [])
const filteredChapters = computed(() => chapters.value.filter(c => c.includes(chapterQuery.value.trim())))
const filteredHistories = computed(() => histories.value.filter(h => [h.full_title || h.title, h.preview].join(' ').includes(historyQuery.value.trim())))
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const resultRange = computed(() => total.value ? `${(page.value - 1) * pageSize + 1}–${Math.min(page.value * pageSize, total.value)}` : '0')
function historyDate(value: string) {
  if (!value) return ''
  const date = new Date(value.includes('T') ? value : value.replace(' ', 'T') + 'Z')
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

async function api(path: string, init?: RequestInit) {
  let response: Response
  try { response = await fetch('/api' + path, init) }
  catch (e) { if (e instanceof DOMException && e.name === 'AbortError') throw e; throw new Error('暂时无法连接服务。请检查网络连接后重试。') }
  let data
  try { data = await response.json() }
  catch (e) { if (e instanceof DOMException && e.name === 'AbortError') throw e; throw new Error('服务暂时无法响应。请稍后重试。') }
  if (!response.ok) {
    if (path === '/chat' && response.status === 503 && /密钥|检索不可用/.test(String(data.detail))) {
      throw new Error('夫子暂时无法应答，你的问题已保留。此时仍可阅读典籍和名句漫画。')
    }
    throw new Error(typeof data.detail === 'string' ? data.detail : '输入内容不符合要求，请检查后重试。')
  }
  return data
}
async function refreshHistory() { histories.value = await api('/conversations') }
function report(e: unknown) { error.value = e instanceof Error ? e.message : '请求失败，请稍后重试。' }
async function scrollEnd() {
  await nextTick()
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  turns.value?.scrollIntoView({ behavior: reduced ? 'instant' : 'smooth', block: 'end' })
}
async function send() {
  if (busy.value || historyBusy.value) return
  const input = question.value.trim()
  if (!input) return
  question.value = input; pendingQuestion.value = input; busy.value = true; error.value = ''; notice.value = ''; view.value = 'chat'
  chatController = new AbortController()
  await scrollEnd()
  try {
    const data = await api('/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: input, conversation_id: cid.value }), signal: chatController.signal })
    question.value = ''; cid.value = data.conversation_id; messages.value.push(data)
    await refreshHistory()
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') notice.value = '已停止等待，问题已保留。后台可能仍在生成，完成后可在问学记录中查看。'
    else report(e)
  }
  finally { busy.value = false; pendingQuestion.value = ''; chatController = undefined; await scrollEnd() }
}
function stopWaiting() { chatController?.abort() }
function newChat() {
  if (busy.value || historyBusy.value) return
  cid.value = undefined; messages.value = []; error.value = ''; notice.value = ''; view.value = 'chat'; copiedId.value = undefined
  nextTick(() => document.getElementById('question')?.focus())
}
async function openChat(id: string) {
  if (busy.value || historyBusy.value) return
  historyOpen.value = false; historyBusy.value = true; error.value = ''; view.value = 'chat'
  try {
    const data = await api('/conversations/' + id)
    cid.value = id; messages.value = data.messages; notice.value = ''; copiedId.value = undefined
  } catch (e) { report(e) }
  finally { historyBusy.value = false; await scrollEnd() }
}
async function browse(reset = false) {
  if (reset) page.value = 1
  const version = ++browseVersion
  browseBusy.value = true; error.value = ''
  try {
    const params = new URLSearchParams({ book: activeBook.value, chapter: chapter.value, q: query.value, page: String(page.value), page_size: String(pageSize) })
    const data = await api('/passages?' + params)
    if (version === browseVersion) { passages.value = data.items; total.value = data.total }
  } catch (e) { if (version === browseVersion) report(e) }
  finally { if (version === browseVersion) browseBusy.value = false }
}
function followHash() { view.value = routeFromHash() }
function navigate(target: View) {
  if (view.value !== target) { error.value = ''; view.value = target }
}
watch(view, (next) => {
  if (routeFromHash() !== next) window.location.hash = next
  if (next === 'library') void browse()
  window.scrollTo(0, 0)
})
async function changePage(next: number) {
  if (browseBusy.value || next < 1 || next > pageCount.value) return
  page.value = next; await browse(); await nextTick()
  document.getElementById('library-results')?.scrollIntoView({ block: 'start' })
}
async function openHistory() {
  historyOpen.value = true; historyRefreshing.value = true; historyError.value = ''
  try { await refreshHistory() }
  catch { historyError.value = '暂时无法更新问学记录，请重试。' }
  finally { historyRefreshing.value = false }
}
async function showSource(p: Passage | string) {
  const id = typeof p === 'string' ? p : p.id
  selected.value = typeof p === 'string' ? undefined : p
  sourceId.value = id; sourceBusy.value = true; sourceError.value = ''
  try {
    const data = await api('/passages/' + encodeURIComponent(id))
    if (sourceId.value === id) selected.value = data
  } catch { if (sourceId.value === id) sourceError.value = '暂时无法核对出处，请重试。' }
  finally { if (sourceId.value === id) sourceBusy.value = false }
}
function answerBlocks(answer: string) {
  return answer.replace(/\r\n?/g, '\n')
    .replace(/([。！？；])(?=(?:夫子答疑|核心理解|原文依据|现代延伸解读|资料边界|需要注意)[：:，])/g, '$1\n')
    .split(/\n+/).filter(text => text.trim()).map(text => {
      const title = text.match(/^(?:#{1,3}\s*)?(夫子答疑|核心理解|原文依据|现代延伸解读|资料边界|需要注意)(?:[：:，]\s*|\s*$)/)
      return { title: title?.[1], text: title ? text.slice(title[0].length) : text }
    })
}
function answerParts(text: string, m: Message) {
  return text.split(/(\[[^\[\]\n]+\])/g).map(text => ({ text, citation: text.startsWith('[') ? m.citations.find(p => p.id === text.slice(1, -1)) : undefined }))
}
async function copyAnswer(m: Message) {
  const version = ++copyVersion
  copyingId.value = m.id
  try {
    await navigator.clipboard.writeText(m.answer)
    copiedId.value = m.id
    window.setTimeout(() => { if (copyVersion === version) copiedId.value = undefined }, 2500)
  } catch { error.value = '浏览器未允许复制，请选中回答文字后复制。' }
  finally { copyingId.value = undefined }
}
onMounted(async () => {
  window.addEventListener('hashchange', followHash)
  if (view.value === 'library') void browse()
  try {
    const [health, catalog] = await Promise.all([api('/health'), api('/catalog')])
    status.value = health; books.value = catalog; await refreshHistory()
  } catch (e) { report(e) }
  finally { initialBusy.value = false }
})
onUnmounted(() => window.removeEventListener('hashchange', followHash))
</script>

<template>
  <div class="app-shell">
    <header class="site-header">
      <a class="brand" href="#chat" @click.prevent="navigate('chat')"><span class="seal">孔</span><span>孔子问答</span></a>
      <nav aria-label="主导航">
        <button :class="{active: view === 'chat'}" :aria-current="view === 'chat' ? 'page' : undefined" @click="navigate('chat')">与夫子对话</button>
        <button :class="{active: view === 'comics'}" :aria-current="view === 'comics' ? 'page' : undefined" @click="openComic()">名句漫画</button>
        <button :class="{active: view === 'library'}" :aria-current="view === 'library' ? 'page' : undefined" @click="navigate('library')">典籍文库</button>
      </nav>
      <div class="header-actions"><button class="history-trigger" @click="openHistory"><Icon name="clock" :size="16" />问学记录</button><button v-if="view === 'chat' && !isLanding" class="new-chat" :disabled="busy || historyBusy" @click="newChat"><Icon name="plus" :size="16" />新建问学</button></div>
    </header>
    <main>
      <section v-if="isLanding" class="landing" aria-label="与夫子对话">
        <div class="exhibition-hero">
          <img class="hero-art" src="/images/confucius-study.webp" width="1920" height="960" alt="水墨书院里，夫子在案前展读竹简" fetchpriority="high">
          <div class="hero-copy"><h1>今日，<br>有何<span>所惑？</span></h1><p class="intro">以孔子弟子的身份，向先贤询问生活中的困惑</p>
            <QuestionComposer v-model="question" :busy="busy" :locked="historyBusy" :error="error" :notice="notice" @stop="stopWaiting" @clear-error="error = ''" @submit="send()" />
            <div class="suggestions" role="group" aria-label="选一个话题"><button v-for="q in examples" :key="q.label" @click="prepareQuestion(q.question)">{{ q.label }}</button></div>
          </div>
        </div>
        <div class="art-caption"><span>孔子读书图</span><span>AI 角色演绎与绘景</span></div>
      </section>
      <section v-else-if="view === 'chat'" class="chat-page has-messages"><div class="conversation-title"><h1>与夫子对话</h1><span>AI 角色演绎</span></div>
        <div v-if="historyBusy" class="answer-skeleton" role="status" aria-label="正在读取会话"><span></span><span></span><span></span></div>
        <div v-else-if="messages.length || busy" class="thread" aria-live="polite">
          <article v-for="m in messages" :key="m.id" class="turn">
            <div class="question"><span class="question-mark">弟子</span><h2>{{ m.question }}</h2></div>
            <div class="answer-label"><span class="scholar-avatar" aria-hidden="true"><img src="/images/confucius-portrait.webp" width="640" height="800" alt=""></span><span class="guide-identity">夫子</span><span v-if="m.status !== 'ok'" class="answer-state warning">{{ m.status === 'insufficient' ? '文献所载有限' : '引用待核验' }}</span></div>
            <div class="answer"><section v-for="(block, b) in answerBlocks(m.answer)" :key="b" class="answer-section"><h3 v-if="block.title">{{ block.title }}</h3><p v-if="block.text"><template v-for="(part, i) in answerParts(block.text, m)" :key="i"><button v-if="part.citation" class="inline-citation" :aria-label="'查看引用 ' + (m.citations.findIndex(p => p.id === part.citation?.id) + 1) + '：《' + part.citation.book + '》' + part.citation.chapter + '第' + part.citation.section + '段原文'" :title="'查看《' + part.citation.book + '》' + part.citation.chapter + '原文'" @click="showSource(part.citation)">{{ m.citations.findIndex(p => p.id === part.citation?.id) + 1 }}</button><template v-else>{{ part.text }}</template></template></p></section></div>
            <details v-if="m.citations.length" class="citations"><summary>所引原文 · {{ m.citations.length }} 则</summary><div v-for="p in m.citations" :key="p.id" class="citation-row"><button class="citation-source" @click="showSource(p)"><span class="citation-title">{{ p.book }} · {{ p.chapter }} {{ p.section }}<small>{{ p.text.slice(0, 65) }}{{ p.text.length > 65 ? '…' : '' }}</small></span><Icon name="chevron" :size="14" /></button><button class="text-button citation-comic" @click="openComic(p)">生成漫画<Icon name="arrow" :size="14" /></button></div></details>
            <details v-if="m.status !== 'ok' && m.candidates?.length" class="candidates"><summary>延伸阅读</summary><button v-for="p in m.candidates" :key="p.id" class="candidate" @click="showSource(p)"><span>{{ p.book }} · {{ p.chapter }} {{ p.section }}</span>{{ p.text.slice(0, 65) }}…</button></details>
            <div class="answer-tools"><button class="text-button" :disabled="copyingId === m.id" @click="copyAnswer(m)"><Icon :name="copiedId === m.id ? 'check' : 'copy'" :size="15" /><span aria-live="polite">{{ copiedId === m.id ? '已复制' : '复制回答' }}</span></button></div>
          </article>
          <div v-if="busy" class="pending-turn"><div class="question"><span class="question-mark">弟子</span><h2>{{ pendingQuestion }}</h2></div><div class="thinking" role="status"><span class="thinking-dot"></span>夫子沉吟片刻…</div></div>
          <div ref="turns"></div>
        </div>
        <QuestionComposer v-model="question" :busy="busy" :locked="historyBusy" :error="error" :notice="notice" @stop="stopWaiting" @clear-error="error = ''" @submit="send()" />
      </section>
      <div v-if="view === 'comics' && error" class="notice error" role="alert"><span>{{ error }}</span><button @click="error = ''" aria-label="关闭错误提示"><Icon name="close" /></button></div>
      <KeepAlive><ComicStudio v-if="view === 'comics'" :passage="comicPassage" :ai-available="status.comic_image_configured" :ask-disabled="busy || historyBusy" @ask="prepareQuestion" @source="showSource" /></KeepAlive>
      <section v-if="view === 'library'" class="library">
        <div v-if="error" class="notice error" role="alert"><span>{{ error }}</span><button @click="error = ''" aria-label="关闭错误提示"><Icon name="close" /></button></div>
        <div class="library-heading"><div><h1>展卷，有所见。</h1><p>保留文献出处，在不同记述之间认识孔子。</p></div><span class="library-summary">{{ books.length }} 部典籍<span>原典 · 史传 · 后世记述</span></span></div>
        <div class="book-tabs" role="group" aria-label="选择典籍"><button v-for="b in books" :key="b.name" :class="{ selected: b.name === activeBook }" :aria-pressed="b.name === activeBook" @click="activeBook = b.name; chapter = ''; chapterQuery = ''; browse(true)"><Icon name="book" :size="19" /><span>{{ b.name }}<small>{{ b.kind }}</small></span><span class="book-count">{{ b.count }} 段</span></button></div>
        <div class="reader-layout"><aside class="chapter-nav" aria-label="章节目录"><h2>篇章目录</h2><label class="chapter-search"><span class="sr-only">查找篇章</span><input v-model="chapterQuery" type="search" placeholder="查找篇章"></label><button :class="{ selected: !chapter }" :aria-current="!chapter ? 'true' : undefined" @click="chapter = ''; browse(true)">全部篇章</button><button v-for="c in filteredChapters" :key="c" :class="{ selected: chapter === c }" :aria-current="chapter === c ? 'true' : undefined" @click="chapter = c; browse(true)">{{ c }}</button><p v-if="!filteredChapters.length" class="chapter-empty" role="status">没有匹配篇章，试试更短的词。</p></aside><div class="reader-body">
        <form class="filters" @submit.prevent="browse(true)"><label for="chapter">篇章</label><select id="chapter" v-model="chapter" @change="browse(true)"><option value="">全部篇章</option><option v-for="c in chapters" :key="c">{{ c }}</option></select><label class="search-field" for="search"><Icon name="search" :size="17" /><span class="sr-only">搜索原文或整理释义</span><input id="search" v-model="query" placeholder="搜索原文或整理释义"></label><el-button native-type="submit" :loading="browseBusy">查找</el-button><button v-if="query || chapter" type="button" class="text-button clear-filters" @click="query = ''; chapter = ''; browse(true)">重置</button></form>
        <div id="library-results" class="list-heading"><span>{{ activeBook }}<span v-if="chapter"> · {{ chapter }}</span></span><span role="status">{{ browseBusy ? '正在查阅…' : '共 ' + total + ' 段原文' }}</span></div>
        <div class="reader-toolbar"><span>第 {{ resultRange }} 段 · 第 {{ page }} / {{ pageCount }} 页</span><label class="note-toggle"><input v-model="expandedNotes" type="checkbox">展开全部释义</label><div class="page-actions"><el-button :disabled="page <= 1 || browseBusy" aria-label="上一页原文" @click="changePage(page - 1)">上一页</el-button><el-button :disabled="page >= pageCount || browseBusy" aria-label="下一页原文" @click="changePage(page + 1)">下一页</el-button></div></div>
        <div class="passage-list" :aria-busy="browseBusy">
          <template v-if="browseBusy"><div v-for="i in 3" :key="i" class="answer-skeleton" aria-hidden="true"><span></span><span></span><span></span></div></template>
          <template v-else><article v-for="p in passages" :key="p.id"><div class="passage-meta"><span>{{ p.chapter }} · {{ p.section }}</span><button class="text-button" @click="showSource(p)">查看出处<Icon name="external" :size="14" /></button></div><p class="original">{{ p.text }}</p><details v-if="p.note" :key="p.id + String(expandedNotes)" class="note passage-note" :open="expandedNotes"><summary>项目整理释义<span>非权威译注</span></summary><p>{{ p.note }}</p></details><div class="passage-actions"><button class="ask-passage text-button" @click="preparePassage(p)" :disabled="busy || historyBusy">用这段原文提问<Icon name="arrow" :size="16" /></button><button class="ask-passage text-button" @click="openComic(p)">生成这段漫画<Icon name="arrow" :size="16" /></button></div></article><div v-if="!passages.length" class="empty-results"><Icon name="search" :size="28" /><h2>没有找到相关原文</h2><p>试试更短的词语，或清除篇章和搜索条件后重新查找。</p><el-button @click="query = ''; chapter = ''; browse(true)">清除筛选</el-button></div></template>
        </div>
        <div class="pagination"><el-button :disabled="page <= 1 || browseBusy" @click="changePage(page - 1)">上一页</el-button><span>第 {{ page }} / {{ pageCount }} 页</span><el-button :disabled="page >= pageCount || browseBusy" @click="changePage(page + 1)">下一页</el-button></div>
        </div></div>
      </section>

    </main>
    <el-drawer v-model="historyOpen" title="问学记录" size="360px">
      <p class="drawer-intro">重读已有问答。每次提问独立回答，追问时请写明背景。</p>
      <p v-if="historyRefreshing" class="source-loading" role="status">正在更新记录…</p>
      <div v-if="historyError" class="notice error" role="alert"><span>{{ historyError }}</span><button class="text-button" @click="openHistory">重试</button></div>
      <label class="search-field history-search"><Icon name="search" :size="17" /><span class="sr-only">搜索问学记录</span><input v-model="historyQuery" type="search" placeholder="搜索问题或摘要"></label>
      <div class="histories"><p v-if="initialBusy">正在读取记录…</p><p v-else-if="!histories.length">还没有问学记录，从一个问题开始。</p><div v-else-if="!filteredHistories.length" class="history-empty" role="status"><p>没有匹配的问学记录。</p><button class="text-button" @click="historyQuery = ''">清除搜索</button></div>
        <button v-for="h in filteredHistories" :key="h.id" :class="{chosen: cid === h.id}" :aria-current="cid === h.id ? 'true' : undefined" :title="h.full_title || h.title" :disabled="busy || historyBusy" @click="openChat(h.id)"><span class="history-entry"><strong>{{ h.full_title || h.title }}</strong><small>{{ historyDate(h.updated_at) }} · {{ h.message_count }} 次问答</small><span v-if="h.preview" class="history-preview">{{ h.preview }}</span></span><Icon name="chevron" :size="15" /></button>
      </div>
    </el-drawer>
    <el-dialog :model-value="!!sourceId" title="原文与出处" width="min(680px, 94vw)" @close="sourceId = undefined; selected = undefined">
      <p v-if="sourceBusy" role="status" class="source-loading">正在核对出处…</p><div v-if="sourceError" class="notice error" role="alert"><span>{{ sourceError }}</span><button class="text-button" @click="sourceId && showSource(selected ?? sourceId)">重试</button></div><template v-if="selected">
      <div class="source-meta"><span>{{ selected.kind }}</span><span>{{ selected.id }}</span></div><h2>{{ selected.book }} · {{ selected.chapter }} {{ selected.section }}</h2><p class="original source-original">{{ selected.text }}</p><div v-if="selected.note" class="note"><b>项目整理释义 · 非权威译注</b><p>{{ selected.note }}</p></div><p class="source-disclaimer">章句编号依当前资料底本；长篇按项目分段编号。史传和后世记述不直接等同于孔子原话。</p><a class="source-link" :href="selected.source_url" target="_blank" rel="noopener noreferrer">查看原始资料<Icon name="external" :size="15" /></a><p class="source-version">资料保存于 GitHub 固定版本，便于核对出处。</p>
    </template></el-dialog>
  </div>
</template>
