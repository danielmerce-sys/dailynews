set -e
python3 scripts/build.py
python3 -m http.server 8000 -d docs >/dev/null 2>&1 &
sleep 1; mkdir -p shots
npm i --no-save --silent playwright-core
cat > shot.mjs <<'JS'
import {chromium} from 'playwright-core';
const b=await chromium.launch({channel:'chrome'});
await Promise.all([[1280,2600],[390,844],[360,740]].map(async([w,h])=>{
 const p=await b.newPage({viewport:{width:w,height:h}});
 p.on('pageerror',e=>console.log('ERR',w,e.message));
 await p.goto('http://localhost:8000/',{waitUntil:'load'});await p.waitForSelector('article');await p.waitForTimeout(3000);
 await p.screenshot({path:`shots/top-${w}.jpg`,type:'jpeg',quality:70});
 for(const id of ['international','national','local','front']){
  await p.click(`nav a[href="#${id}"]`);await p.waitForTimeout(3500);
  console.log(w,id,await p.evaluate(i=>[Math.round(document.getElementById(i).getBoundingClientRect().top),document.querySelector('nav [aria-current]').hash,document.querySelectorAll('article').length,document.documentElement.scrollHeight,document.documentElement.scrollWidth].join(' '),id));
  if(id!=='front')await p.screenshot({path:`shots/${id}-${w}.jpg`,type:'jpeg',quality:70});
 }
 await p.click('#local .more');console.log(w,'mas',await p.locator('#local article').count());
}));
await b.close();
JS
node shot.mjs | tee shots/log.txt
# 1798101913
