'use strict'
const $ = selector => document.querySelector(selector)
const $$ = selector => [...document.querySelectorAll(selector)]
const github = 'https://github.com/Zykis1024/'
const clips = {
  "gateway": "ALLOW 200 1 Mock: hello\nMASK 200 1 Mock: [EMAIL]\nBLOCK 403 0 input_policy_blocked",
  "model": "PACK    131075 bytes -> 131150 encrypted bytes\nVERIFY  publisher, demo/v1 and all encrypted blocks verified\nREJECT  changed signature -> signature_invalid (no output)\nREJECT  damaged last block -> authentication_failed (no output)\nADMIT   sequence 1\nROTATE  sequence 2, new signing key\nREJECT  rollback_denied\nRECOVER sequence 1 once, highest stays at 2\nREJECT  recovery_mismatch\nRESTART sequence 2, verified receipt INC-42",
  "audit": "PASS    exit 0   2 files matched, 10 rules passed\nREJECT  exit 1   libm.so.6 allowed for inference, denied for publisher\nERROR   exit 2   digest_mismatch, no artifact decisions\nOK      3 fresh v1 reports verified\nBLOCK   release stopped by policy (exit 1)"
}
const projects = {
  gateway: {
    repo:'SecureLLM-Infra-Lab',
    title:['What reaches|your model?', '模型到底|看到了什么？'],
    tagline:['See a FastAPI gateway mask an email, pass a greeting and stop a request before it reaches the model.','同一个对话接口。普通消息放行，邮箱自动脱敏，触发拦截的请求在调用模型之前就停止。'],
    input:'demo@example.com',output:'✓  [EMAIL]',
    cap:['Two 200s. Different inputs.', '同样返回 200，模型收到的却不同。'],
    about:['The local Mock echoes the text it received. Compare the first two replies, then watch a blocked request return 403 with zero calls.', '本地 Mock 会回显收到的内容。先对照前两次回复，再看教学标记触发 403，此时模型调用次数为零。'],
    setup:['Python 3.12 and uv. Replay uses synthetic messages and no external provider.','使用 Python 3.12 和 uv。演示只发送合成消息，未调用外部服务。'],
    script:'docs/demo/report.py',guide:'docs/system-design.md',
    metric:['Gateway latency','网关延迟'], axis:'P95 · ms', unit:'ms', bars:[['Native',1.0938],['Hybrid',1.6837]],
    context:['Four concurrent clients sent chat requests to a local Mock on Linux ARM64. This measures the request path without real inference.','Linux ARM64 环境下，4 个并发客户端请求本地 Mock 网关。测量包含网关处理，不含真实推理。'],
    note:['Archived test · client latency, 95th percentile','历史实验 · 客户端延迟第 95 百分位'],paper:'docs/phase-6-report.md',scene:1
  },
  model: {
    repo:'ModelShield-CPP',
    title:['A valid signature.|A stale model.', '签名正确，|为何拒绝旧版？'],
    tagline:['Verify encrypted GGUF packages before local llama.cpp inference. A trusted release sequence survives key rotation.','在 llama.cpp 加载 GGUF 模型前验证加密模型包。即使轮换了签名密钥，加载器仍记得已接受的最高发布序号。'],
    input:'demo/v1  ·  seq 1',output:'×  rollback_denied',
    cap:['Rewind once, on purpose.', '一次许可，只能恢复一次。'],
    about:['After accepting release 2, the loader rejects 1. A signed recovery permit admits 1 once. Reusing the permit fails and the highest accepted sequence stays at 2.', '加载器接受发布序号 2 后会拒绝序号 1。一次性许可允许恢复旧包，重复使用则被拒绝，最高发布序号仍为 2。'],
    setup:['Build the C++20 CLI with CMake and Ninja. This example uses synthetic bytes. The unsigned development checkpoint has four dependency findings blocking release.','使用 CMake 和 Ninja 构建 C++20 命令行工具。演示使用合成文件。开发快照尚未签名，仍有 4 项依赖问题阻止发布。'],
    script:'examples/trust_demo.py',guide:'docs/publisher-trust.md',
    metric:['Two contexts, one model','两个上下文，一份权重'], axis:'RSS · MiB',unit:'MiB',bars:[['Independent|独立权重',1048],['Shared|共享权重',551]],
    context:['On macOS ARM64 with Qwen2.5 0.5B, sharing CPU weights across two contexts reduced maximum sampled resident memory by 47.5%.','在 macOS ARM64 上用 Qwen2.5 0.5B 测试两个上下文。共享 CPU 权重后，采样到的驻留内存最大值降低了 47.5%。'],
    note:['384 timed requests per mode · samples may miss peaks','每种模式计时 384 次请求 · 采样可能错过瞬时峰值'],paper:'experiments/queue/scheduling.json',scene:3
  },
  audit: {
    repo:'BinaryGuard',
    title:['Same bytes.|Two verdicts.', '同一个文件，|两种判定。'],
    tagline:['Check an ELF file without running it. The inference server may depend on libm.so.6. The publishing CLI may not.','无需运行就能检查 ELF。推理服务允许依赖 libm.so.6，发布工具没有这项权限。'],
    input:'libm.so.6',output:'×  exit 1',
    cap:['Stop the release.','在发布前叫停。'],
    about:['The CLI checks two roles, compares dependencies, then exercises a digest error. The final policy check intentionally exits with code 1. No assets are published.', '工具检查两个制品角色的依赖，再演示摘要不匹配。最后一次策略检查按预期返回退出码 1，模拟发布中止。演示不上传任何制品。'],
    setup:['Use Linux or Docker with the LLVM 18 development image. This is a local release rehearsal.', '使用 Linux，或在 Docker 中运行 LLVM 18 开发镜像。这是一场本地发布演练。'],
    script:'examples/release_gate.sh',guide:'docs/phase-3-report.md',
    metric:['Time to audit a pair','一次双制品审计'],axis:'ARM64 · ms',unit:'ms',bars:[['Median|中位数',3.988],['P95',4.074]],
    context:['Linux ARM64 on Apple M5. Timing includes process startup, two file reads, policy evaluation and a report written to tmpfs.','Apple M5 上的 Linux ARM64 环境。计时涵盖进程启动、读取两份文件、策略检查以及将报告写入 tmpfs。'],
    note:['Archived ARM64 candidate pair · includes process exit','历史 ARM64 候选制品 · 包含进程退出'],paper:'docs/phase-4-report.md',scene:4
  }
}
const scenarios=[
 ['Allow|放行',['Client|客户端','hello',0],['SecureLLM','ALLOW',1],['Mock','200 · Mock: hello',1],'The gateway forwards the original greeting and checks the reply.|网关放行问候语，并在返回前审核 Mock 的回复。'],
 ['Mask|脱敏',['Client|客户端','demo@example.com',0],['SecureLLM','MASK',1],['Mock','200 · Mock: [EMAIL]',1],'Only the masked text reaches the echo backend. The HTTP status alone cannot show this difference.|回显服务只收到脱敏文本。仅凭 HTTP 状态码无法区分放行与脱敏。'],
 ['Block|拦截',['Client|客户端','[DEMO_BLOCK]',0],['SecureLLM','403 · BLOCK',2],['Mock','0 calls|零次调用',0],'This synthetic marker trips an input rule before any model call.|教学标记触发输入规则。模型没有被调用。'],
 ['Local inference|本地推理',['SecureLLM','mTLS + grant|双向 TLS 与授权',1],['ModelShield','Verified GGUF|已验证的 GGUF',1],['llama.cpp','CPU inference|CPU 推理',1],'Integration path. The gateway authenticates a request to a selected replica. That replica reuses weights verified at startup. The Mock replay above is separate.|联调路径中，网关向指定副本发送经过授权的请求，副本复用启动时已经验证的权重。上方网关录像单独使用 Mock。'],
 ['Release policy|发布策略',['ModelShield','CLI + server|发布工具与推理服务',0],['BinaryGuard','exit 1 · REJECT',2],['CI','Stopped|停止发布',2],'Build time only. The paired ELF policy rejects the CLI dependency. BinaryGuard never sees chat traffic. Even a pass still requires other release checks.|这里只检查构建制品。发布程序的依赖违反角色策略，CI 停止发布。BinaryGuard 不处理用户对话，审计通过后仍需完成其他发布检查。']
]
let zh=new URLSearchParams(location.search).get('lang')==='zh'
let current,scene
const local=x=>Array.isArray(x)?x[+zh]:x.split('|')[+zh]||x
function element(tag,text,cls){
  const e=document.createElement(tag)
  if(text)e.textContent=text
  if(cls)e.className=cls
  return e
}
function drawNodes(i) {
  scene=i
  const row=scenarios[i]
  $$('#scenarios button').forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)))
  $('#nodes').replaceChildren(...row.slice(1,4).map(([title,result,status])=>{
    const node=element('div',null,['node','node pass','node stop'][status])
    node.append(element('b',local(title)),element('small',local(result)))
    return node
  }))
  $('#explain').textContent=local(row[4])
}
function draw(id,keep=false){
  current=id
  const p=projects[id],repo=github+p.repo
  document.documentElement.lang=zh?'zh-CN':'en'
  document.body.dataset.tool=id
  document.title=p.repo+' · Inference Lab'
  $('link[rel="icon"]').href='media/'+id+'.svg'
  $('#language').textContent=zh?'English':'中文'
  $$('[data-l]').forEach(e=>e.textContent=local(e.dataset.l))
  $$('[data-id]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.id===id)))
  const [first,last]=local(p.title).split('|')
  $('#title').replaceChildren(first,element('br'),element('em',last))
  $('#label').textContent=p.repo
  $('#intro').textContent=local(p.tagline)
  $('#source').href=repo+(zh&&id!=='gateway'?'/blob/main/README.zh-CN.md':!zh&&id==='gateway'?'/blob/main/README.en.md':'#readme')
  $('#mascot').src='media/'+id+'.svg'
  $('.in').textContent=p.input
  $('.out').textContent=p.output
  $('#cap').textContent=local(p.cap)
  $('#desc').textContent=local(p.about)
  $('#script').href=repo+'/blob/main/'+p.script
  $('#setup').textContent=local(p.setup)
  $('#transcript').textContent=clips[id]
  const video=$('#clip')
  video.setAttribute('aria-label',local(p.cap))
  if(!keep){
    video.pause()
    video.poster='media/'+id+'.png'
    video.src='media/'+id+'.mp4'
    const track=element('track')
    track.kind='captions'
    track.label='English'
    track.srclang='en'
    track.src='media/'+id+'.vtt'
    video.replaceChildren(track)
    video.load()
    $('details').open=false
  }
  $('#scenarios').replaceChildren(...scenarios.map(([label],i)=>{
    const b=element('button',local(label))
    b.onclick=()=>drawNodes(i)
    return b
  }))
  drawNodes(keep?scene:p.scene)
  $('#metricTitle').textContent=local(p.metric)
  $('#measurement').textContent=local(p.context)
  $('#paper').href=repo+'/blob/main/'+p.paper
  const chart=$('#chart')
  chart.replaceChildren()
  const max=Math.max(...p.bars.map(b=>b[1]))
  for(const [label,value] of p.bars){
    const top=element('div',null,'barlabel'),bar=element('div',null,'bar'),fill=element('i')
    top.append(element('span',local(label)),element('strong',value+' '+p.unit))
    fill.style.width=(value/max*100)+'%'
    bar.append(fill)
    chart.append(top,bar)
  }
  chart.append(element('p',local(p.note)))
  $('.guides').replaceChildren(...Object.entries(projects).map(([slug,item])=>{
    const article=element('article'),logo=element('img')
    logo.alt=''
    logo.src='media/'+slug+'.svg'
    article.append(logo,element('h3',item.repo))
    for(const [title,url] of [['README','/#readme'],['Engineering guide|工程手册','/blob/main/docs/tour'+(zh?'.zh-CN':'')+'.md'],['Design notes|设计细节','/blob/main/'+item.guide],['Source code|复现源码','/blob/main/'+item.script]]){
      const a=element('a',local(title))
      a.href=github+item.repo+url
      article.append(a)
    }
    return article
  }))
}
function choose(id,keep=false){
  draw(id,keep)
  history.replaceState(null,'',location.protocol==='file:' ? location.pathname+(zh?'?lang=zh':'')+'#'+id : id+'.html'+(zh?'?lang=zh':''))
}
$$('[data-id]').forEach(b=>b.onclick=()=>choose(b.dataset.id))
$('#language').onclick=()=>{zh=!zh;choose(current,true)}
$('#watch').onclick=()=>$('#clip').play().catch(()=>{})
const tool=()=>Object.keys(projects).includes(location.hash.slice(1))?location.hash.slice(1):null
const selected=()=>tool()||location.pathname.match(/\/(gateway|model|audit)\.html$/)?.[1]||'gateway'
window.addEventListener('popstate',()=>{
  const lang=new URLSearchParams(location.search).get('lang')==='zh'
  const id=selected()
  if(id!==current||zh!==lang){zh=lang;draw(id,id===current)}
})
if(tool())choose(tool())
else draw(selected())
