set -e
python3 scripts/build.py
python3 -m http.server 8000 -d docs >/dev/null 2>&1 &
sleep 1; mkdir -p shots
npm i --no-save --silent playwright-core
cat > shot.mjs <<'JS'
import {chromium} from 'playwright-core';
const b=await chromium.launch({channel:'chrome'});
await Promise.all(['front','international','national','local'].flatMap(v=>[[1280,2000],[390,1200]].map(async([w,h])=>{
 const p=await b.newPage({viewport:{width:w,height:h}});
 p.on('pageerror',e=>console.log('ERR',v,e.message));
 await p.goto('http://localhost:8000/',{waitUntil:'load'});await p.click(`[data-sec=${v}]`);await p.waitForTimeout(4000);
 await p.screenshot({path:`shots/${v}-${w}.jpg`,type:'jpeg',quality:70});
 console.log(v,w,await p.evaluate(()=>[document.documentElement.scrollWidth,document.querySelectorAll('.pic').length,document.querySelectorAll('article').length].join()));
})));
await b.close();
JS
node shot.mjs | tee shots/log.txt
# 1798101913
