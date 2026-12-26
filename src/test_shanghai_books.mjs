import { createRequire } from 'node:module';
import { resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { mkdirSync } from 'node:fs';
import assert from 'node:assert/strict';

const require = createRequire(import.meta.url);
const puppeteer = require('puppeteer-core');
const BASE = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const url = pathToFileURL(resolve(process.env.PREVIEW || BASE, 'shanghai-books.html')).href;
const chrome = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
// --no-sandbox：Linux 容器 / CI 的 Chrome 不带这个起不来（其余浏览器测试同）
const browser = await puppeteer.launch({executablePath: chrome, headless: true, args: ['--no-sandbox']});
const errors = [];
try {
 for (const width of [1440,390]) {
  const ctx = await browser.createBrowserContext();
  const page = await ctx.newPage();
  await page.setViewport({width, height:900});
  page.on('pageerror',e=>errors.push(String(e)));
  const txt = selector=>page.$eval(selector,el=>el.textContent);
  const checkWidth = async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'横向溢出 '+page.url());
  await page.goto(url);
  await checkWidth();
  assert.match(await txt('#count'),/63 册 · 55 册/);
  assert.match(await txt('#detail'),/五四学制 · 初中数学　六年级上册/);
  if(process.env.SCREENSHOTS){
    mkdirSync(process.env.SCREENSHOTS,{recursive:true});
    await page.screenshot({path:resolve(process.env.SCREENSHOTS,'books-'+width+'.png')});
  }
  await page.select('#grade','六');
  await page.select('#subject','数学');
  await page.select('#term','2027春');
  assert.equal(await txt('#count'),'1 册 · 1 册可查目录');
  assert.match(await txt('#detail'),/六年级下册/);
  await page.goto(url+'?book=sh-hk-科学-w-2a');
  assert.equal(await page.$$eval('.task',els=>els.length),6);
  await page.click('.task summary');
  assert.match(await txt('.task details[open]'),/倒回原杯/);
  await checkWidth();
  await page.goto(url+'?term=缺册');
  assert.equal(await txt('#count'),'8 册 · 0 册可查目录');
  assert.equal(await page.$('#topics'),null);
  await page.click('button[type=reset]');
  await page.waitForFunction(()=>document.querySelector('#count').textContent.startsWith('63'));
  await page.type('#search','SD-CJ-2024025');
  assert.equal(await txt('#count'),'1 册 · 1 册可查目录');
  assert.match(await txt('#detail'),/历史比对/);
  await page.goto(url+'?book=sh-hj-数学-w-7b');
  await page.type('#topic','同位角');
  assert.equal(await txt('#topics a'),'同位角');
  await Promise.all([page.waitForNavigation({waitUntil:'domcontentloaded'}),page.click('#topics a')]);
  await page.waitForSelector('.ctitle');
  assert.equal(await txt('.ctitle'),'同位角');
  await page.waitForSelector('a[href^="angles.html"]');
  await page.click('a[href^="angles.html"]');
  await page.waitForSelector('.choices button');
  await checkWidth();
  assert.equal(await page.$eval('select',el=>el.value),'1');
  for(const choice of [2,2,1]){
    await page.click('.choices button:nth-child('+choice+')');
    await page.waitForSelector('aside.correct');
    await page.click('.next');
    await page.waitForSelector('.next',{hidden:true});
  }
  assert.deepEqual(errors,[]);
  console.log(width+'px 选册、缺册、教参、目录跳转、同位角三步练习通过');
  await ctx.close();
 }
} finally {await browser.close()}
