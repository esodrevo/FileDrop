function initSend(){
const form=$('#send'),out=$('#result'),queue=$('#queue'),drop=$('#drop')
document.body.append($('#history'))
const cfg=JSON.parse(form.dataset.transfer);$('#file').multiple=!!cfg.multi
window.hasDraft=()=>busy||files.length||!!$('#message').value||!out.hidden
let files=[],text=false,busy=false
window.addEventListener('beforeunload',e=>{
 if(busy){e.preventDefault();e.returnValue=''}
})
const size=n=>n<1024?n.toLocaleString('en-US')+' bytes':new Intl.NumberFormat('en-US',{maximumFractionDigits:2}).format(n<1048576?n/1024:n/1048576)+(n<1048576?' KB':' MB')
const hours=$('#hours'),mode=$('#limit-mode'),cap=$('#cap'),pw=$('#pw'),note=$('#note')
const digits=new Intl.NumberFormat('en-US')
function settings(){
 const preset=[...all('[data-hours]')].some(b=>b.dataset.hours===hours.value)
 for(const b of all('[data-hours]'))b.setAttribute('aria-pressed',String(hours.value===b.dataset.hours))
 $('#more-time').textContent=preset?'More':hours.selectedOptions[0].text
 $('#more-time').classList.toggle('chosen',!preset)
 if(Number(hours.value)===0){
  $('#expiry-time').textContent='Will not be deleted automatically (stays until deleted manually).'
 }else{
  const date=new Date(Date.now()+Number(hours.value)*3600000)
  $('#expiry-time').textContent='Expires '+date.toLocaleString('en-US',{weekday:'long',hour:'2-digit',minute:'2-digit',day:'numeric',month:'long'})+' local time.'
 }
 cap.hidden=cap.disabled=mode.value!=='custom'
 cap.required=!cap.disabled
 $('.pass-field').hidden=pw.disabled=!$('#lock').checked
 pw.required=!pw.disabled
 note.hidden=note.disabled=!$('#annotate').checked
 const count=cap.disabled?Number(mode.value):Number(cap.value)
 $('#summary').textContent=[hours.selectedOptions[0].text,count>0?digits.format(count)+(count===1?' download':' downloads'):cap.disabled?'Unlimited downloads':'Custom',pw.disabled?'':'Password protected',note.disabled||!note.value?'':'Includes a note'].filter(Boolean).join('  ·  ')
}
for(const b of all('[data-hours]'))b.onclick=()=>{hours.value=b.dataset.hours;settings()}
for(const field of [hours,mode,cap,$('#lock'),$('#annotate'),note])field.addEventListener('input',settings)
$('#lock').onchange=()=>{if(!pw.disabled)pw.focus()}
$('#annotate').onchange=()=>{if(!note.disabled)note.focus()}
mode.onchange=()=>{if(!cap.disabled)cap.focus()}
$('#makepw').onclick=async()=>{
 const alphabet='ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
 let value=''
 while(value.length<12){
  const byte=crypto.getRandomValues(new Uint8Array(1))[0]
  if(byte<256-256%alphabet.length)value+=alphabet[byte%alphabet.length]
 }
 try{await navigator.clipboard.writeText(value);pw.value=value;toast('Password generated and copied')}
 catch{toast('Clipboard unavailable. Enter a password manually.');pw.focus()}
}
function resetSettings(){
 $('#direct-text').checked=false
 hours.value='24';mode.value='0';cap.value='';pw.value='';note.value=''
 $('#lock').checked=$('#annotate').checked=false
 settings()
}
$('#defaults').onclick=resetSettings
settings()
setInterval(settings,60000)

function draw(){
 const rawOK=text||files.length>0&&files.every(f=>/\.txt$/i.test(f.name)&&f.size<=2097152)
 $('#raw-option').hidden=!rawOK
 if(!rawOK)$('#direct-text').checked=false
 $('#compose').hidden=!text;drop.hidden=text||files.length>0;queue.hidden=text||!files.length
 $('#filetab').setAttribute('aria-pressed',!text);$('#texttab').setAttribute('aria-pressed',text)
 $('#submit').hidden=!text&&!files.length
 $('#submit').textContent=!text&&files.length>1?'Create '+digits.format(files.length)+' links':'Create link'

 queue.querySelectorAll('img').forEach(i=>URL.revokeObjectURL(i.src))
 queue.replaceChildren()
 if(!files.length)return
 const top=el(queue,'div','');top.className='line'
 el(top,'strong',digits.format(files.length)+' File · '+size(files.reduce((n,f)=>n+f.size,0)))

 el(top,'button','Clear',()=>{files=[];draw()})
 files.forEach((f,i)=>{
 const row=el(queue,'div','');row.className='line'
 if(/^image\/(png|jpeg|webp)$/.test(f.type)){let img=el(row,'img','');img.src=URL.createObjectURL(f);img.width=48}
 else{
  const ext=f.name.includes('.')?f.name.split('.').pop().slice(0,4).toUpperCase():'FILE'
  el(row,'span',ext).className='file-icon'
 }
 const details=el(row,'div','')
 el(details,'bdi',f.name)
 el(details,'small',size(f.size))
 const remove=el(row,'button','Delete',()=>{files.splice(i,1);draw()})
 remove.setAttribute('aria-label','Delete '+f.name)
 })
 el(queue,'button','＋ Add files',pick).className='add-more'
}
function pick(){$('#file').click()}
$('#pick').onclick=pick
drop.onclick=e=>{if(!e.target.closest('button,input'))pick()}
$('#filetab').onclick=()=>{text=false;draw()}
$('#texttab').onclick=()=>{text=true;draw();$('#message').focus()}
function add(list){if(list.length+files.length>(cfg.multi?cfg.queue:1))return toast('Too many files in the queue');if([...list].some(f=>Number(drop.dataset.limit)>0&&f.size>Number(drop.dataset.limit)*1048576))return toast('File exceeds the allowed size');if(!busy&&list.length){if(form.hidden){out.hidden=true;out.replaceChildren();resetSettings()}form.hidden=false;text=false;files.push(...list);draw()}}
$('#file').onchange=e=>{add(e.target.files);e.target.value=''}
document.onpaste=e=>{if(!e.target.closest('input,textarea,dialog'))add(e.clipboardData.files)}
document.ondragover=e=>{e.preventDefault();if(!busy)form.classList.add('over')}
document.ondragleave=e=>{if(!e.relatedTarget)form.classList.remove('over')}
document.ondrop=e=>{e.preventDefault();form.classList.remove('over');if(!$('dialog[open]'))add(e.dataTransfer.files)}
const recent=()=>JSON.parse(sessionStorage.transfers||'[]')
$('#recent').onclick=()=>{
 const list=$('#list');list.replaceChildren()
 for(let {name,path} of recent()){
 if(!/^\/f\/[\w-]+$/.test(path))continue
 const row=el(list,'div','');row.className='line'
 el(row,'bdi',name);el(row,'a','Open').href=path;el(row,'button','Copy',()=>copy(location.origin+path))
 }
 if(!list.children.length)list.textContent='No recent uploads.'
 $('#history').showModal()
}
$('#clear').onclick=()=>{sessionStorage.removeItem('transfers');$('#history').close()}
$('#dismiss').onclick=()=>$('#history').close()
function transfer(box,f,opts){
 return new Promise(done=>{
 box.replaceChildren()
 el(box,'bdi',f.name)
 const x=new XMLHttpRequest(),start=Date.now(),p=el(box,'progress',''),label=el(box,'small','Uploading…'),cancel=el(box,'button','Cancel',()=>x.abort())
 x.open('POST','/upload?'+new URLSearchParams({...opts.params,name:f.name}))
 x.setRequestHeader('X-CSRF',form.dataset.token);x.setRequestHeader('X-Password',encodeURIComponent(opts.password))
 x.upload.onprogress=e=>{p.value=e.loaded/f.size;const speed=e.loaded*1000/Math.max(1,Date.now()-start);label.textContent=Math.round(p.value*100)+'% · '+size(speed)+' per second · '+Math.ceil((f.size-e.loaded)/speed)+' seconds'}
 const finish=(status,responseText)=>{
 p.remove();label.remove();cancel.remove()
 if(status!==200){
 el(box,'p',status===413?'File size or storage limit exceeded.':status===400?'File name, size or extension is invalid.':'Upload incomplete.')
 el(box,'button','Retries',async()=>{if(busy)return;busy=true;await transfer(box,f,opts);busy=false});done();return
 }
 let res
 try{res=JSON.parse(responseText)}catch{}
 if(!res?.share||!res.link){el(box,'p','Invalid server response.');done();return}
 const url=location.origin+res.share
 box.dataset.url=url
 try{sessionStorage.transfers=JSON.stringify([{name:f.name,path:res.share},...recent()].slice(0,20))}catch{}
 const plane=el(box,'img','');plane.src='/static/mark.svg';plane.alt='';plane.className='fly'
 el(box,'strong','Link ready')
 el(box,'small',[$('#summary').textContent,opts.password?'Send the password separately.':''].filter(Boolean).join(' — '))
 const input=el(box,'input','');input.readOnly=true;input.dir='ltr';input.value=location.origin+res.link
 el(box,'button',res.direct?'Copy text link':'Copy direct link',()=>copy(input.value))
 if(res.direct)el(box,'button','Copy download link',()=>copy(input.value+'?download=1'))
 else el(box,'button','Copy page link',()=>copy(url))
 el(box,'a','Open').href=url
 const qr=el(box,'img','');qr.src=res.share.replace('/f/','/qr/');qr.width=124;qr.alt='QR'
 el(box,'a','Save QR').href=qr.src;box.lastChild.download='filedrop.svg'
 if(navigator.share)el(box,'button','Share',()=>navigator.share({url}).catch(()=>{}))
 el(box,'a','Telegram').href='https://t.me/share/url?url='+encodeURIComponent(url)
 el(box,'a','WhatsApp').href='https://wa.me/?text='+encodeURIComponent(url)
 done()}
 if(cfg.chunks&&window.crypto?.subtle){
   x.onloadend=null
   uploadParts(f,opts,cfg,form.dataset.token,box,p,label,cancel,size).then(result=>{
    finish(200,JSON.stringify(result))
   }).catch(e=>{
    if(e.message==='cancel'){box.replaceChildren();el(box,'small','Transfer cancelled');done();return}
    finish(e.status||0,'')
    if(e.max!==undefined)el(box,'p','Current maximum '+e.max+' MB')
    if(e.message==='mismatch')el(box,'p','This file does not match the previous upload.')
   })
 }else{ x.onloadend=()=>finish(x.status,x.responseText);x.send(f)}
 })
}
form.onsubmit=async e=>{
 e.preventDefault()
 if(busy)return
 if(text&&!$('#message').value.trim())return toast('Enter some text')
 if(!text&&!files.length)return pick()
 const batch=text?[new File([$('#message').value],'Note-'+Date.now()+'.txt')]:files
 if(!text){files=[];queue.querySelectorAll('img').forEach(i=>URL.revokeObjectURL(i.src));queue.replaceChildren()}
 const opts={params:{direct:$('#direct-text').checked?1:0,hours:$('#hours').value,cap:cap.disabled?mode.value:cap.value,note:note.disabled?'':note.value},password:pw.disabled?'':pw.value}
 busy=true;form.hidden=true;out.hidden=false;out.scrollIntoView({block:'start'})
 out.replaceChildren()
 if(batch.length>1){
 const copyAll=el(out,'button','Copy all links',()=>copy([...all('[data-url]')].map(d=>d.dataset.url).join('\n')))
 copyAll.disabled=true
 }
 const pending=batch.map(f=>[el(out,'div','Queued • '+f.name),f])
 await Promise.all(Array.from({length:cfg.simultaneous},async()=>{while(pending.length){let [b,f]=pending.shift();await transfer(b,f,opts)}}))
 busy=false
 if(batch.length>1)out.firstChild.disabled=false
 el(out,'button','Send another',()=>{if(busy)return;form.hidden=false;$('#message').value='';out.hidden=true;out.replaceChildren();resetSettings();draw();form.scrollIntoView({block:'nearest'})})
}
draw()
}
if($('#send'))initSend()
