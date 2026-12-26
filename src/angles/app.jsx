import React,{useState,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
const target='math_7b_rjb_cpt4',home='learn.html?v='
const urlV=new URLSearchParams(location.search).get('v')
const fresh={stage:0,pick:null,angle:16,tries:[[],[],[]],edition:urlV==='rjb'?0:1}
const lessons=[
 ['哪一个角和 ∠1 是同位角？','斜线 t 截两条直线。先找到两个交点，再比较角的位置。',['∠3','∠5','∠6','∠7'],1,['∠3 和 ∠1 在同一个交点，是对顶角。先沿 t 走到另一个交点。','两个角在 t 的同一侧，也分别在各自直线的上方。即使两条线不平行，它们仍是同位角。','∠6 跑到了 t 的另一侧。沿着 t 移到第二个交点，别换边。','∠7 和 ∠1 是外错角。它们在 t 的不同侧。']],
 ['同位角一定相等吗？','拖动下方滑杆，让直线 b 转动。观察两个着色的角，再选出正确的说法。',['同位角总是相等','只有 a ∥ b 时才相等','不平行时就不再是同位角'],1,['把 b 转到 16°。你会看到两个角的位置仍然对应，角度却不同。','同位角描述的是位置。当两条直线平行时，同位角相等。反过来，如果一对同位角相等，就能判定两直线平行。','直线 b 转动时，同侧、同方位的关系一直都在。角度变了，名称仍然成立。']],
 ['换个方向，还认得吗？','现在截线朝另一边倾斜。如果 ∠2 = ∠6 = 70°，能推出什么？',['a ∥ b','a ⟂ b','缺少条件，无法判断'],0,['∠2 和 ∠6 是一对同位角。两角相等，就能判定 a ∥ b。','先看两个角在两处交点的位置。它们同侧、同方位，相等时可以判定平行。','不用知道每个角的其他邻角。已知一对同位角相等，就够了。']]
]
function Figure({s}){
 const k=s.stage===2, d=k?0:s.angle, rad=Math.PI/180, beta=k?110:65
 const x=y=>210+(156-y)/Math.tan(beta*rad)
 const pt=(y,angle,r)=>[x(y)+r*Math.cos(angle*rad),y-r*Math.sin(angle*rad)]
 const right=s.stage!==0 || s.pick===1
 return <svg viewBox="0 0 420 312" role="img" aria-label="直线 a 和 b 被 t 所截，各交点从右上方逆时针分别标出四个角">
 {[82,230].map((y,j)=>{const a=j?-d:0,bounds=[a,beta,a+180,beta+180,a+360]
 return <g key={y}>
 <path d={'M'+pt(y,a+180,135)+'L'+pt(y,a,135)} stroke="#153a46" strokeWidth="2.2"/>
 <text x={pt(y,a,148)[0]} y={pt(y,a,148)[1]+4} className="var">{j?'b':'a'}</text>
 {bounds.slice(0,4).map((v,i)=>{const end=bounds[i+1],mid=pt(y,(v+end)/2,46),n=i+1+4*j,active=i===(k?1:0)&&(!j||right)
 return <g key={i}>{active&&<path d={'M'+x(y)+','+y+'L'+pt(y,v,32)+'A32 32 0 0 0 '+pt(y,end,32)+'Z'} fill="#e39641" fillOpacity=".55" stroke="#d47726"/>}
 <text x={mid[0]} y={mid[1]+6} textAnchor="middle" fill={active?'#a04b0e':'#19414a'} fontSize="18" fontWeight={active?800:500}>{n}</text></g>})}
 </g>})}
 <path d={'M'+x(14)+',14L'+x(298)+',298'} stroke="#0a807e" strokeWidth="2.6"/>
 <text x={x(14)+12} y="22" className="var" fill="#0a807e">t</text></svg>
}
function App(){
 const [s,set]=useState(()=>{
  // 本地缓存可能是脏的（旧结构 / 被手改过）—— **逐项校验，坏的那项回默认**。
  // 原来整个信任：stage 越界会让 lessons[i] 解构出 undefined，页面直接白屏。
  try{
   const raw=JSON.parse(localStorage.getItem('angles-v1'))||{}
   const stage=Number.isInteger(raw.stage)&&raw.stage>=0&&raw.stage<lessons.length?raw.stage:0
   const opts=lessons[stage][2]
   const pick=Number.isInteger(raw.pick)&&raw.pick>=0&&raw.pick<opts.length?raw.pick:null
   const angle=typeof raw.angle==='number'&&Number.isFinite(raw.angle)?Math.max(-20,Math.min(20,raw.angle)):fresh.angle
   const tries=Array.isArray(raw.tries)&&raw.tries.length===3&&raw.tries.every(t=>Array.isArray(t)&&t.every(n=>Number.isInteger(n)&&n>=0&&n<4))?raw.tries:[[],[],[]]
   // URL 带了 ?v= 以 URL 为准（从学习页点进来要对版本）；没带就沿用上次手选的版本
   const edition=urlV?(urlV==='rjb'?0:1):(raw.edition===0||raw.edition===1?raw.edition:fresh.edition)
   return {stage,pick,angle,tries,edition}
  }catch{return fresh}
 })
 const [teach,show]=useState(false)
 useEffect(()=>{try{localStorage.setItem('angles-v1',JSON.stringify(s))}catch{}},[s])
 const {stage:i,pick:p,angle:a,edition:e}=s, [title,tip,opts,ok,why]=lessons[i]
 function update(o){set({...s,...o})}
 function choose(n){let tries=s.tries.map((t,j)=>i===j?[...t,n]:t);update({pick:n,tries})}
 const done=p===ok
 return <main>
 <header><b>∠　几何实验室</b><button className="flat" onClick={()=>show(!teach)}>{teach?'收起教师观察':'教师观察'}</button></header>
 <div className="bar"><span>七下数学　/　同位角</span><select value={e} onChange={ev=>update({edition:+ev.target.value})} aria-label="选择教材"><option value="0">人教新版 · 第 7 章</option><option value="1">沪教五四 · 第 16 章</option></select></div>
 <div className="grid">
 <div className="drawing"><Figure s={s}/>{i===1?<div className="slider"><label htmlFor="tilt">∠1 = 65°　 ∠5 = {65+a}°</label><input id="tilt" type="range" min="-20" max="20" value={a} onChange={ev=>update({angle:+ev.target.value})}/><button onClick={()=>update({angle:0})}>让两线平行</button></div>:<small>{i===0?'图中数字代表角的编号':'已知 ∠2 = ∠6 = 70°'}</small>}</div>
 <section key={i}><div className="steps">{['辨位置','看变化','换图验证'].map((l,j)=><span key={l} className={i===j?'on':''}>{j+1}　{l}</span>)}</div>
 <h1>{title}</h1><p>{tip}</p>
 <div className={'choices '+(!i?'two':'')}>{opts.map((o,j)=><button key={j} disabled={done} onClick={()=>choose(j)} className={p===j?(done?'yes':'no'):''}><em>{'ABCD'[j]}</em>{o}</button>)}</div>
 {p!==null&&<aside aria-live="polite" className={done?'correct':''}><b>{done?(i===2?'完成三步练习':'答对了'):'再看一眼'}</b>　{why[p]}</aside>}
 {done&&<button className="next" onClick={()=>i===2?set({...fresh,edition:e}):update({stage:i+1,pick:null})}>{i===2?'重新练习 ↻':'下一步 →'}</button>}</section></div>
 {teach&&<article><h2>教师观察 · 本次作答</h2>
 {['能否找到不同交点的对应位置','能否分清位置关系与角度相等的条件','能否从同位角相等反推平行'].map((l,j)=><div className="row" key={j}><b>{j+1}　{l}</b><span>{s.tries[j].length?s.tries[j].map(n=>'ABCD'[n]).join(' → '):'尚未作答'}</span></div>)}
 <p>{s.tries[0].some(n=>n===0)?'学生曾选同一交点的角。请他用手指沿截线走到另一个交点，再说出角在哪一侧。':s.tries[1].some(n=>n!==1)?'学生可能把位置与大小混淆。先让两线平行，再转动 b，追问角的名称有没有改变。':'建议追问：如果把整张图旋转 90°，你会用什么方法找到同位角？请学生画图解释。'}</p>
 <small>原创教学示范，未引用教师用书。一次作答仅提供追问线索。作答保存在本机，重新练习即清空。</small></article>}
 <footer><div><a href={home+(e?'sh':'rjb')+'&c='+target} target="_blank" rel="noreferrer">回学习页 ↗</a>　<a href={e?'shanghai-books.html?book=sh-hj-数学-w-7b':'https://www.pep.com.cn/xw/zt/xkzt/csazy/csa7x/'} target="_blank" rel="noreferrer">{e?'本册目录与教参':'人教社章节资源'} ↗</a></div><button className="flat" onClick={()=>set({...fresh,edition:e})}>重置进度</button></footer>
 <small>选版会切换章节和参考链接。人教视频可能沿用旧版页码。</small>
 </main>
}
createRoot(document.getElementById('root')).render(<App/>)
