import React, { useEffect, useMemo, useState } from 'react'
import {
  Chrome,
  PlugZap,
  Plus,
  Trash2,
  Send,
  Wand2,
  Play,
  CheckCircle2,
  AlertTriangle,
  Loader2,
  Puzzle,
  Sparkles,
  Rocket,
  Eye,
  Code2,
  Copy,
  FolderOpen,
  Download,
  FileCode2,
  RefreshCw,
  Video,
  Image as ImageIcon,
  MessageSquare,
  Volume2,
  Globe,
  Clock,
} from 'lucide-react'
import {
  api,
  buildAutomatedSkillRecipe,
  fetchInstalledReferenceSkillDetail,
  fetchInstalledReferenceSkills,
  fetchPlatforms,
  fetchPlatformTemplates,
  invokePlatformConnector,
  pollAsyncPlatformTask,
  runAutomatedSkillRecipe,
  savePlatformConnector,
  testPlatformConnector,
  triggerBrowserDownload,
} from '../api'
import Gate2XiaoiceTab from './Gate2XiaoiceTab'

const API_KIND_OPTIONS = [
  { id: 'all', label: '全部接口', icon: Globe },
  { id: 'chat', label: '对话 / 推理 LLM', icon: MessageSquare },
  { id: 'video', label: '视频生成 API (Seedance/Kling/Runway/Higgsfield)', icon: Video },
  { id: 'image', label: '生图 API (Imagen/Liblib/MJ/SD)', icon: ImageIcon },
  { id: 'audio', label: '语音 / 配音 / 音效', icon: Volume2 },
  { id: 'custom', label: '自定义网站 API', icon: PlugZap },
]

const TARGET_SITE_PRESETS = [
  {
    id: 'xiaoice',
    label: '小冰 Xiaoice (01/10/11/12 规范)',
    url: 'https://aigc-api-tool.xiaoice.com/model-call/call',
    refSkillHint: '12-小冰极速视频自动化',
    sampleGoal:
      '七栏定稿完整保留（不截断2500字）→ 编译小冰官方单任务 JSON → 英文人设走【IPN】、场景道具走【图N】→ 复用同剧标签页逐项认领防重 → 默认只填稿不提交，确认后登记 WFId 台账。',
  },
  {
    id: 'higgsfield',
    label: 'Higgsfield AI',
    url: 'https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm',
    refSkillHint: '',
    sampleGoal:
      '提炼高张力电影运镜英文提示词并挂载人物/场景参考图，复用已登录的 Higgsfield 页面自动填入草稿并等待导演确认。',
  },
  {
    id: 'liblib',
    label: 'LiblibAI 哩布哩布',
    url: 'https://www.liblib.tv/',
    refSkillHint: '',
    sampleGoal:
      '适配 Liblib 生图/视频工作流参数，检测浏览器登录态，自动打开工作台并填入正负向提示词与参考资产图。',
  },
  {
    id: 'custom_url',
    label: '自定义任意网站 URL',
    url: '',
    refSkillHint: '',
    sampleGoal:
      '打开目标网站并检测登录状态，定位主提示词输入框与参考图上传控件，安全注入提示词草稿并生成执行回执。',
  },
]

export default function AutomationHubTab({
  projectId,
  project,
  segments,
  incomingPrompt = '',
  incomingAssets = [],
  onRefresh,
}) {
  const [subTab, setSubTab] = useState('skills') // skills | platforms | xiaoice | browser
  const [apiKindFilter, setApiKindFilter] = useState('all')
  const [platforms, setPlatforms] = useState([])
  const [platformTemplates, setPlatformTemplates] = useState([])
  const [installedSkills, setInstalledSkills] = useState([])
  const [extBridge, setExtBridge] = useState(null)
  const [extGuide, setExtGuide] = useState(null)
  const [hostedStatus, setHostedStatus] = useState(null)
  const [recipes, setRecipes] = useState([])

  const [promptBox, setPromptBox] = useState(incomingPrompt || '')
  const [stagedAssets, setStagedAssets] = useState(incomingAssets || [])
  const [busyKey, setBusyKey] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [inspectResults, setInspectResults] = useState({})
  const [apiCallResult, setApiCallResult] = useState(null)

  // Async Task Polling state
  const [activeTaskPoll, setActiveTaskPoll] = useState({
    platformId: '',
    taskId: '',
    statusUrl: '',
    result: null,
  })

  // Add / Edit Universal API Connector Form
  const [showAddPlatform, setShowAddPlatform] = useState(false)
  const [platForm, setPlatForm] = useState({
    name: '',
    api_kind: 'video', // chat | video | image | audio | custom
    category: 'video_api',
    connection_mode: 'hybrid',
    web_url: '',
    api_endpoint: '',
    http_method: 'POST',
    auth_type: 'bearer',
    api_key: '',
    default_model: '',
    is_paid_api: true,
    async_polling: true,
    status_endpoint: '',
    task_id_path: 'data.task_id',
    status_path: 'data.status',
    result_url_path: 'data.video_url',
    body_template: '{"prompt": "{{prompt}}", "model": "{{model}}", "images": {{images}}}',
    notes: '',
  })
  const [inlineTestRes, setInlineTestRes] = useState(null)
  const [confirmPaidApiCall, setConfirmPaidApiCall] = useState(false)

  // Skill Automation Builder state
  const [builderPlatId, setBuilderPlatId] = useState('xiaoice')
  const [builderTargetUrl, setBuilderTargetUrl] = useState('https://aigc-api-tool.xiaoice.com/model-call/call')
  const [builderName, setBuilderName] = useState('')
  const [builderGoal, setBuilderGoal] = useState(TARGET_SITE_PRESETS[0].sampleGoal)
  const [selectedRefSkillId, setSelectedRefSkillId] = useState('')
  const [builderRefSkillMd, setBuilderRefSkillMd] = useState('')
  const [showRefSkillBox, setShowRefSkillBox] = useState(false)
  const [builderPreferApi, setBuilderPreferApi] = useState(false)

  // Execution options
  const [execChannel, setExecChannel] = useState('auto') // auto | managed_browser | chrome_extension | api
  const [confirmPaidSubmit, setConfirmPaidSubmit] = useState(false)
  const [expandedRecipeId, setExpandedRecipeId] = useState('')
  const [exportedSkillMap, setExportedSkillMap] = useState({})
  const [runResults, setRunResults] = useState({})

  // Quick open custom URL in hosted browser
  const [quickOpenUrl, setQuickOpenUrl] = useState('https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm')

  useEffect(() => {
    if (incomingPrompt) setPromptBox(incomingPrompt)
  }, [incomingPrompt])

  useEffect(() => {
    if (incomingAssets?.length) setStagedAssets(incomingAssets)
  }, [incomingAssets])

  async function loadAll() {
    const [pRes, rRes, tplRes, skRes, hostRes, guideRes] = await Promise.all([
      fetchPlatforms().catch(() => ({ platforms: [], extension_bridge: null })),
      api('/api/automation/recipes').catch(() => ({ recipes: [] })),
      fetchPlatformTemplates().catch(() => ({ templates: [] })),
      fetchInstalledReferenceSkills().catch(() => ({ skills: [] })),
      api('/api/browser/hosted-status').catch(() => null),
      api('/api/bridge/extension/guide').catch(() => null),
    ])
    setPlatforms(pRes.platforms || [])
    setExtBridge(pRes.extension_bridge || null)
    setRecipes(rRes.recipes || [])
    const tpls = Array.isArray(tplRes) ? tplRes : tplRes?.templates || pRes.templates || []
    setPlatformTemplates(tpls)
    const skList = Array.isArray(skRes) ? skRes : skRes?.skills || []
    setInstalledSkills(skList)
    if (hostRes) setHostedStatus(hostRes)
    if (guideRes) setExtGuide(guideRes)
  }

  useEffect(() => {
    loadAll()
  }, [])

  const filteredPlatforms = useMemo(() => {
    if (apiKindFilter === 'all') return platforms
    return platforms.filter((p) => {
      const kind = (p.api_kind || p.category || '').toLowerCase()
      if (apiKindFilter === 'chat') return kind.includes('chat') || kind.includes('llm')
      if (apiKindFilter === 'video')
        return kind.includes('video') || ['xiaoice', 'higgsfield', 'kling', 'runway', 'seedance'].some((x) => p.id?.includes(x))
      if (apiKindFilter === 'image')
        return kind.includes('image') || ['liblib', 'imagen', 'mj', 'sd'].some((x) => p.id?.includes(x))
      if (apiKindFilter === 'audio') return kind.includes('audio') || kind.includes('tts')
      return kind.includes('custom') || !p.builtin
    })
  }, [platforms, apiKindFilter])

  async function handleImportInstalledSkill(skillId) {
    setSelectedRefSkillId(skillId)
    if (!skillId) return
    setBusyKey('import_skill')
    setErr('')
    try {
      const detail = await fetchInstalledReferenceSkillDetail(skillId)
      const content = detail?.content || detail?.skill_md || ''
      if (content) {
        setBuilderRefSkillMd(content.slice(0, 8000))
        setShowRefSkillBox(true)
        setMsg(`已导入本机技能「${detail.name || skillId}」的 SKILL.md 作为自动化构建参考！`)
      }
    } catch (e) {
      setErr(`读取参考 SKILL.md 失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  function selectTargetPreset(preset) {
    if (preset.id === 'custom_url') {
      setBuilderPlatId('')
      setBuilderTargetUrl('')
    } else {
      const matched = platforms.find((p) => p.id.includes(preset.id))
      setBuilderPlatId(matched ? matched.id : preset.id)
      setBuilderTargetUrl(preset.url)
    }
    setBuilderGoal(preset.sampleGoal)
    if (preset.refSkillHint) {
      const foundSkill = installedSkills.find(
        (s) => (s.id || s.name || '').includes(preset.refSkillHint)
      )
      if (foundSkill) {
        handleImportInstalledSkill(foundSkill.id || foundSkill.name)
      }
    }
  }

  function applyKindPresetToForm(kind) {
    const defaultsByKind = {
      chat: {
        api_kind: 'chat',
        category: 'llm_api',
        connection_mode: 'api',
        async_polling: false,
        is_paid_api: false,
        default_model: 'deepseek-chat',
        body_template: '{"model": "{{model}}", "messages": [{"role": "user", "content": "{{prompt}}"}]}',
      },
      video: {
        api_kind: 'video',
        category: 'video_api',
        connection_mode: 'hybrid',
        async_polling: true,
        is_paid_api: true,
        default_model: 'seedance-2.5-pro',
        task_id_path: 'data.task_id',
        status_path: 'data.status',
        result_url_path: 'data.video_url',
        body_template: '{"model": "{{model}}", "prompt": "{{prompt}}", "images": {{images}}, "aspect_ratio": "9:16"}',
      },
      image: {
        api_kind: 'image',
        category: 'image_api',
        connection_mode: 'hybrid',
        async_polling: false,
        is_paid_api: true,
        default_model: 'gemini-3-pro-image-preview',
        task_id_path: 'data.task_id',
        status_path: 'data.status',
        result_url_path: 'data.image_url',
        body_template: '{"model": "{{model}}", "prompt": "{{prompt}}", "aspect_ratio": "9:16"}',
      },
      audio: {
        api_kind: 'audio',
        category: 'audio_api',
        connection_mode: 'api',
        async_polling: false,
        is_paid_api: true,
        default_model: 'eleven_multilingual_v2',
        body_template: '{"text": "{{prompt}}", "model_id": "{{model}}"}',
      },
      custom: {
        api_kind: 'custom',
        category: 'custom_api',
        connection_mode: 'hybrid',
        async_polling: false,
        is_paid_api: false,
        default_model: '',
        body_template: '{"prompt": "{{prompt}}", "script": "{{script}}", "images": {{images}}}',
      },
    }
    setPlatForm((prev) => ({ ...prev, ...(defaultsByKind[kind] || defaultsByKind.custom) }))
  }

  async function launchHostedChrome(urls = []) {
    setBusyKey('launch_chrome')
    setErr('')
    setMsg('')
    try {
      const res = await api('/api/cdp/launch-studio-chrome', {
        method: 'POST',
        body: JSON.stringify({ project_id: projectId, urls, port: 9222 }),
      })
      setMsg(res.message || '已启动 9222 托管登录浏览器，正常登录一次后即可持久托管复用！')
      await loadAll()
      onRefresh?.()
    } catch (e) {
      setErr(`启动托管浏览器失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function openCustomUrlInHostedBrowser(url) {
    if (!url.trim()) return
    setBusyKey('open_url')
    setErr('')
    try {
      const res = await api('/api/browser/open-url', {
        method: 'POST',
        body: JSON.stringify({ url: url.trim(), background: false }),
      }).catch(() =>
        api('/api/cdp/launch-studio-chrome', {
          method: 'POST',
          body: JSON.stringify({ project_id: projectId, urls: [url.trim()], port: 9222 }),
        })
      )
      setMsg(res.message || `已在托管浏览器打开：${url}`)
      await loadAll()
    } catch (e) {
      setErr(`打开网页失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function openManagedSite(platId) {
    setBusyKey(`open:${platId}`)
    setErr('')
    setMsg('')
    try {
      const res = await api(`/api/platforms/${platId}/open-browser`, { method: 'POST' })
      setMsg(res.message)
      await loadAll()
    } catch (e) {
      setErr(`托管打开失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function inspectSite(platId) {
    setBusyKey(`inspect:${platId}`)
    setErr('')
    try {
      const res = await api(`/api/platforms/${platId}/inspect-browser`)
      setInspectResults((prev) => ({ ...prev, [platId]: res }))
      setMsg(res.message)
    } catch (e) {
      setErr(`检测登录态失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function fillBrowserPrompt(platId) {
    const text = promptBox.trim() || '电影感竖屏短剧镜头：雨夜落地窗前男女主对峙特写，9:16'
    setBusyKey(`fill:${platId}`)
    setErr('')
    setMsg('')
    try {
      const imagePaths = stagedAssets.map((a) => a.path).filter(Boolean)
      const res = await api(`/api/platforms/${platId}/fill-browser`, {
        method: 'POST',
        body: JSON.stringify({
          prompt: text,
          images: imagePaths,
          confirm_submit: false,
        }),
      })
      setMsg(res.message || '已将提示词注入托管网页草稿框（默认只填稿不扣费提交）')
    } catch (e) {
      setErr(`注入草稿失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function pushViaChromeExtension() {
    const text = promptBox.trim() || '电影感竖屏短剧镜头：雨夜落地窗前男女主对峙特写，9:16'
    setBusyKey('ext_push')
    setErr('')
    try {
      const res = await api('/api/bridge/extension/push-prompt', {
        method: 'POST',
        body: JSON.stringify({ prompt: text, platform_id: builderPlatId || 'active_tab' }),
      })
      setMsg(res.message || '已将提示词推送到 Chrome 扩展桥接队列！')
      await loadAll()
    } catch (e) {
      setErr(`Chrome 扩展投递失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function runPlatformApiAction(plat, { dryRun = true } = {}) {
    setBusyKey(`api:${plat.id}:${dryRun}`)
    setErr('')
    setMsg('')
    setApiCallResult(null)
    try {
      const imagePaths = stagedAssets.map((a) => a.path).filter(Boolean)
      const payload = {
        prompt: promptBox.trim() || '请返回状态以验证 API 连通性',
        images: imagePaths,
        api_kind: plat.api_kind || 'custom',
        dry_run: dryRun,
        confirm: !dryRun && confirmPaidApiCall,
        confirm_paid: !dryRun && confirmPaidApiCall,
      }
      const res = dryRun
        ? await testPlatformConnector(plat.id, payload)
        : await invokePlatformConnector(plat.id, payload)
      setApiCallResult(res)
      if (res?.task_id) {
        setActiveTaskPoll({
          platformId: plat.id,
          taskId: res.task_id,
          statusUrl: res.status_url || '',
          result: res,
        })
      }
      setMsg(
        dryRun
          ? `Dry-Run 请求报文预览就绪：${plat.name}（零扣费）`
          : `API 调用完成：${plat.name} 返回 HTTP ${res.status_code ?? '—'}` +
              (res.task_id ? ` · 异步任务 ID: ${res.task_id}` : '')
      )
    } catch (e) {
      setErr(`API 操作提示：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function handlePollAsyncTask() {
    if (!activeTaskPoll.taskId.trim()) return
    setBusyKey('poll_task')
    setErr('')
    try {
      const res = await pollAsyncPlatformTask(activeTaskPoll.platformId, {
        task_id: activeTaskPoll.taskId.trim(),
        status_url: activeTaskPoll.statusUrl.trim(),
      })
      setActiveTaskPoll((prev) => ({ ...prev, result: res }))
      setMsg(
        `异步任务轮询结果：状态=${res.status || '查询完成'}` +
          (res.result_url ? ` · 成片地址已返回` : '')
      )
    } catch (e) {
      setErr(`轮询异步任务失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function testInlinePlatformDraft() {
    setBusyKey('test_inline')
    setInlineTestRes(null)
    setErr('')
    try {
      const res = await testPlatformConnector('', {
        inline_config: platForm,
        prompt: promptBox.trim() || 'Dry-run preview from ZXX Drama Studio',
        images: stagedAssets.map((a) => a.path).filter(Boolean),
        dry_run: true,
      })
      setInlineTestRes(res)
    } catch (e) {
      setInlineTestRes({ ok: false, error: e.message })
    } finally {
      setBusyKey('')
    }
  }

  async function saveNewPlatform(e) {
    e.preventDefault()
    setBusyKey('save_plat')
    setErr('')
    try {
      await savePlatformConnector({
        ...platForm,
        poll_url_template: platForm.status_endpoint || platForm.poll_url_template || '',
      })
      setShowAddPlatform(false)
      setInlineTestRes(null)
      setMsg(`已保存【${platForm.api_kind}】API 连接器「${platForm.name}」`)
      await loadAll()
    } catch (e2) {
      setErr(`保存连接器失败：${e2.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function removePlatform(platId) {
    try {
      await api(`/api/platforms/${platId}`, { method: 'DELETE' })
      setMsg('已移除自定义连接器')
      await loadAll()
    } catch (e) {
      setErr(e.message)
    }
  }

  async function buildSkillRecipe(e) {
    e.preventDefault()
    if (!builderGoal.trim()) return
    setBusyKey('build_skill')
    setErr('')
    setMsg('')
    try {
      const res = await buildAutomatedSkillRecipe({
        platform_id: builderPlatId,
        target_url: builderTargetUrl.trim(),
        name: builderName.trim(),
        skill_goal: builderGoal.trim(),
        reference_skill_id: selectedRefSkillId,
        reference_skill_md: builderRefSkillMd.trim(),
        use_api_if_available: builderPreferApi,
      })
      setBuilderName('')
      if (res?.recipe?.id) {
        setExpandedRecipeId(res.recipe.id)
      }
      setMsg(
        `已自动搭建并保存自动化 Skill「${res.recipe.name}」（共 ${res.recipe.steps?.length || 0} 个标准步骤）`
      )
      await loadAll()
    } catch (e2) {
      setErr(`自动搭建 Skill 失败：${e2.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function runSkillRecipe(recipeId, dryRun = true) {
    setBusyKey(`run:${recipeId}:${dryRun}`)
    setErr('')
    setMsg('')
    try {
      const imagePaths = stagedAssets.map((a) => a.path).filter(Boolean)
      const res = await runAutomatedSkillRecipe(recipeId, {
        input_text:
          promptBox.trim() ||
          '【场景】雨夜顶层落地窗前【人设】沈清歌雾霾蓝风衣、陆景深深灰西装【精准时间码】00:00-00:05 推镜特写眼神交锋，9:16竖屏电影感',
        images: imagePaths,
        asset_images: stagedAssets,
        execution_channel: execChannel,
        dry_run: dryRun,
        confirm_submit: !dryRun && confirmPaidSubmit,
      })
      setRunResults((prev) => ({ ...prev, [recipeId]: res }))
      setMsg(
        `${dryRun ? 'Dry-Run 安全预演完成' : '托管自动化执行完成'}：${res.recipe_name || recipeId}`
      )
    } catch (e) {
      setErr(`执行自动化 Skill 失败：${e.message}`)
    } finally {
      setBusyKey('')
    }
  }

  async function toggleInspectSkillMd(recipe) {
    if (expandedRecipeId === recipe.id) {
      setExpandedRecipeId('')
      return
    }
    setExpandedRecipeId(recipe.id)
    if (!recipe.skill_md && !exportedSkillMap[recipe.id]) {
      try {
        const exp = await api(`/api/automation/recipes/${recipe.id}/export`)
        setExportedSkillMap((prev) => ({ ...prev, [recipe.id]: exp }))
      } catch {
        // ignore
      }
    }
  }

  async function removeRecipe(recipeId) {
    try {
      await api(`/api/automation/recipes/${recipeId}`, { method: 'DELETE' })
      await loadAll()
    } catch (e) {
      setErr(e.message)
    }
  }

  function copyText(txt, label = '内容') {
    if (!txt) return
    navigator.clipboard
      ?.writeText(txt)
      .then(() => setMsg(`已复制${label}到剪贴板`))
      .catch(() => {})
  }

  async function openExtensionInFinder() {
    const dir = extGuide?.extension_dir || extBridge?.extension_dir
    if (!dir) return
    try {
      await api('/api/open-in-finder', {
        method: 'POST',
        body: JSON.stringify({ path: dir }),
      })
      setMsg(`已在 Finder 打开 Chrome 扩展目录：${dir}`)
    } catch (e) {
      setErr(`打开目录失败：${e.message}`)
    }
  }

  const extensionDir =
    extGuide?.extension_dir ||
    extBridge?.extension_dir ||
    '/Users/zhaoxiaoxi/Desktop/AI短剧制作/02_Antigravity制作/ZXX_Drama_Studio/zxx-drama-studio/chrome-extension'

  return (
    <div className="space-y-4">
      {/* Top Sub-Navigation */}
      <div className="studio-panel flex flex-wrap items-center justify-between gap-2 rounded-2xl p-3">
        <div className="flex flex-wrap gap-1.5">
          {[
            { id: 'skills', label: '自动化 Skill 搭建与多站执行（小冰 / Higgsfield / Liblib）', icon: Wand2 },
            { id: 'platforms', label: '全品类 API 中心（对话 / 视频 / 生图 / 语音 / 自定义）', icon: PlugZap },
            { id: 'xiaoice', label: '小冰 01/10/11/12 批量 JSON 与 WFId 台账', icon: Rocket },
            { id: 'browser', label: '登录态托管浏览器 & Chrome 插件指南', icon: Chrome },
          ].map((t) => {
            const Icon = t.icon
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setSubTab(t.id)}
                className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                  subTab === t.id ? 'btn-sapphire' : 'btn-ceramic'
                }`}
              >
                <Icon className="h-3.5 w-3.5" /> {t.label}
              </button>
            )
          })}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={busyKey === 'launch_chrome'}
            onClick={() =>
              launchHostedChrome([
                'https://aigc-api-tool.xiaoice.com/model-call/call',
                'https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm',
                'https://www.liblib.tv/',
              ])
            }
            className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold text-blue-700"
          >
            <Chrome className="h-3.5 w-3.5 text-blue-600" /> 打开托管登录浏览器
          </button>
          {subTab === 'platforms' && (
            <button
              type="button"
              onClick={() => setShowAddPlatform((v) => !v)}
              className="btn-sapphire flex items-center gap-1 rounded-xl px-3 py-1.5 text-xs font-semibold"
            >
              <Plus className="h-3.5 w-3.5" /> 接入新 API / 网站
            </button>
          )}
        </div>
      </div>

      {msg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-900">
          {msg}
        </div>
      )}
      {err && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-800">
          {err}
        </div>
      )}

      {/* Shared Payload Staging Box */}
      {subTab !== 'xiaoice' && (
        <div className="studio-panel rounded-2xl p-4 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="font-bold text-slate-900">待投递 / 待自动化执行的提示词与资产载荷</span>
              {stagedAssets.length > 0 && (
                <span className="rounded-full bg-blue-50 px-2.5 py-0.5 font-mono text-[10px] font-bold text-blue-700">
                  已随附 {stagedAssets.length} 张参考图
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={busyKey === 'ext_push'}
                onClick={pushViaChromeExtension}
                className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold text-blue-700"
              >
                <Puzzle className="h-3 w-3" /> 推送到 Chrome 扩展当前页
              </button>
              <span className="font-mono text-[11px] text-slate-400">{promptBox.length} 字符</span>
            </div>
          </div>
          <textarea
            rows={3}
            value={promptBox}
            onChange={(e) => setPromptBox(e.target.value)}
            placeholder="从「01 高自由创作台」一键推送过来，或在此粘贴任意提示词，用于驱动自动化 Skill、测试视频/生图 API 或填入托管浏览器..."
            className="input-ceramic w-full rounded-xl p-2.5 font-mono text-xs"
          />
        </div>
      )}

      {/* SUB-TAB 1: AUTOMATED SKILL BUILDER & MULTI-SITE EXECUTOR */}
      {subTab === 'skills' && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Left: Automated Skill Scaffolder with Installed Skill Importer */}
          <form onSubmit={buildSkillRecipe} className="studio-panel rounded-2xl p-4 space-y-3 text-xs lg:col-span-5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-blue-600" />
                <h3 className="text-sm font-bold text-slate-900">输入相关 Skill · 自动搭建跨网站执行流</h3>
              </div>
              <span className="rounded-full bg-blue-50 px-2 py-0.5 font-mono text-[10px] font-bold text-blue-700">
                支持导入既有 SKILL.md
              </span>
            </div>

            {/* Quick Target Site Pills */}
            <div className="space-y-1.5">
              <label className="text-[11px] font-semibold text-slate-700">1. 选择目标网站（小冰 / Higgsfield / Liblib / 任意 URL）</label>
              <div className="grid grid-cols-2 gap-1.5">
                {TARGET_SITE_PRESETS.map((preset) => {
                  const active =
                    preset.id === 'custom_url'
                      ? !builderPlatId && !builderTargetUrl
                      : builderTargetUrl === preset.url || builderPlatId.includes(preset.id)
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      onClick={() => selectTargetPreset(preset)}
                      className={`rounded-xl border px-2.5 py-2 text-left text-[11px] font-semibold transition ${
                        active
                          ? 'border-blue-500 bg-blue-50/90 text-blue-800 shadow-2xs'
                          : 'border-slate-200 bg-white/80 text-slate-700 hover:border-blue-300'
                      }`}
                    >
                      {preset.label}
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Installed Reference Skill Importer (01 / 10 / 11 / 12 etc.) */}
            <div className="surface-recessed rounded-xl p-2.5 space-y-1.5">
              <label className="text-[11px] font-bold text-blue-900">
                一键导入本机已安装的自动化 Skill 作为参考模板（01 / 10 / 11 / 12）：
              </label>
              <select
                value={selectedRefSkillId}
                onChange={(e) => handleImportInstalledSkill(e.target.value)}
                className="input-ceramic w-full rounded-lg px-2.5 py-1.5 font-mono text-[11px] text-blue-800"
              >
                <option value="">-- 选择已安装的参考 SKILL.md（可选）--</option>
                {(installedSkills.length > 0
                  ? installedSkills
                  : [
                      { id: '10-小冰视频批量执行', name: '10-小冰视频批量执行（官方JSON导入+认领防重）' },
                      { id: '11-小冰自动制作执行', name: '11-小冰自动制作执行（全自动表单协同）' },
                      { id: '12-小冰极速视频自动化', name: '12-小冰极速视频自动化（主备双引擎+WFId交付）' },
                      { id: '01-短剧全流程制作总控', name: '01-短剧全流程制作总控（全链路标准闭环）' },
                    ]
                ).map((sk) => {
                  const sid = sk.id || sk.skill_id || sk.name
                  return (
                    <option key={sid} value={sid}>
                      {sk.name || sid}
                    </option>
                  )
                })}
              </select>
            </div>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <div>
                <label className="font-medium text-slate-700">目标网站 URL</label>
                <input
                  value={builderTargetUrl}
                  onChange={(e) => setBuilderTargetUrl(e.target.value)}
                  placeholder="https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm"
                  className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2 font-mono text-[11px] text-blue-700"
                />
              </div>
              <div>
                <label className="font-medium text-slate-700">新建自动化 Skill 名称</label>
                <input
                  value={builderName}
                  onChange={(e) => setBuilderName(e.target.value)}
                  placeholder="如：Higgsfield 竖屏运镜自动填单"
                  className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2"
                />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between">
                <label className="font-medium text-slate-700">2. 输入自动化 Skill 规则与动作目标 *</label>
                <button
                  type="button"
                  onClick={() => setShowRefSkillBox((v) => !v)}
                  className="text-[11px] font-semibold text-blue-600 hover:underline"
                >
                  {showRefSkillBox ? '收起参考 SKILL.md 正文' : '+ 查看/粘贴参考 SKILL.md'}
                </button>
              </div>
              <textarea
                rows={4}
                required
                value={builderGoal}
                onChange={(e) => setBuilderGoal(e.target.value)}
                placeholder="描述此自动化 Skill 要完成的提示词编译、英文人设/场景/道具绑定与托管页面动作..."
                className="input-ceramic mt-1 w-full rounded-xl p-2.5 leading-relaxed"
              />
            </div>

            {showRefSkillBox && (
              <div>
                <label className="text-[11px] font-medium text-slate-600">参考 SKILL.md 规范正文</label>
                <textarea
                  rows={4}
                  value={builderRefSkillMd}
                  onChange={(e) => setBuilderRefSkillMd(e.target.value)}
                  placeholder="已导入或手动粘贴的参考 SKILL.md..."
                  className="input-ceramic mt-1 w-full rounded-xl p-2 font-mono text-[11px]"
                />
              </div>
            )}

            <label className="flex items-center gap-2 text-[11px] text-slate-700">
              <input
                type="checkbox"
                checked={builderPreferApi}
                onChange={(e) => setBuilderPreferApi(e.target.checked)}
              />
              若该平台已配置 HTTP API，优先编译为 API 直调步骤
            </label>

            <button
              type="submit"
              disabled={busyKey === 'build_skill'}
              className="btn-sapphire flex w-full items-center justify-center gap-2 rounded-xl py-2.5 text-xs font-bold"
            >
              {busyKey === 'build_skill' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}
              一键搭建并保存自动化 Skill
            </button>
          </form>

          {/* Right: Built-in & Custom Automated Skills Runner */}
          <div className="space-y-3 lg:col-span-7">
            {/* Execution Channel & Safe Guard Bar */}
            <div className="studio-panel flex flex-wrap items-center justify-between gap-2.5 rounded-2xl px-4 py-3 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-bold text-slate-800">托管执行通道：</span>
                <select
                  value={execChannel}
                  onChange={(e) => setExecChannel(e.target.value)}
                  className="input-ceramic rounded-lg px-2.5 py-1 text-xs font-semibold text-blue-700"
                >
                  <option value="auto">智能托管路由（优先复用 9222 已登录同剧页面）</option>
                  <option value="managed_browser">9222 托管登录浏览器 (CDP)</option>
                  <option value="chrome_extension">日常 Google Chrome 伴侣插件</option>
                  <option value="api">纯 HTTP API 接口调用</option>
                </select>
              </div>
              <label className="flex items-center gap-1.5 text-[11px] font-medium text-slate-600">
                <input
                  type="checkbox"
                  checked={confirmPaidSubmit}
                  onChange={(e) => setConfirmPaidSubmit(e.target.checked)}
                />
                获准点击最终提交（默认关闭，严格只填草稿防误扣费）
              </label>
            </div>

            {recipes.map((r) => {
              const rr = runResults[r.id]
              const expanded = expandedRecipeId === r.id
              const exported = exportedSkillMap[r.id]
              const skillMdText = r.skill_md || exported?.skill_md || ''

              return (
                <div key={r.id} className="studio-panel rounded-2xl p-4 space-y-3 text-xs">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded bg-blue-100 px-2 py-0.5 font-mono text-[10px] font-bold text-blue-800">
                          {r.platform_id || 'custom'}
                        </span>
                        <span className="text-sm font-bold text-slate-900">{r.name}</span>
                        {r.builtin && (
                          <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700">
                            预置就绪
                          </span>
                        )}
                      </div>
                      {r.target_url && (
                        <div className="mt-0.5 truncate font-mono text-[10px] text-blue-600">{r.target_url}</div>
                      )}
                      <p className="mt-1 text-[11px] text-slate-600">{r.description}</p>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => toggleInspectSkillMd(r)}
                        className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-medium"
                      >
                        <FileCode2 className="h-3 w-3 text-blue-600" /> {expanded ? '收起规范' : 'SKILL.md'}
                      </button>
                      <button
                        type="button"
                        disabled={busyKey === `run:${r.id}:true`}
                        onClick={() => runSkillRecipe(r.id, true)}
                        className="btn-ceramic flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-semibold text-blue-700"
                      >
                        {busyKey === `run:${r.id}:true` ? (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        ) : (
                          <Code2 className="h-3 w-3" />
                        )}
                        Dry-Run 预演
                      </button>
                      <button
                        type="button"
                        disabled={busyKey === `run:${r.id}:false`}
                        onClick={() => runSkillRecipe(r.id, false)}
                        className="btn-sapphire flex items-center gap-1 rounded-lg px-3 py-1.5 text-[11px] font-semibold"
                      >
                        {busyKey === `run:${r.id}:false` ? (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        ) : (
                          <Play className="h-3 w-3" />
                        )}
                        托管填稿执行
                      </button>
                      {!r.builtin && (
                        <button
                          type="button"
                          onClick={() => removeRecipe(r.id)}
                          className="text-slate-400 hover:text-rose-600"
                          title="删除自定义 Skill"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Step Chips */}
                  <div className="flex flex-wrap gap-1.5">
                    {(r.steps || []).map((st, idx) => (
                      <span
                        key={idx}
                        className="surface-recessed rounded-lg px-2.5 py-1 text-[11px] text-slate-700"
                      >
                        <strong className="font-mono text-blue-700">{idx + 1}.</strong> {st.title || st.action}
                      </span>
                    ))}
                  </div>

                  {expanded && (
                    <div className="surface-recessed space-y-2 rounded-xl p-3">
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-[11px] font-bold text-blue-800">
                          自动生成的 SKILL.md &amp; JSON 工作流
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            copyText(skillMdText || JSON.stringify(r, null, 2), '自动化 SKILL.md')
                          }
                          className="btn-ceramic flex items-center gap-1 rounded px-2 py-0.5 text-[10px]"
                        >
                          <Copy className="h-3 w-3" /> 复制 SKILL.md
                        </button>
                      </div>
                      <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-white p-2.5 font-mono text-[11px] text-slate-700">
                        {skillMdText || JSON.stringify(r.steps || r, null, 2)}
                      </pre>
                    </div>
                  )}

                  {rr && (
                    <div className="space-y-1.5 rounded-xl border border-blue-200/80 bg-blue-50/45 p-3">
                      <div className="flex items-center justify-between text-[11px] font-semibold">
                        <span className={rr.ok ? 'text-emerald-700' : 'text-amber-700'}>
                          {rr.dry_run ? 'Dry-Run 演练报告' : '托管执行回执'} ·{' '}
                          {rr.ok ? '全部步骤就绪' : '部分环节提示'}
                        </span>
                        <span className="font-mono text-[10px] text-slate-400">{rr.executed_at}</span>
                      </div>
                      {(rr.steps || []).map((st, idx) => (
                        <div
                          key={idx}
                          className="flex items-start gap-2 rounded-lg bg-white/95 px-2.5 py-1.5 text-[11px]"
                        >
                          {st.ok ? (
                            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                          ) : (
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                          )}
                          <div className="min-w-0 flex-1">
                            <div className="font-semibold text-slate-800">{st.title || st.action}</div>
                            <div className="whitespace-pre-wrap break-words text-slate-600">
                              {st.error || st.output || st.detail}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* SUB-TAB 2: UNIVERSAL MULTI-KIND API HUB (chat | video | image | audio | custom) + ASYNC POLLING */}
      {subTab === 'platforms' && (
        <div className="space-y-4">
          {/* API Kind Filter Bar + Paid Guard Toggle */}
          <div className="studio-panel flex flex-wrap items-center justify-between gap-2 rounded-2xl p-3 text-xs">
            <div className="flex flex-wrap gap-1.5">
              {API_KIND_OPTIONS.map((k) => {
                const Icon = k.icon
                return (
                  <button
                    key={k.id}
                    type="button"
                    onClick={() => setApiKindFilter(k.id)}
                    className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-[11px] font-semibold transition ${
                      apiKindFilter === k.id ? 'btn-sapphire' : 'btn-ceramic'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" /> {k.label}
                  </button>
                )
              })}
            </div>
            <label className="flex items-center gap-1.5 text-[11px] font-medium text-slate-600">
              <input
                type="checkbox"
                checked={confirmPaidApiCall}
                onChange={(e) => setConfirmPaidApiCall(e.target.checked)}
              />
              确认放行付费视频/生图 API 真实扣费调用（默认仅 Dry-Run 预览保护）
            </label>
          </div>

          {/* Add Universal API Connector Form */}
          {showAddPlatform && (
            <form onSubmit={saveNewPlatform} className="studio-panel rounded-2xl p-5 space-y-3.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-sm font-bold text-slate-900">
                    自由接入全品类 API（对话 LLM / 视频生成 / 生图 / 语音 / 自定义网站接口）
                  </div>
                  <p className="text-[11px] text-slate-500">
                    支持同步返回与异步任务轮询（提交返回 <code className="font-mono">task_id</code> → 按{' '}
                    <code className="font-mono">status_path</code> / <code className="font-mono">result_url_path</code> 追踪成片）
                  </p>
                </div>
                {platformTemplates.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1">
                    <span className="text-[11px] text-slate-500">快速预设模板：</span>
                    {platformTemplates.slice(0, 6).map((tpl) => (
                      <button
                        key={tpl.id || tpl.name}
                        type="button"
                        onClick={() => setPlatForm((prev) => ({ ...prev, ...tpl }))}
                        className="btn-ceramic rounded-lg px-2 py-0.5 text-[10px] font-semibold text-blue-700"
                      >
                        {tpl.name}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* API Kind Selector Pills */}
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-semibold text-slate-700">API 类型 (api_kind)：</span>
                {[
                  { id: 'chat', label: 'chat · 对话/推理大模型' },
                  { id: 'video', label: 'video · 视频生成 (Seedance/Kling/Runway/Higgsfield)' },
                  { id: 'image', label: 'image · 生图 (Imagen/Liblib/MJ/SD)' },
                  { id: 'audio', label: 'audio · 语音/音效' },
                  { id: 'custom', label: 'custom · 自定义接口' },
                ].map((k) => (
                  <button
                    key={k.id}
                    type="button"
                    onClick={() => applyKindPresetToForm(k.id)}
                    className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold ${
                      platForm.api_kind === k.id ? 'btn-sapphire' : 'btn-ceramic'
                    }`}
                  >
                    {k.label}
                  </button>
                ))}
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                <div>
                  <label className="font-medium text-slate-600">接口 / 平台名称 *</label>
                  <input
                    required
                    value={platForm.name}
                    onChange={(e) => setPlatForm({ ...platForm, name: e.target.value })}
                    placeholder="如：Kling 可灵视频 API / SD WebUI / DeepSeek"
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-600">连接模式</label>
                  <select
                    value={platForm.connection_mode}
                    onChange={(e) => setPlatForm({ ...platForm, connection_mode: e.target.value })}
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2"
                  >
                    <option value="hybrid">双模（托管已登录网页 + HTTP API）</option>
                    <option value="api">纯 HTTP API 接口</option>
                    <option value="managed_browser">纯托管已登录网页 (9222 Chrome)</option>
                  </select>
                </div>
                <div>
                  <label className="font-medium text-slate-600">鉴权方式</label>
                  <select
                    value={platForm.auth_type}
                    onChange={(e) => setPlatForm({ ...platForm, auth_type: e.target.value })}
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2"
                  >
                    <option value="bearer">Authorization: Bearer &lt;Key&gt;</option>
                    <option value="x_api_key">X-API-Key Header</option>
                    <option value="cookie">Cookie 登录态凭据</option>
                    <option value="browser_session">直接复用托管浏览器登录会话</option>
                  </select>
                </div>
                <div>
                  <label className="font-medium text-slate-600">网站登录页 URL（可选）</label>
                  <input
                    value={platForm.web_url}
                    onChange={(e) => setPlatForm({ ...platForm, web_url: e.target.value })}
                    placeholder="https://..."
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2 font-mono text-[11px]"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-600">提交任务 API Endpoint</label>
                  <input
                    value={platForm.api_endpoint}
                    onChange={(e) => setPlatForm({ ...platForm, api_endpoint: e.target.value })}
                    placeholder="https://api.example.com/v1/videos/generations"
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2 font-mono text-[11px]"
                  />
                </div>
                <div>
                  <label className="font-medium text-slate-600">API Key / Token（本地 0600 存储）</label>
                  <input
                    type="password"
                    value={platForm.api_key}
                    onChange={(e) => setPlatForm({ ...platForm, api_key: e.target.value })}
                    placeholder="sk-..."
                    className="input-ceramic mt-1 w-full rounded-lg px-2.5 py-2 font-mono text-[11px]"
                  />
                </div>
              </div>

              {/* Async Task Polling Config */}
              <div className="surface-recessed rounded-xl p-3 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="flex items-center gap-2 font-semibold text-slate-800">
                    <input
                      type="checkbox"
                      checked={Boolean(platForm.async_polling)}
                      onChange={(e) => setPlatForm({ ...platForm, async_polling: e.target.checked })}
                    />
                    启用异步任务轮询（适用于视频生成 / 高清生图：提交 → task_id → 轮询成片 URL）
                  </label>
                  <label className="flex items-center gap-1.5 text-[11px] text-slate-600">
                    <input
                      type="checkbox"
                      checked={Boolean(platForm.is_paid_api)}
                      onChange={(e) => setPlatForm({ ...platForm, is_paid_api: e.target.checked })}
                    />
                    启用付费接口 Confirm 二次保护
                  </label>
                </div>

                {platForm.async_polling && (
                  <div className="grid grid-cols-1 gap-2.5 md:grid-cols-4">
                    <div>
                      <label className="text-[11px] text-slate-600">轮询地址模板 (&#123;&#123;task_id&#125;&#125;)</label>
                      <input
                        value={platForm.status_endpoint}
                        onChange={(e) => setPlatForm({ ...platForm, status_endpoint: e.target.value })}
                        placeholder="https://.../tasks/{{task_id}}"
                        className="input-ceramic mt-1 w-full rounded-lg px-2 py-1.5 font-mono text-[11px]"
                      />
                    </div>
                    <div>
                      <label className="text-[11px] text-slate-600">task_id 字段路径</label>
                      <input
                        value={platForm.task_id_path}
                        onChange={(e) => setPlatForm({ ...platForm, task_id_path: e.target.value })}
                        placeholder="data.task_id"
                        className="input-ceramic mt-1 w-full rounded-lg px-2 py-1.5 font-mono text-[11px]"
                      />
                    </div>
                    <div>
                      <label className="text-[11px] text-slate-600">状态字段路径 (status_path)</label>
                      <input
                        value={platForm.status_path}
                        onChange={(e) => setPlatForm({ ...platForm, status_path: e.target.value })}
                        placeholder="data.status"
                        className="input-ceramic mt-1 w-full rounded-lg px-2 py-1.5 font-mono text-[11px]"
                      />
                    </div>
                    <div>
                      <label className="text-[11px] text-slate-600">成片地址路径 (result_url_path)</label>
                      <input
                        value={platForm.result_url_path}
                        onChange={(e) => setPlatForm({ ...platForm, result_url_path: e.target.value })}
                        placeholder="data.video_url"
                        className="input-ceramic mt-1 w-full rounded-lg px-2 py-1.5 font-mono text-[11px]"
                      />
                    </div>
                  </div>
                )}
              </div>

              <div>
                <label className="font-medium text-slate-600">
                  请求 JSON 模板（支持 &#123;&#123;prompt&#125;&#125;、&#123;&#123;images&#125;&#125;、&#123;&#123;script&#125;&#125;、&#123;&#123;model&#125;&#125;）
                </label>
                <textarea
                  rows={2}
                  value={platForm.body_template}
                  onChange={(e) => setPlatForm({ ...platForm, body_template: e.target.value })}
                  className="input-ceramic mt-1 w-full rounded-lg p-2 font-mono text-[11px]"
                />
              </div>

              {inlineTestRes && (
                <pre className="surface-recessed max-h-40 overflow-auto rounded-xl p-2.5 font-mono text-[11px] text-slate-700">
                  {JSON.stringify(inlineTestRes, null, 2)}
                </pre>
              )}

              <div className="flex flex-wrap justify-end gap-2">
                <button
                  type="button"
                  disabled={busyKey === 'test_inline'}
                  onClick={testInlinePlatformDraft}
                  className="btn-ceramic flex items-center gap-1 rounded-lg px-3 py-1.5 font-semibold text-blue-700"
                >
                  <Code2 className="h-3.5 w-3.5" /> Dry-Run 预览请求报文
                </button>
                <button
                  type="button"
                  onClick={() => setShowAddPlatform(false)}
                  className="btn-ceramic rounded-lg px-3 py-1.5"
                >
                  取消
                </button>
                <button
                  type="submit"
                  disabled={busyKey === 'save_plat'}
                  className="btn-sapphire rounded-lg px-4 py-1.5 font-semibold"
                >
                  保存连接器
                </button>
              </div>
            </form>
          )}

          {/* Platform Cards Grid */}
          <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 lg:grid-cols-3">
            {filteredPlatforms.map((p) => {
              const insp = inspectResults[p.id]
              return (
                <div
                  key={p.id}
                  className="studio-panel flex flex-col justify-between rounded-2xl p-4 space-y-3 text-xs"
                >
                  <div className="space-y-1.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="truncate text-sm font-bold text-slate-900">{p.name}</span>
                          <span className="rounded bg-blue-50 px-1.5 py-0.5 font-mono text-[10px] font-bold text-blue-700">
                            {p.api_kind || p.category || 'hybrid'}
                          </span>
                        </div>
                        <div className="mt-0.5 truncate font-mono text-[10px] text-slate-400">
                          {p.web_url || p.api_endpoint}
                        </div>
                      </div>
                      {!p.builtin && (
                        <button
                          type="button"
                          onClick={() => removePlatform(p.id)}
                          className="text-slate-400 hover:text-rose-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                    <p className="text-[11px] leading-relaxed text-slate-600">{p.notes || p.login_hint}</p>
                    {insp && (
                      <div
                        className={`rounded-lg border px-2.5 py-1.5 text-[11px] ${
                          insp.logged_in || (insp.tab_found && insp.info?.has_prompt_box)
                            ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                            : 'border-amber-200 bg-amber-50 text-amber-800'
                        }`}
                      >
                        {insp.message}
                      </div>
                    )}
                  </div>

                  <div className="grid grid-cols-2 gap-1.5 pt-1">
                    {p.web_url && (
                      <button
                        type="button"
                        disabled={busyKey === `open:${p.id}`}
                        onClick={() => openManagedSite(p.id)}
                        className="btn-sapphire flex items-center justify-center gap-1 rounded-xl px-2.5 py-1.5 text-[11px] font-semibold"
                      >
                        <Chrome className="h-3.5 w-3.5" /> 托管打开网页
                      </button>
                    )}
                    {p.web_url && (
                      <button
                        type="button"
                        disabled={busyKey === `inspect:${p.id}`}
                        onClick={() => inspectSite(p.id)}
                        className="btn-ceramic flex items-center justify-center gap-1 rounded-xl px-2.5 py-1.5 text-[11px] font-medium"
                      >
                        <Eye className="h-3.5 w-3.5 text-blue-600" /> 检测登录态
                      </button>
                    )}
                    {p.web_url && (
                      <button
                        type="button"
                        disabled={busyKey === `fill:${p.id}`}
                        onClick={() => fillBrowserPrompt(p.id)}
                        className="btn-ceramic flex items-center justify-center gap-1 rounded-xl px-2.5 py-1.5 text-[11px] font-semibold text-blue-700"
                      >
                        <Send className="h-3.5 w-3.5" /> 填草稿(0扣费)
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busyKey === `api:${p.id}:true`}
                      onClick={() => runPlatformApiAction(p, { dryRun: true })}
                      className="btn-ceramic flex items-center justify-center gap-1 rounded-xl px-2.5 py-1.5 text-[11px] font-semibold text-slate-700"
                    >
                      <Code2 className="h-3.5 w-3.5 text-blue-600" /> Dry-Run 预览
                    </button>
                    {p.api_endpoint && (
                      <button
                        type="button"
                        disabled={busyKey === `api:${p.id}:false`}
                        onClick={() => runPlatformApiAction(p, { dryRun: false })}
                        className="btn-ceramic col-span-2 flex items-center justify-center gap-1 rounded-xl px-2.5 py-1.5 text-[11px] font-semibold text-emerald-700"
                      >
                        <PlugZap className="h-3.5 w-3.5" /> 调用 API 接口
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>

          {/* Async Task Poller Card */}
          <div className="studio-panel rounded-2xl p-4 space-y-2.5 text-xs">
            <div className="flex items-center gap-2 font-bold text-slate-900">
              <Clock className="h-4 w-4 text-blue-600" /> 异步视频 / 生图任务轮询器（task_id → status / result_url）
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-12">
              <select
                value={activeTaskPoll.platformId}
                onChange={(e) => setActiveTaskPoll((prev) => ({ ...prev, platformId: e.target.value }))}
                className="input-ceramic rounded-lg px-2.5 py-1.5 sm:col-span-3"
              >
                <option value="">选择对应连接器（可选）</option>
                {platforms.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              <input
                value={activeTaskPoll.taskId}
                onChange={(e) => setActiveTaskPoll((prev) => ({ ...prev, taskId: e.target.value }))}
                placeholder="输入异步任务返回的 task_id..."
                className="input-ceramic rounded-lg px-2.5 py-1.5 font-mono sm:col-span-4"
              />
              <input
                value={activeTaskPoll.statusUrl}
                onChange={(e) => setActiveTaskPoll((prev) => ({ ...prev, statusUrl: e.target.value }))}
                placeholder="可选：覆盖查询 URL..."
                className="input-ceramic rounded-lg px-2.5 py-1.5 font-mono sm:col-span-3"
              />
              <button
                type="button"
                disabled={busyKey === 'poll_task' || !activeTaskPoll.taskId.trim()}
                onClick={handlePollAsyncTask}
                className="btn-sapphire rounded-lg px-3 py-1.5 font-semibold disabled:opacity-45 sm:col-span-2"
              >
                轮询状态
              </button>
            </div>
            {activeTaskPoll.result && (
              <pre className="surface-recessed max-h-40 overflow-auto rounded-xl p-2.5 font-mono text-[11px] text-slate-700">
                {JSON.stringify(activeTaskPoll.result, null, 2)}
              </pre>
            )}
          </div>

          {apiCallResult && (
            <div className="studio-panel rounded-2xl p-4 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-bold text-slate-900">
                  API 预览 / 响应回执（{apiCallResult.dry_run ? 'Dry-Run 零扣费报文' : `HTTP ${apiCallResult.status_code ?? '—'}`}）
                </span>
                <span
                  className={`rounded px-2 py-0.5 font-mono text-[10px] font-bold ${
                    apiCallResult.ok !== false ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-700'
                  }`}
                >
                  {apiCallResult.ok !== false ? 'READY' : 'CHECK'}
                </span>
              </div>
              <pre className="max-h-56 overflow-auto rounded-xl bg-slate-900 p-3 font-mono text-[11px] text-sky-100">
                {JSON.stringify(apiCallResult, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}

      {/* SUB-TAB 3: DEDICATED XIAOICE 01/10/11/12 BATCH PIPELINE */}
      {subTab === 'xiaoice' && (
        <Gate2XiaoiceTab
          projectId={projectId}
          project={project}
          segments={segments}
          onRefresh={onRefresh}
        />
      )}

      {/* SUB-TAB 4: HOSTED LOGGED-IN BROWSER & GOOGLE CHROME EXTENSION INTERACTIVE GUIDE */}
      {subTab === 'browser' && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12 text-xs">
          <div className="studio-panel rounded-2xl p-5 space-y-3.5 lg:col-span-6">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Chrome className="h-5 w-5 text-blue-600" />
                <div>
                  <h3 className="text-sm font-bold text-slate-900">
                    方式一（推荐 · 免装插件）：9222 专属托管登录浏览器
                  </h3>
                  <p className="text-[11px] text-slate-500">
                    像正常打开浏览器一样登录一次，登录态持久保存，工作台随时托管调用
                  </p>
                </div>
              </div>
              <span
                className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                  hostedStatus?.connected
                    ? 'bg-emerald-100 text-emerald-800'
                    : 'bg-slate-100 text-slate-600'
                }`}
              >
                {hostedStatus?.connected ? `9222 在线 (${hostedStatus.tab_count || 0}页)` : '按需一键启动'}
              </span>
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busyKey === 'launch_chrome'}
                onClick={() =>
                  launchHostedChrome([
                    'https://aigc-api-tool.xiaoice.com/model-call/call',
                    'https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm',
                    'https://www.liblib.tv/',
                  ])
                }
                className="btn-sapphire flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold"
              >
                <Chrome className="h-4 w-4" /> 一键打开托管浏览器（预开小冰/Higgsfield/Liblib）
              </button>
              <button
                type="button"
                onClick={loadAll}
                className="btn-ceramic flex items-center gap-1 rounded-xl px-3 py-2 text-xs font-medium"
              >
                <RefreshCw className="h-3.5 w-3.5" /> 刷新登录检测
              </button>
            </div>

            <div className="flex gap-1.5">
              <input
                value={quickOpenUrl}
                onChange={(e) => setQuickOpenUrl(e.target.value)}
                placeholder="输入任意需要登录托管的网站 URL..."
                className="input-ceramic flex-1 rounded-lg px-2.5 py-1.5 font-mono text-[11px]"
              />
              <button
                type="button"
                disabled={busyKey === 'open_url'}
                onClick={() => openCustomUrlInHostedBrowser(quickOpenUrl)}
                className="btn-ceramic rounded-lg px-3 py-1.5 font-semibold text-blue-700"
              >
                在托管窗口打开
              </button>
            </div>

            {hostedStatus?.sites && (
              <div className="space-y-1.5">
                <div className="text-[11px] font-semibold text-slate-600">各平台实时登录会话状态：</div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {(Array.isArray(hostedStatus.sites)
                    ? hostedStatus.sites
                    : Object.entries(hostedStatus.sites).map(([k, v]) => ({ id: k, ...v }))
                  ).map((info) => {
                    const siteKey = info.id || info.name || info.default_url
                    const siteTitle = info.name || info.label || info.title || info.id
                    return (
                      <div
                        key={siteKey}
                        className="surface-recessed flex items-center justify-between gap-2 rounded-xl px-3 py-2"
                      >
                        <div className="min-w-0">
                          <div className="truncate font-semibold text-slate-800">{siteTitle}</div>
                          <div className="truncate text-[10px] text-slate-500">
                            {info.tab_open
                              ? '已打开标签页'
                              : info.default_url
                              ? info.default_url.replace(/^https?:\/\//, '')
                              : '未打开标签页'}
                          </div>
                        </div>
                        <span
                          className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            info.logged_in
                              ? 'bg-emerald-100 text-emerald-800'
                              : info.tab_open
                              ? 'bg-blue-100 text-blue-800'
                              : 'bg-slate-200/70 text-slate-600'
                          }`}
                        >
                          {info.logged_in ? '已登录就绪' : info.tab_open ? '待确认登录' : '点击上方可开'}
                        </span>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}
          </div>

          <div className="zx-gradient-hero rounded-2xl p-5 space-y-3.5 lg:col-span-6">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Puzzle className="h-5 w-5 text-blue-600" />
                <div>
                  <h3 className="text-sm font-bold text-slate-900">
                    方式二（可选增强）：Google Chrome 伴侣插件桥接
                  </h3>
                  <p className="text-[11px] text-slate-600">
                    解答「是否需要在 Google 安装相关插件？」——日常 Chrome 已登录时可加载伴侣扩展联动
                  </p>
                </div>
              </div>
              <span
                className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                  extBridge?.connected ? 'bg-emerald-100 text-emerald-800' : 'bg-white/90 text-blue-700'
                }`}
              >
                {extBridge?.connected ? 'Chrome 扩展实时在线' : '支持一键加载'}
              </span>
            </div>

            <div className="rounded-xl bg-white/85 p-3 text-[11px] leading-relaxed text-slate-700">
              <strong>是否需要安装 Google Chrome 插件？</strong>
              <ul className="mt-1 list-disc space-y-1 pl-4">
                <li>
                  使用左侧<strong>「9222 专属托管登录浏览器」</strong>时，<strong>无需安装任何插件</strong>即可直接调用登录后的网页。
                </li>
                <li>
                  若希望直接在<strong>平时日常打开的 Google Chrome 窗口</strong>托管调用，按下方 3 步加载内置扩展即可！
                </li>
              </ul>
            </div>

            <div className="space-y-1.5 text-[11px] text-slate-700">
              <div className="rounded-lg bg-white/90 px-3 py-2">
                <strong>第 1 步：</strong> 在 Chrome 打开{' '}
                <code className="rounded bg-blue-50 px-1.5 py-0.5 font-mono text-blue-700">
                  chrome://extensions
                </code>{' '}
                并开启右上角<strong>「开发者模式」</strong>。
              </div>
              <div className="rounded-lg bg-white/90 px-3 py-2">
                <strong>第 2 步：</strong> 点击<strong>「加载已解压的扩展程序」</strong>，选择以下本地目录：
                <div className="mt-1.5 flex items-center justify-between gap-2 rounded bg-slate-100 px-2.5 py-1.5 font-mono text-[10px] text-blue-800">
                  <span className="truncate">{extensionDir}</span>
                  <button
                    type="button"
                    onClick={() => copyText(extensionDir, '扩展目录路径')}
                    className="shrink-0 font-sans font-bold text-blue-600 hover:underline"
                  >
                    复制路径
                  </button>
                </div>
              </div>
              <div className="rounded-lg bg-white/90 px-3 py-2">
                <strong>第 3 步：</strong> 保持已登录的小冰 / Higgsfield / Liblib 标签页开启，即可直接从{' '}
                <code className="font-mono text-blue-700">zxxdrama</code> 托管填稿执行！
              </div>
            </div>

            <div className="flex flex-wrap gap-2 pt-1">
              <button
                type="button"
                onClick={openExtensionInFinder}
                className="btn-sapphire flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold"
              >
                <FolderOpen className="h-3.5 w-3.5" /> 在 Finder 中打开扩展文件夹
              </button>
              <button
                type="button"
                onClick={() => triggerBrowserDownload('/api/bridge/extension/download-zip')}
                className="btn-ceramic flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold text-blue-700"
              >
                <Download className="h-3.5 w-3.5" /> 下载 Chrome 扩展包 (.zip)
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
