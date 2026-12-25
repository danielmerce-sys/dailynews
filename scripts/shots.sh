mkdir -p shots; python3 scripts/build.py > shots/build.txt 2>&1
python3 -m http.server 8000 -d docs >/dev/null 2>&1 &
npm i --no-save --silent playwright-core
cat > shot.mjs <<'JS'
import {chromium} from 'playwright-core';
const b=await chromium.launch({channel:'chrome'});
await Promise.all([[1280,900],[390,844],[333,700]].map(async([w,h])=>{
 const p=await b.newPage({viewport:{width:w,height:h},isMobile:w<600,hasTouch:w<600,colorScheme:w==333?'dark':'light'});
 p.on('pageerror',e=>console.log('ERR',w,e.message));
 await p.goto('http://localhost:8000/',{waitUntil:'load'});await p.waitForSelector('article');await p.waitForTimeout(1500);
 const st=async n=>console.log(w,n,await p.evaluate(()=>[...document.querySelectorAll('nav [aria-current]')].map(a=>a.textContent).join('+')+' sub:'+!document.querySelector('#zones').hidden+' ancho:'+document.documentElement.scrollWidth+' alto:'+document.documentElement.scrollHeight+' nav:'+document.querySelector('nav').scrollWidth));
 await st('inicio');
 await p.click('#menu a:nth-child(4)');await p.waitForTimeout(2000);await st('Locales');await p.screenshot({path:`shots/bcn-${w}.jpg`,type:'jpeg',quality:75});
 for(const id of ['maresme','mataro','viles']){await p.click(`#zones a[href="#${id}"]`);await p.waitForTimeout(1800);await st(id);console.log(w,id,await p.evaluate(i=>Math.round(document.getElementById(i).getBoundingClientRect().top),id));await p.screenshot({path:`shots/${id}-${w}.jpg`,type:'jpeg',quality:75});}
 await p.evaluate(()=>[...document.querySelectorAll('#viles .done')][0]?.click());await p.waitForTimeout(700);await p.screenshot({path:`shots/toast-${w}.jpg`,type:'jpeg',quality:75});
 await p.click('#menu a:nth-child(3)');await p.waitForTimeout(2000);await st('Nacionales');
}));
await b.close();
JS
node shot.mjs > shots/log.txt 2>&1
