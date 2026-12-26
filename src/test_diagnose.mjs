/* 前置诊断小测的端到端测试：真 Chrome 开真页面。
 * 跑法：NODE_PATH=/tmp/kg-test/node_modules node src/test_diagnose.mjs
 */
import { createRequire } from 'node:module';
import { resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
let puppeteer;
try { puppeteer = require('puppeteer-core'); }
catch { console.error('需要 puppeteer-core'); process.exit(2); }

const BASE = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const URL0 = pathToFileURL(resolve(BASE, 'diagnose.html')).href;
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

let pass = 0, fail = 0;
const ok = (c, l, e = '') => c ? (pass++, console.log(`  ✓ ${l}`))
  : (fail++, console.log(`  ✗ ${l}${e ? '\n      ' + e : ''}`));
const sleep = ms => new Promise(r => setTimeout(r, ms));

const browser = await puppeteer.launch({
  executablePath: CHROME, headless: true,
  args: ['--no-sandbox', '--disable-background-timer-throttling'],
});
const page = await browser.newPage();
await page.setViewport({ width: 1280, height: 900 });
const errs = [];
page.on('pageerror', e => errs.push(String(e)));
page.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });

async function open(qs = '') {
  await page.goto(URL0 + qs, { waitUntil: 'load' });
  await sleep(1400);
}
const snap = () => page.evaluate(() => window.__diagnose || null);

// ── 【1】选目标页 ───────────────────────────────────────────
console.log('【1】选目标页（?v=sh，无 c）');
await open('?v=sh');
await page.evaluate(() => { try { localStorage.clear(); } catch {} });
await open('?v=sh');
ok((await page.title()).includes('前置诊断'), '页面标题是「前置诊断」');
ok((await page.$$('.vtab')).length === 3, '三个版本 tab 都在');
const h1 = await page.$eval('.hero h1', e => e.textContent);
ok(h1.includes('卡在哪') && h1.includes('先测出来'), `hero 标题在（${h1}）`);
ok((await page.$('#q')) !== null, '有搜索框');
ok(errs.length === 0, '选目标页零 JS 错误', errs.slice(0, 2).join(' | '));

// 搜一个真实存在的概念
await page.focus('#q');
await page.type('#q', '一元二次方程', { delay: 20 });
await sleep(400);
const nres = await page.$$eval('#qres .qr', els => els.length);
ok(nres > 0, `搜索出 ${nres} 个候选`);
const firstPick = await page.$eval('#qres .qr', e => ({ id: e.dataset.pick, name: e.textContent }));
ok(!!firstPick.id, `候选带可点的 id（${firstPick.name.slice(0, 20)}）`);

// 搜不到的词要有提示
await page.focus('#q');
await page.$eval('#q', e => e.select());
await page.keyboard.type('zzzz不存在的东西');
await sleep(400);
const emptyTxt = await page.$eval('#qres', e => e.textContent);
ok(emptyTxt.includes('没找到'), '搜不到时有「没找到」提示');

// 点回第一个候选（重新搜）
await page.focus('#q');
await page.$eval('#q', e => e.select());
await page.keyboard.type('一元二次方程');
await sleep(400);
await page.click('#qres .qr');
await sleep(1200);

// ── 【2】目标页 → 开始诊断 ─────────────────────────────────
console.log('\n【2】目标页与开始诊断');
let s = await snap();
ok(s && s.view === 'intro', '进入目标页（intro）', JSON.stringify(s));
ok(s && s.planned.length >= 1 && s.planned.length <= 3, `抽了 ${s?.planned?.length} 道诊断题（1–3）`);
ok((await page.$('#start')) !== null, '有「开始诊断」按钮');
const metaTxt = await page.$$eval('.meta', els => els.map(e => e.textContent).join(' '));
ok(metaTxt.includes('前置概念'), '目标页写清先修链有多大', metaTxt.slice(0, 80));
await page.click('#start');
await sleep(500);
s = await snap();
ok(s.view === 'quiz' && s.qi === 0, '进入答题（第 1 题）');
ok((await page.$$('.opt')).length === 4, '4 个选项');
const stem1 = await page.$eval('.qstem', e => e.textContent);
ok(stem1.length > 6, '题干有内容', stem1.slice(0, 40));

// ── 【3】答错 → 停在这一题 → 看诊断结果 ─────────────────────
console.log('\n【3】答错：定位最浅缺口 + 生成路径');
const ansOf = () => page.evaluate(() => {
  const d = window.__diagnose;
  const stem = document.querySelector('.qstem')?.textContent || '';
  const q = (window.LEARN_QUESTIONS || []).find(x => x.edition === d.version && x.stem === stem);
  return q ? 'ABCD'.indexOf(q.answer) : -1;
});
const correct1 = await ansOf();
ok(correct1 >= 0, '能从题库里查到这道题的正确答案');
const wrong1 = (correct1 + 1) % 4;
await page.click(`.opt[data-opt="${wrong1}"]`);
await sleep(300);
const fb1 = await page.$eval('.fb', e => e.textContent);
ok(fb1.includes('不对'), '答错后给出「不对」反馈');
ok((await page.$$eval('.opt.wrong', e => e.length)) === 1, '选错的选项标红');
ok((await page.$$eval('.opt.right', e => e.length)) === 1, '正确选项标绿');
ok((await page.$$eval('.opt:disabled', e => e.length)) === 4, '答过之后选项锁定（不能改判）');
const nextLabel = await page.$eval('#nextq', e => e.textContent);
ok(nextLabel.includes('看诊断结果'), `答错后直接去看结果（${nextLabel}）`);
await page.click('#nextq');
await sleep(500);
s = await snap();
ok(s.view === 'result', '进入结果页（result）');
ok(s.gap && s.gap === s.planned[0], `最浅缺口 = 第 1 题测的前置（${s.gap}）`);
const head = await page.$eval('.result .tname', e => e.textContent);
ok(head.includes('最浅') && head.includes(s.gap), '标题写出最浅缺口的概念名', head);
const steps = await page.$$eval('.path .step', els => els.map(e => e.textContent.replace(/\s+/g, ' ').trim()));
ok(steps.length >= 2, `补学路径 ${steps.length} 步（缺口 → … → 目标）`);
ok(steps[0].includes('最浅缺口') && steps[steps.length - 1].includes('目标'), '路径首步标「最浅缺口」、末步标「目标」');
ok(steps[steps.length - 1].includes('一元二次方程'), '路径终点是目标知识点本身');
const phTxt = await page.$eval('.result .ph', e => e.textContent);
ok(phTxt.includes('约 15 分钟'), '路径标称约 15 分钟', phTxt);
const stepLinks = await page.$$eval('.path .step a', els => els.map(a => a.getAttribute('href')));
ok(stepLinks.length === steps.length && stepLinks.every(h => /^learn\.html\?v=sh&c=/.test(h)),
   '每一步都链回学习页对应概念');

// 勾选「已补完」→ localStorage 有记录；刷新后仍在
const key = `diagnose-v1:sh:${s.target}`;
await page.click('.path .step input[type=checkbox]');
await sleep(200);
let saved = await page.evaluate(k => JSON.parse(localStorage.getItem(k) || 'null'), key);
ok(saved && Object.keys(saved.done || {}).length === 1, '勾选「已补完」写入 localStorage');
ok(saved && saved.picks.length === 1, '答题记录也存进 localStorage');
await open('?v=sh&c=' + encodeURIComponent(s.target));
await sleep(800);
const afterReload = await snap();
ok(afterReload.view === 'result' && afterReload.gap === s.gap, '刷新后直接回到结果页');
ok((await page.$$eval('.path .step input[type=checkbox]:checked', e => e.length)) === 1, '刷新后勾选状态还在');

// 重新诊断 → 回到 intro 并清空存档
await page.click('#redo');
await sleep(400);
const afterRedo = await snap();
ok(afterRedo.view === 'intro' && afterRedo.picks.length === 0, '重新诊断回到 intro 且清空作答');
saved = await page.evaluate(k => JSON.parse(localStorage.getItem(k) || 'null'), key);
ok(saved && saved.picks.length === 0, '重新诊断清掉了旧作答');

// ── 【4】全答对 → 没查出缺口 ───────────────────────────────
console.log('\n【4】全答对：不硬找缺口');
await page.click('#start');
await sleep(400);
let guard = 0;
while (guard++ < 5) {
  const cur = await snap();
  if (!cur || cur.view !== 'quiz') break;
  const ans = await ansOf();
  await page.click(`.opt[data-opt="${ans}"]`);
  await sleep(250);
  await page.click('#nextq');
  await sleep(350);
}
const allRight = await snap();
ok(allRight.view === 'result', '全答对也进入结果页');
ok(allRight.gap === null, '全答对时 gap 为空（不硬找缺口）', JSON.stringify(allRight));
const head2 = await page.$eval('.result .tname', e => e.textContent);
ok(head2.includes('没查出缺口'), `结果写「没查出缺口」（${head2}）`);
const path2 = await page.$$eval('.path .step', els => els.length);
ok(path2 === 1, `没缺口时路径只留目标本身（${path2} 步）`);

// ── 【5】前置链里没有题的目标 → 明说、不硬出题 ─────────────
console.log('\n【5】没题可诊断的目标：不硬出题');
await open('?v=sh&c=dv_05');
await sleep(600);
const emptySnap = await snap();
ok(emptySnap.view === 'intro' && emptySnap.planned.length === 0, '无题目标停在 intro 且 planned 为空');
ok((await page.$('#start')) === null, '没有题时不给「开始诊断」按钮');
const emptyMainTxt = await page.$eval('#main', e => e.textContent);
ok(emptyMainTxt.includes('还没有可用的诊断题'), '页面明说「还没有可用的诊断题」');

ok(errs.length === 0, '全程零 JS 错误', errs.slice(0, 3).join(' | '));

await browser.close();
console.log(`\n通过 ${pass}，失败 ${fail}`);
process.exit(fail ? 1 : 0);
