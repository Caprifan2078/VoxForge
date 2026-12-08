// Test exact browser-side configuration generator with minimal DOM mocks.
// Real Chromium interaction and download were also tested locally.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(require('node:path').join(__dirname,'setup.html'),'utf8');
const source=html.match(/<script>([\s\S]*?)<\/script>/)[1];
const els=new Map();
const doc={getElementById(id){if(!els.has(id))els.set(id,{value:({pitch:'-5',formant:'-3',gain:'65',channels:'1',effect:'0'})[id]||'',addEventListener(){}});return els.get(id)}};
const ctx=vm.createContext({document:doc});
vm.runInContext(source,ctx);
const make=(...args)=>ctx.generate(...args);
const guid='{12345678-ABCD-4321-ABCD-1234567890AB}';
const text=make(guid,'1',-5,-3,65);
assert.equal(text,'# VoxForge Voice Preview - capture only\r\nIf: stage == "capture" and tolower(deviceGuid) == "{12345678-abcd-4321-abcd-1234567890ab}"\r\n  VSTPlugin: Library "VoxForgeMono-vst2.dll" Pitch 0.29166667 Formant 0.25 Gain 0.65 Effect 0\r\nEndIf:\r\n');
assert.match(make(guid,'2',6,-3,0),/VoxForgeStereo-vst2\.dll" Pitch 0\.75 Formant 0\.25 Gain 0 Effect 0/);
for(const g of ['all','{}','{00000000-0000-0000-0000-000000000000}',guid+';all',guid+'\nDevice: all'])assert.throws(()=>make(g,'1',0,0,0));
for(const [ch,p,f,g] of [['3',0,0,0],['1',NaN,0,0],['1',13,0,0],['1',0,-7,0],['1',0,0,101]])assert.throws(()=>make(guid,ch,p,f,g));
for(let i=0;i<=12;i++){const value=Number(make(guid,'1',0,0,65,i).match(/Effect ([\d.]+)/)[1]);assert.ok(Math.abs(value*12-i)<1e-6);}
for(const i of [-1,13,.5,NaN])assert.throws(()=>make(guid,'1',0,0,65,i));
console.log('SETUP_CONFIG_TEST_PASS');
